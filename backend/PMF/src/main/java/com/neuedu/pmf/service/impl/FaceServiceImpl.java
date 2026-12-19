package com.neuedu.pmf.service.impl;

import com.neuedu.pmf.client.FaceClient;
import com.neuedu.pmf.client.FaceClientException;
import com.neuedu.pmf.common.ResultData;
import com.neuedu.pmf.entity.FaceAuditLog;
import com.neuedu.pmf.entity.FaceProfile;
import com.neuedu.pmf.entity.User;
import com.neuedu.pmf.exception.BusinessException;
import com.neuedu.pmf.mapper.FaceAuditLogMapper;
import com.neuedu.pmf.mapper.FaceProfileMapper;
import com.neuedu.pmf.mapper.UserMapper;
import com.neuedu.pmf.service.FaceService;
import com.neuedu.pmf.util.AesUtil;
import com.neuedu.pmf.util.JwtUtil;
import jakarta.servlet.http.HttpServletRequest;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.security.crypto.bcrypt.BCryptPasswordEncoder;
import org.springframework.stereotype.Service;
import org.springframework.web.multipart.MultipartFile;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.time.LocalDateTime;
import java.time.format.DateTimeFormatter;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

@Slf4j
@Service
public class FaceServiceImpl implements FaceService {

    private static final DateTimeFormatter DATE_TIME_FORMATTER =
            DateTimeFormatter.ofPattern("yyyy-MM-dd HH:mm:ss");
    private static final long MAX_IMAGE_SIZE = 5 * 1024 * 1024L;

    @Autowired
    private FaceClient faceClient;

    @Autowired
    private FaceProfileMapper faceProfileMapper;

    @Autowired
    private FaceAuditLogMapper faceAuditLogMapper;

    @Autowired
    private UserMapper userMapper;

    @Autowired
    private JwtUtil jwtUtil;

    private final BCryptPasswordEncoder passwordEncoder = new BCryptPasswordEncoder();

    @Override
    public ResultData register(Integer userId, MultipartFile file, String password, HttpServletRequest request) {
        verifyModifyPassword(userId, password, request);
        validateFile(file);
        ensureNotBoundToOther(userId, file);
        Map<String, Object> response = callEnroll(userId, file, request, "REGISTER");
        FaceProfile profile = buildProfile(userId, response);
        faceProfileMapper.upsert(profile);
        audit(userId, userId, "REGISTER", true, null, profile.getQualityScore(), request);

        Map<String, Object> data = new HashMap<>();
        data.put("templateVersion", profile.getTemplateVersion());
        data.put("quality", profile.getQualityScore());
        return ResultData.success(data);
    }

    @Override
    public ResultData login(MultipartFile file, HttpServletRequest request) {
        return completeLogin(file, request, "LOGIN", null, null);
    }

    @Override
    public ResultData loginWithLiveness(java.util.List<MultipartFile> frames, HttpServletRequest request) {
        if (frames == null || frames.size() < 4 || frames.size() > 8) {
            throw new BusinessException(1103, "活体检测需要 4-8 帧画面，请重新采集");
        }
        for (MultipartFile frame : frames) {
            validateFile(frame);
        }
        BigDecimal livenessScore;
        Map<String, Object> liveness;
        try {
            liveness = faceClient.liveness(frames);
            livenessScore = toDecimal(liveness.get("score"));
        } catch (FaceClientException e) {
            audit(null, null, "LOGIN_LIVENESS", false, e.getCode(), null, request);
            throw new BusinessException(e.getCode(), e.getMessage());
        }
        if (!Boolean.TRUE.equals(liveness.get("passed"))) {
            String reason = String.valueOf(liveness.getOrDefault("reason", "动作幅度不足，请重新采集"));
            audit(null, null, "LOGIN_LIVENESS", false, 1113, livenessScore, request);
            throw new BusinessException(1113, "活体检测未通过：" + reason);
        }
        Integer bestIndex = toInt(liveness.get("best_index"));
        int index = bestIndex == null ? 0 : Math.max(0, Math.min(frames.size() - 1, bestIndex));
        return completeLogin(frames.get(index), request, "LOGIN_LIVENESS", livenessScore, liveness);
    }

