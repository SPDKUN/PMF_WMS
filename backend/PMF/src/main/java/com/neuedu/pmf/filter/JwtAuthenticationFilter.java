package com.neuedu.pmf.filter;


import com.neuedu.pmf.common.ResultCode;
import com.neuedu.pmf.exception.JwtException;
import com.neuedu.pmf.common.ResultData;
import com.neuedu.pmf.util.JwtConstants;
import com.neuedu.pmf.util.JwtUtil;
import com.fasterxml.jackson.databind.ObjectMapper;
import jakarta.servlet.FilterChain;
import jakarta.servlet.ServletException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import lombok.extern.slf4j.Slf4j;
import org.slf4j.MDC;
import org.springframework.beans.factory.annotation.Autowired;

import org.springframework.stereotype.Component;
import org.springframework.util.StringUtils;
import org.springframework.web.filter.OncePerRequestFilter;

import java.io.IOException;
import java.util.UUID;

/**
 * JWT过滤器：拦截请求，验证token有效性
 *
 * 安全整改（课程 4.18）：
 *   1. 删除所有控制台打印（含 token 明文打印），统一改用 SLF4J + Log4j2 记录日志；
 *   2. 每个请求生成 16 位 traceId 放入 MDC，Log4j2 日志 pattern 通过 %X{traceId} 输出，便于按请求链路分析日志；
 *   3. 异常分支统一用 log.warn / log.error 记录，返回格式保持原有 ResultData 结构不变。
 */
@Slf4j
@Component
public class JwtAuthenticationFilter extends OncePerRequestFilter {

    /** MDC 中链路追踪 ID 的 key，log4j2-spring.xml 的日志 pattern 用 %X{traceId} 输出 */
    private static final String MDC_TRACE_ID = "traceId";

    /** 响应头名称：把 traceId 返回给前端，便于排查问题时按 traceId 检索日志 */
    private static final String TRACE_ID_HEADER = "X-Trace-Id";

    @Autowired
    private JwtUtil jwtUtil;
    @Autowired
    private ObjectMapper objectMapper; // Spring默认注入的JSON工具


    // 放行的路径（无需鉴权的接口，如登录、注册、静态资源）
    private static final String[] EXCLUDE_PATHS = {
            "/auth/login",
            "/face/login",
            "/face/login/liveness",
            "/register",
            // 安全整改：/user/migratePasswords 为高危的密码批量迁移接口，必须登录且职位满足 @RequireRole("主管")，
            // 不再放入白名单（接口本身保留，见 UserController#migratePasswords）
            "/swagger-ui/**",
            "/v3/api-docs/**",
            "/error",
            "/swagger-ui/",
            "/swagger-ui.html",
            "/v3/api-docs",
            "/v3/api-docs/**",
            "/webjars/swagger-ui/**",
            // 第 2 周：Web Service（CXF）由 CXF Servlet 处理，不走 JWT 鉴权（演示接口，只读查询）
            "/services/**",
            // 第 3 周 4.10：WebSocket 大屏推送端点 /ws/dashboard（握手阶段放行，端点自身只读推送）
            "/ws/**",
            // 第 4 周 4.15：Actuator 运维端点（health/info/metrics/loggers/env）。
            // 仅用于内网/演示环境监控与压测观测；生产部署应加独立鉴权（Spring Security）或只在内网暴露。
            "/actuator/**",
            // 第 3 周 4.9：大屏聚合数据接口，公开只读、免登录展示（用于现场大屏首屏加载与 WS 断线降级轮询）。
            // 仅返回展示用聚合统计（仓库/货物/任务/日志），不接受任何写操作；白名单精确到这一个路径，其余 /dashboard/** 仍需登录。
            "/dashboard/screen",
            "/upload/**",
            "/captcha/**",
            "/temp/**",
            "/favicon.ico"
    };

