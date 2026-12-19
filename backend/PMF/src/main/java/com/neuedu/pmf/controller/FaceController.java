package com.neuedu.pmf.controller;

import com.neuedu.pmf.common.ResultData;
import com.neuedu.pmf.exception.BusinessException;
import com.neuedu.pmf.service.FaceService;
import jakarta.servlet.http.HttpServletRequest;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.multipart.MultipartFile;

import java.util.Map;

@RestController
@RequestMapping("/face")
public class FaceController {

    @Autowired
    private FaceService faceService;

    /** 注册人脸（需登录，且必须验证登录密码） */
    @PostMapping("/register")
    public ResultData register(@RequestParam(value = "file", required = false) MultipartFile file,
                               @RequestParam(value = "password", required = false) String password,
                               HttpServletRequest request) {
        return faceService.register(currentUserId(request), file, password, request);
    }

    /** 人脸登录（公开，已在 JWT 过滤器放行） */
    @PostMapping("/login")
    public ResultData login(@RequestParam(value = "file", required = false) MultipartFile file,
                            HttpServletRequest request) {
        return faceService.login(file, request);
    }

    /** 人脸登录（含多帧动作活体检测，公开，已在 JWT 过滤器放行） */
    @PostMapping("/login/liveness")
    public ResultData loginWithLiveness(@RequestParam(value = "frames", required = false) java.util.List<MultipartFile> frames,
                                        HttpServletRequest request) {
        return faceService.loginWithLiveness(frames, request);
    }

    /** 查询当前用户人脸状态（需登录） */
    @GetMapping("/status")
    public ResultData status(HttpServletRequest request) {
        return faceService.status(currentUserId(request));
    }

    /** 重新录入/更新人脸（需登录，且必须验证登录密码） */
    @PutMapping("/me")
    public ResultData update(@RequestParam(value = "file", required = false) MultipartFile file,
                             @RequestParam(value = "password", required = false) String password,
                             HttpServletRequest request) {
        return faceService.update(currentUserId(request), file, password, request);
    }

    /** 删除自己的人脸（需登录，且必须验证登录密码） */
    @DeleteMapping("/me")
    public ResultData delete(@RequestBody(required = false) Map<String, String> body,
                             HttpServletRequest request) {
        String password = body == null ? null : body.get("password");
        return faceService.delete(currentUserId(request), password, request);
    }

    /** 管理端：所有人脸状态列表（仅主管） */
    @GetMapping("/admin/list")
    public ResultData adminList(HttpServletRequest request) {
        return faceService.adminList(currentUserId(request));
    }

    /** 管理端：主管为指定用户录入/更新人脸 */
    @PostMapping("/admin/{userId}/update")
    public ResultData adminUpdate(@PathVariable("userId") Integer userId,
                                  @RequestParam(value = "file", required = false) MultipartFile file,
                                  HttpServletRequest request) {
        return faceService.adminUpdate(currentUserId(request), userId, file, request);
    }

    /** 管理端：删除指定用户人脸（仅主管） */
    @DeleteMapping("/admin/{userId}")
    public ResultData adminDelete(@PathVariable("userId") Integer userId,
                                  HttpServletRequest request) {
        return faceService.adminDelete(currentUserId(request), userId, request);
    }

    private Integer currentUserId(HttpServletRequest request) {
        Object value = request.getAttribute("userId");
        if (value == null) {
            throw new BusinessException(1002, "令牌无效或已过期，请先登录");
        }
        return ((Number) value).intValue();
    }
}