    /**
     * 人脸比对并签发登录令牌。action 用于区分普通登录与活体登录，便于审计。
     */
    private ResultData completeLogin(MultipartFile file, HttpServletRequest request, String action,
                                     BigDecimal livenessScore, Map<String, Object> liveness) {
        validateFile(file);
        BigDecimal score = null;
        try {
            Map<String, Object> response = faceClient.verify(file, null);
            score = toDecimal(response.get("score"));
            if (!Boolean.TRUE.equals(response.get("matched"))) {
                audit(null, null, action, false, 1104, score, request);
                throw new BusinessException(1104, "未匹配到人脸，请重试或使用密码登录");
            }
            Integer matchedUserId = toInt(response.get("user_id"));
            if (matchedUserId == null) {
                throw new BusinessException(1104, "未匹配到人脸");
            }
            User user = userMapper.findById(matchedUserId);
            if (user == null) {
                audit(null, null, action, false, 1104, score, request);
                throw new BusinessException(1104, "未匹配到有效用户");
            }
            FaceProfile profile = faceProfileMapper.findByUserId(matchedUserId);
            if (profile == null || profile.getStatus() == null || profile.getStatus() != 1) {
                audit(matchedUserId, null, action, false, 1104, score, request);
                throw new BusinessException(1104, "该用户人脸档案不存在或已停用，请重新录入");
            }
            if (user.getStatus() != null && user.getStatus() == 0) {
                audit(matchedUserId, null, action, false, 1001, score, request);
                throw new BusinessException(1001, "该账号已被停用，请联系管理员");
            }
            String token = jwtUtil.generateToken(matchedUserId.longValue(), user.getUsername());
            user.setPassword(null);
            ResultData resultData = ResultData.success(user);
            resultData.put("token", token);
            if (liveness != null) {
                Map<String, Object> info = new HashMap<>();
                info.put("passed", true);
                info.put("score", livenessScore);
                info.put("frames", liveness.get("frames"));
                info.put("bestIndex", liveness.get("best_index"));
                resultData.put("liveness", info);
            }
            audit(matchedUserId, matchedUserId, action, true, null, score, request);
            return resultData;
        } catch (FaceClientException e) {
            audit(null, null, action, false, e.getCode(), score, request);
            throw new BusinessException(e.getCode(), e.getMessage());
        }
    }

    @Override
    public ResultData status(Integer userId) {
        FaceProfile profile = faceProfileMapper.findByUserId(userId);
        Map<String, Object> data = new HashMap<>();
        data.put("registered", profile != null && profile.getStatus() != null && profile.getStatus() == 1);
        data.put("status", profile == null ? 0 : profile.getStatus());
        data.put("templateVersion", profile == null ? 0 : profile.getTemplateVersion());
        data.put("qualityScore", profile == null ? null : profile.getQualityScore());
        data.put("updatedAt", profile == null || profile.getUpdatedAt() == null
                ? null : DATE_TIME_FORMATTER.format(profile.getUpdatedAt()));
        return ResultData.success(data);
    }

    @Override
    public ResultData update(Integer userId, MultipartFile file, String password, HttpServletRequest request) {
        verifyModifyPassword(userId, password, request);
        validateFile(file);
        ensureNotBoundToOther(userId, file);
        Map<String, Object> response = callEnroll(userId, file, request, "UPDATE");
        FaceProfile profile = buildProfile(userId, response);
        faceProfileMapper.upsert(profile);
        audit(userId, userId, "UPDATE", true, null, profile.getQualityScore(), request);

        Map<String, Object> data = new HashMap<>();
        data.put("templateVersion", profile.getTemplateVersion());
        data.put("quality", profile.getQualityScore());
        return ResultData.success(data);
    }

