package com.neuedu.pmf.interceptor;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.neuedu.pmf.annotation.RequireRole;
import com.neuedu.pmf.common.ResultCode;
import com.neuedu.pmf.common.ResultData;
import com.neuedu.pmf.entity.User;
import com.neuedu.pmf.mapper.UserMapper;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.stereotype.Component;
import org.springframework.web.method.HandlerMethod;
import org.springframework.web.servlet.HandlerInterceptor;

/**
 * 角色权限拦截器（课程 4.18 安全整改骨架）
 *
 * 工作原理：
 *   1. 只处理被 @RequireRole 标注的 Controller 方法（或整个 Controller 类），未标注的接口直接放行；
 *   2. JwtAuthenticationFilter 校验 token 后会把当前登录用户 id 写入 request attribute "userId"；
 *   3. 用 userId 查数据库得到当前用户职位 position，判断是否包含注解要求的角色名；
 *   4. 不满足时直接返回 {code:403,msg:"..."} JSON，不再进入 Controller。
 *
 * 说明：当前按“职位名称包含”做匹配（例如 position="仓储主管" 可匹配 @RequireRole("主管")），
 *      角色体系较简单，满足课程演示；后续如需更细粒度权限可扩展为独立角色/权限表。
 */
@Slf4j
@Component
public class RoleInterceptor implements HandlerInterceptor {

    /** JWT 过滤器写入当前用户 id 的 request attribute 名称 */
    private static final String USER_ID_ATTRIBUTE = "userId";

    @Autowired
    private UserMapper userMapper;

    @Autowired
    private ObjectMapper objectMapper;

    @Override
    public boolean preHandle(HttpServletRequest request, HttpServletResponse response, Object handler) throws Exception {
        // 只有 Controller 方法才需要校验（静态资源、错误页等非 HandlerMethod 直接放行）
        if (!(handler instanceof HandlerMethod)) {
            return true;
        }
        HandlerMethod handlerMethod = (HandlerMethod) handler;

        // 先看方法上的注解，再看类上的注解（方法注解优先）
        RequireRole requireRole = handlerMethod.getMethodAnnotation(RequireRole.class);
        if (requireRole == null) {
            requireRole = handlerMethod.getBeanType().getAnnotation(RequireRole.class);
        }
        // 没有标注 @RequireRole 的接口不做角色校验，保持原有行为
        if (requireRole == null) {
            return true;
        }

        String requiredRoles = requireRole.value();
        Object userIdAttribute = request.getAttribute(USER_ID_ATTRIBUTE);
        if (userIdAttribute == null) {
            log.warn("角色校验失败：请求中未找到登录用户信息，uri={}，需要角色={}",
                    request.getRequestURI(), requiredRoles);
            return writeForbidden(response, "未登录或登录已过期，请重新登录");
        }

        try {
            Integer userId = userIdAttribute instanceof Number
                    ? ((Number) userIdAttribute).intValue()
                    : Integer.valueOf(userIdAttribute.toString());
            User user = userMapper.findById(userId);
            if (user == null) {
                log.warn("角色校验失败：用户不存在，userId={}，uri={}", userId, request.getRequestURI());
                return writeForbidden(response, "用户不存在，请重新登录");
            }

            String position = user.getPosition();
            if (!matchRole(position, requiredRoles)) {
                log.warn("角色校验失败：userId={}，当前职位={}，需要角色={}，uri={}",
                        userId, position, requiredRoles, request.getRequestURI());
                return writeForbidden(response, "无权限访问：需要角色[" + requiredRoles + "]");
            }
            log.debug("角色校验通过：userId={}，职位={}，uri={}", userId, position, request.getRequestURI());
            return true;
        } catch (Exception e) {
            // 查询用户/解析角色过程出现异常时，按无权限处理并记录 error 日志，避免把内部错误暴露给前端
            log.error("角色校验过程异常：uri={}，需要角色={}", request.getRequestURI(), requiredRoles, e);
            return writeForbidden(response, "权限校验异常，请稍后重试");
        }
    }

    /**
     * 判断用户职位是否满足注解要求的角色（注解支持英文逗号分隔多个角色，满足其一即可）
     */
    private boolean matchRole(String position, String requiredRoles) {
        if (position == null || requiredRoles == null) {
            return false;
        }
        String trimmedPosition = position.trim();
        for (String role : requiredRoles.split(",")) {
            String trimmedRole = role.trim();
            if (!trimmedRole.isEmpty() && trimmedPosition.contains(trimmedRole)) {
                return true;
            }
        }
        return false;
    }

    /**
     * 按项目统一返回格式输出 403 结果（HTTP 200 + body.code=403，与 ResultData 约定保持一致）
     */
    private boolean writeForbidden(HttpServletResponse response, String message) throws Exception {
        response.setContentType("application/json");
        response.setCharacterEncoding("UTF-8");
        ResultData resultData = ResultData.fail(ResultCode.FORBIDDEN.getCode(), message);
        response.getWriter().write(objectMapper.writeValueAsString(resultData));
        return false;
    }
}
