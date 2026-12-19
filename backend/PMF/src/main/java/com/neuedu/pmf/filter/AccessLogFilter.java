package com.neuedu.pmf.filter;

import jakarta.servlet.FilterChain;
import jakarta.servlet.ServletException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.core.Ordered;
import org.springframework.core.annotation.Order;
import org.springframework.stereotype.Component;
import org.springframework.web.filter.OncePerRequestFilter;

import java.io.IOException;

/**
 * 访问日志过滤器（实训 4-3 第 4 周：课程 4.14 日志分析素材）。
 *
 * <p>作用：为每个进入业务处理链路的 HTTP 请求记录一行结构化的访问日志，供日志分析脚本统计
 * "TOP10 慢接口 / 每小时请求量 / 错误率"等运维指标：</p>
 * <pre>
 * ACCESS method=GET uri=/dashboard/screen status=200 costMs=12
 * </pre>
 *
 * <p>设计要点（答辩口径）：</p>
 * <ol>
 *   <li><b>固定格式、key=value</b>：字段名与顺序固定，分析脚本可直接用正则按 key 解析，
 *       不依赖日志文案；只输出 method、uri、status、costMs 四个字段，URI 不含 query string，避免参数噪声；</li>
 *   <li><b>traceId 自动带出</b>：本过滤器排在 JwtAuthenticationFilter（order=1）之后（LOWEST_PRECEDENCE），
 *       此时 JWT 过滤器已把 16 位 traceId 放入 MDC，Log4j2 的 pattern（%X{traceId}）会自动把它写进
 *       同一行日志，因此按 traceId 就能把"访问耗时"与本次请求的 SQL、业务日志串起来；</li>
 *   <li><b>异常也记录</b>：记录逻辑放在 finally 中，正常返回、业务异常、未捕获异常都会输出 ACCESS 行；
 *       若有异常逃逸出过滤器链，还会补记一条 error 并尽量把响应状态标成 500，便于分析脚本统计失败请求；</li>
 *   <li><b>只记录一次</b>：继承 OncePerRequestFilter，异步派发（SSE）与错误派发不会重复记录；
 *       异步请求的 costMs 为"建立异步响应"的耗时，SSE 后续推送帧不计入本行。</li>
 * </ol>
 *
 * <p>说明：JWT 鉴权失败的请求由 JwtAuthenticationFilter 在进入本过滤器之前直接返回（并已记录 WARN 日志），
 * 不会产生 ACCESS 行；本过滤器也不记录请求体/响应体/Token 等敏感信息。</p>
 */
@Component
@Order(Ordered.LOWEST_PRECEDENCE)
public class AccessLogFilter extends OncePerRequestFilter {

    private static final Logger log = LoggerFactory.getLogger(AccessLogFilter.class);

    @Override
    protected void doFilterInternal(HttpServletRequest request, HttpServletResponse response, FilterChain filterChain)
            throws ServletException, IOException {
        long startTime = System.currentTimeMillis();
        String method = request.getMethod();
        String uri = request.getRequestURI();
        Throwable failure = null;

        try {
            filterChain.doFilter(request, response);
        } catch (ServletException | IOException | RuntimeException e) {
            // 先记住异常，finally 里记录完整 ACCESS 行后再原样抛出，交给容器 / 全局异常处理
            failure = e;
            throw e;
        } finally {
            // 状态码取自 response：正常请求由 Controller / Spring MVC / 全局异常处理器写入
            int status = response.getStatus();
            if (failure != null && !response.isCommitted() && status < 400) {
                // 异常已经逃逸出过滤器链，但容器还未来得及写状态：这里先标 500，让 ACCESS 行反映真实失败
                response.setStatus(HttpServletResponse.SC_INTERNAL_SERVER_ERROR);
                status = response.getStatus();
            }
            if (status < 100) {
                // 防御性兜底：HttpServletResponse 正常默认 200，理论上不会 < 100，避免统计脚本出现 status=0
                status = HttpServletResponse.SC_INTERNAL_SERVER_ERROR;
            }
            long costMs = System.currentTimeMillis() - startTime;

            // 固定格式：字段名、顺序与日志分析脚本约定一致，请勿随意调整
            log.info("ACCESS method={} uri={} status={} costMs={}", method, uri, status, costMs);

            if (failure != null) {
                // 正常业务异常已被 GlobalExceptionHandler 转成 JSON，不会走到这里；这里只记录真正逃逸的异常
                log.error("ACCESS 请求处理异常：method={} uri={} costMs={}", method, uri, costMs, failure);
            }
        }
    }
}