    @Override
    public ResultData delete(Integer userId, String password, HttpServletRequest request) {
        verifyModifyPassword(userId, password, request);
        try {
            faceClient.deleteTemplate(userId);
        } catch (FaceClientException e) {
            audit(userId, userId, "DELETE", false, e.getCode(), null, request);
            throw new BusinessException(e.getCode(), e.getMessage());
        }
        faceProfileMapper.deleteByUserId(userId);
        audit(userId, userId, "DELETE", true, null, null, request);
        Map<String, Object> data = new HashMap<>();
        data.put("deleted", true);
        return ResultData.success(data);
    }

    @Override
    public ResultData adminUpdate(Integer operatorId, Integer userId, MultipartFile file, HttpServletRequest request) {
        assertAdmin(operatorId);
        if (operatorId.equals(userId)) {
            throw new BusinessException(1113, "管理员修改自己的人脸，请到个人中心验证密码后操作");
        }
        User target = userMapper.findById(userId);
        if (target == null) {
            throw new BusinessException(1106, "目标用户不存在");
        }
        validateFile(file);
        ensureNotBoundToOther(userId, file);
        Map<String, Object> response = callEnroll(userId, operatorId, file, request, "ADMIN_UPDATE");
        FaceProfile profile = buildProfile(userId, response);
        faceProfileMapper.upsert(profile);
        audit(userId, operatorId, "ADMIN_UPDATE", true, null, profile.getQualityScore(), request);

        Map<String, Object> data = new HashMap<>();
        data.put("userId", userId);
        data.put("username", target.getUsername());
        data.put("realName", target.getReal_name());
        data.put("templateVersion", profile.getTemplateVersion());
        data.put("quality", profile.getQualityScore());
        return ResultData.success(data);
    }

    @Override
    public ResultData adminList(Integer operatorId) {
        assertAdmin(operatorId);
        List<?> list = faceProfileMapper.listAllWithUser();
        return ResultData.success(list);
    }

    @Override
    public ResultData adminDelete(Integer operatorId, Integer userId, HttpServletRequest request) {
        assertAdmin(operatorId);
        if (operatorId.equals(userId)) {
            throw new BusinessException(1113, "管理员删除自己的人脸，请到个人中心验证密码后操作");
        }
        try {
            faceClient.deleteTemplate(userId);
        } catch (FaceClientException e) {
            audit(userId, operatorId, "ADMIN_DELETE", false, e.getCode(), null, request);
            throw new BusinessException(e.getCode(), e.getMessage());
        }
        faceProfileMapper.deleteByUserId(userId);
        audit(userId, operatorId, "ADMIN_DELETE", true, null, null, request);
        Map<String, Object> data = new HashMap<>();
        data.put("deleted", true);
        return ResultData.success(data);
    }

    /**
     * 用户修改自己的人脸前必须先验证登录密码，防止会话被他人临时使用后直接换脸。
     * 密码由前端 AES-256-CBC 加密，后端解密后再用 BCrypt 比对。
     */
    private void verifyModifyPassword(Integer userId, String encryptedPassword, HttpServletRequest request) {
        if (encryptedPassword == null || encryptedPassword.trim().isEmpty()) {
            throw new BusinessException(1110, "修改人脸前请输入登录密码");
        }
        String password = AesUtil.decrypt(encryptedPassword.trim());
        if (password == null) {
            throw new BusinessException(1111, "密码解析失败，请重新输入");
        }
        User user = userMapper.findById(userId);
        if (user == null) {
            throw new BusinessException(1001, "用户不存在或已被停用");
        }
        if (user.getPassword() == null || !passwordEncoder.matches(password, user.getPassword())) {
            audit(userId, userId, "PASSWORD_FAIL", false, 1112, null, request);
            throw new BusinessException(1112, "登录密码错误，无法修改人脸");
        }
    }