    @Override
    protected void doFilterInternal(HttpServletRequest request, HttpServletResponse response, FilterChain filterChain)
            throws ServletException, IOException {
        // 链路追踪：每个请求生成 16 位 traceId 放入 MDC，让本次请求内所有日志（含 Mapper SQL）都带上 traceId。
        // traceId 同时通过响应头返回给前端，便于用户反馈问题时直接定位日志。
        String traceId = UUID.randomUUID().toString().replace("-", "").substring(0, 16);
        MDC.put(MDC_TRACE_ID, traceId);
        response.setHeader(TRACE_ID_HEADER, traceId);
        try {
            // 判断哪些访问路径不需要验证token令牌，直接放行
            // 1. 放行OPTIONS预检请求
            if ("OPTIONS".equalsIgnoreCase(request.getMethod())) {
                response.setStatus(HttpServletResponse.SC_OK);
                filterChain.doFilter(request, response);
                return;
            }

            //如果能直接放行，就直接放行
            if (isExcludePath(request.getRequestURI())) {
                filterChain.doFilter(request, response);
                return;
            }

            log.debug("JWT 鉴权开始，method={}，uri={}", request.getMethod(), request.getRequestURI());
            // 获取没有前缀的token（token 属于敏感信息，任何级别日志都不打印明文）
            String token = jwtUtil.extractTokenFromHeader(request.getHeader(JwtConstants.JWT_HEADER));
            // 当token为空时，执行
            if (!StringUtils.hasText(token)) {
                throw new JwtException("没有登录，请先登录");
            }

            // 判断token是否有效
            if (!jwtUtil.validateToken(token)) {
                throw new JwtException("token无效或者过期");
            }

            // 先把UserId存储到request中
            // 1: 从token中获取userId
            Long userId = jwtUtil.getUserIdFromToken(token);
            // 2: 将uerId放入到request中（RoleInterceptor 角色校验时从这里取当前登录用户）
            request.setAttribute("userId", userId);

            filterChain.doFilter(request, response);
        } catch (JwtException e) {
            // 只记录异常原因，不记录 token 明文
            log.warn("JWT 鉴权失败：uri={}，原因={}", request.getRequestURI(), e.getMessage());
            // 当捕获到异常信息之后，说明，token是无效的，应该给前端返回错误信息
            writeJsonError(response, ResultData.fail(ResultCode.TOKEN_ERROR));
        } catch (Exception e) {
            // 兜底异常：记录 error 级别日志（含堆栈），响应未提交时返回统一错误格式，避免前端收到 500 空白页
            log.error("JWT 过滤器处理请求异常：uri={}", request.getRequestURI(), e);
            if (!response.isCommitted()) {
                writeJsonError(response, ResultData.fail(ResultCode.FAILED));
            }
        } finally {
            // 清理 MDC：Tomcat 线程池会复用线程，不清理会导致 traceId 串号
            MDC.remove(MDC_TRACE_ID);
        }
    }

    /**
     * 写出统一 JSON 返回格式（保持原有返回结构不变）
     */
    private void writeJsonError(HttpServletResponse response, ResultData resultData) throws IOException {
        response.setContentType("application/json");
        response.setCharacterEncoding("UTF-8");
        // "{"code": 702, "msg": "token无效或者过期"}"
        String resultString = objectMapper.writeValueAsString(resultData);
        response.getWriter().write(resultString);
    }

    /**
     * 判断当前请求路径是否需要放行
     * /user
     */
    private boolean isExcludePath(String requestUri) {
        // 去掉 /api 前缀（前端 axios baseURL 可能带 /api）
        String normalizedUri = requestUri.startsWith("/api") ? requestUri.substring(4) : requestUri;
        for (String excludePath : EXCLUDE_PATHS) {
            // 支持通配符（如/swagger-ui/**）
            String path = excludePath.replace("/**", ".*");
            if (normalizedUri.matches(path)) {
                return true;
            }
        }
        return false;
    }
}
