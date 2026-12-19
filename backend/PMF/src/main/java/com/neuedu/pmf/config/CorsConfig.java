package com.neuedu.pmf.config;

import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.web.servlet.FilterRegistrationBean;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.core.Ordered;
import org.springframework.web.cors.CorsConfiguration;
import org.springframework.web.cors.UrlBasedCorsConfigurationSource;
import org.springframework.web.filter.CorsFilter;

/**
 * 跨域配置（安全整改 4.18）
 *
 * 允许来源不再使用通配符 "*"（配合 allowCredentials=true 时通配来源存在安全风险），
 * 改为从配置项 cors.allowed-origins 读取（逗号分隔）。
 * 默认值放行本机前端 http://localhost:8080 与容器化的 Nginx 预览端口 18080；
 * docker compose 部署时通过环境变量 CORS_ALLOWED_ORIGINS 覆盖。
 */
@Slf4j
@Configuration
public class CorsConfig {

    /**
     * 默认允许来源：本机前端 8080 + 备用预览端口 18080（localhost 与 127.0.0.1 都放行）
     */
    private static final String DEFAULT_ALLOWED_ORIGINS =
            "http://localhost:8080,http://127.0.0.1:8080,http://localhost:18080,http://127.0.0.1:18080";

    /**
     * 允许跨域的来源，逗号分隔，支持 * 通配 pattern（如 http://localhost:*）。
     * 优先读取配置项 / 环境变量 CORS_ALLOWED_ORIGINS，未配置时使用默认值
     */
    @Value("${cors.allowed-origins:" + DEFAULT_ALLOWED_ORIGINS + "}")
    private String allowedOrigins;

    // 跨域配置
    private CorsConfiguration corsConfig() {
        CorsConfiguration config = new CorsConfiguration();
        boolean hasOrigin = false;
        if (allowedOrigins != null) {
            for (String origin : allowedOrigins.split(",")) {
                String trimmedOrigin = origin.trim();
                if (!trimmedOrigin.isEmpty()) {
                    config.addAllowedOriginPattern(trimmedOrigin);
                    hasOrigin = true;
                }
            }
        }
        if (!hasOrigin) {
            log.warn("[CorsConfig] cors.allowed-origins 未配置任何有效来源，跨域请求将被拒绝；"
                    + "请检查配置项或环境变量 CORS_ALLOWED_ORIGINS");
        }
        log.info("[CorsConfig] 允许的跨域来源：{}", allowedOrigins);
        config.setAllowCredentials(true);//允许携带任何cookie
        config.addAllowedHeader("*");//允许任何请求头
        config.addAllowedMethod("*");//允许任何HTTP方法
        config.addExposedHeader("Authorization");
        // 暴露链路追踪响应头，便于前端/联调时按 X-Trace-Id 检索后端日志
        config.addExposedHeader("X-Trace-Id");
        config.setMaxAge(3600L);
        return config;
    }

    // 关键：用 FilterRegistrationBean 设置最高优先级
    @Bean
    public FilterRegistrationBean<CorsFilter> corsFilterRegistrationBean() {
        UrlBasedCorsConfigurationSource source = new UrlBasedCorsConfigurationSource();
        source.registerCorsConfiguration("/**", corsConfig());

        FilterRegistrationBean<CorsFilter> bean = new FilterRegistrationBean<>();
        bean.setFilter(new CorsFilter(source));

        // 优先级最高（0 比任何过滤器都先执行）
        bean.setOrder(Ordered.HIGHEST_PRECEDENCE);

        return bean;
    }
}