    /**
     * 基础版防重复绑定：注册/更新前先 1:N 检索，若这张脸已绑定其他账号则拒绝。
     * 同一用户重新录入时匹配到自己，允许通过。
     */
    private void ensureNotBoundToOther(Integer userId, MultipartFile file) {
        try {
            Map<String, Object> probe = faceClient.verify(file, null);
            if (Boolean.TRUE.equals(probe.get("matched"))) {
                Integer otherUserId = toInt(probe.get("user_id"));
                if (otherUserId != null && !otherUserId.equals(userId)) {
                    throw new BusinessException(1109, "该人脸已绑定其他账号，请联系管理员处理");
                }
            }
        } catch (FaceClientException e) {
            throw new BusinessException(e.getCode(), e.getMessage());
        }
    }

    private Map<String, Object> callEnroll(Integer userId, MultipartFile file,
                                           HttpServletRequest request, String action) {
        return callEnroll(userId, userId, file, request, action);
    }

    private Map<String, Object> callEnroll(Integer userId, Integer actorId, MultipartFile file,
                                           HttpServletRequest request, String action) {
        try {
            return faceClient.enroll(userId, file);
        } catch (FaceClientException e) {
            audit(userId, actorId, action, false, e.getCode(), null, request);
            throw new BusinessException(e.getCode(), e.getMessage());
        }
    }

    private FaceProfile buildProfile(Integer userId, Map<String, Object> response) {
        FaceProfile profile = new FaceProfile();
        profile.setUserId(userId);
        profile.setStatus(1);
        profile.setAlgoVersion("sface-2021dec");
        Integer version = toInt(response.get("template_version"));
        profile.setTemplateVersion(version == null ? 1 : version);
        profile.setQualityScore(toDecimal(response.get("quality")));
        return profile;
    }

    private void validateFile(MultipartFile file) {
        if (file == null || file.isEmpty()) {
            throw new BusinessException(1103, "请上传人脸图片");
        }
        if (file.getSize() > MAX_IMAGE_SIZE) {
            throw new BusinessException(1103, "图片不能超过5MB");
        }
        String contentType = file.getContentType();
        if (contentType != null && !contentType.startsWith("image/")) {
            throw new BusinessException(1103, "只支持图片格式");
        }
    }

    private void assertAdmin(Integer operatorId) {
        User operator = userMapper.findById(operatorId);
        String position = operator == null ? null : operator.getPosition();
        boolean admin = position != null
                && (position.contains("主管") || position.contains("管理员"));
        if (!admin) {
            throw new BusinessException(1108, "无权限：仅主管可操作");
        }
    }

    private void audit(Integer userId, Integer actorId, String action, boolean success,
                       Integer failCode, BigDecimal score, HttpServletRequest request) {
        try {
            FaceAuditLog log = new FaceAuditLog();
            log.setUserId(userId);
            log.setActorId(actorId);
            log.setAction(action);
            log.setResult(success ? 1 : 0);
            log.setFailCode(failCode);
            log.setScore(score);
            log.setIp(request == null ? null : request.getRemoteAddr());
            String ua = request == null ? null : request.getHeader("User-Agent");
            log.setUserAgent(ua != null && ua.length() > 255 ? ua.substring(0, 255) : ua);
            log.setCreatedAt(LocalDateTime.now());
            faceAuditLogMapper.insert(log);
        } catch (Exception e) {
            log.error("face audit log failed: {}", e.getMessage());
        }
    }

    private Integer toInt(Object value) {
        if (value == null) return null;
        if (value instanceof Number) return ((Number) value).intValue();
        try {
            return Integer.parseInt(String.valueOf(value));
        } catch (NumberFormatException e) {
            return null;
        }
    }

    private BigDecimal toDecimal(Object value) {
        if (value == null) return null;
        if (value instanceof Number) {
            return BigDecimal.valueOf(((Number) value).doubleValue()).setScale(4, RoundingMode.HALF_UP);
        }
        try {
            return new BigDecimal(String.valueOf(value)).setScale(4, RoundingMode.HALF_UP);
        } catch (NumberFormatException e) {
            return null;
        }
    }
}