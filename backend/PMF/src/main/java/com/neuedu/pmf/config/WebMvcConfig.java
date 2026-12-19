package com.neuedu.pmf.config;

import com.neuedu.pmf.interceptor.RoleInterceptor;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Configuration;
import org.springframework.web.servlet.config.annotation.InterceptorRegistry;
import org.springframework.web.servlet.config.annotation.ResourceHandlerRegistry;
import org.springframework.web.servlet.config.annotation.WebMvcConfigurer;

/**
 * WebMvc配置类：解决跨域问题 + 注册角色权限拦截器
 * @Configuration：标识为Spring配置类
 */
@Configuration
public class WebMvcConfig implements WebMvcConfigurer {

    @Autowired
    private RoleInterceptor roleInterceptor;

    /**
     * 正式文件存储根路径（application.yaml 的 file.upload.root-path；
     * docker compose 部署时由环境变量 FILE_UPLOAD_ROOT 覆盖为共享卷 /data/upload/file/）
     */
    @Value("${file.upload.root-path}")
    private String uploadRootPath;

    /**
     * 临时文件存储根路径（application.yaml 的 file.upload.temp-root-path；
     * docker compose 部署时由环境变量 FILE_TEMP_ROOT 覆盖为共享卷 /data/upload/temp/）
     */
    @Value("${file.upload.temp-root-path}")
    private String tempRootPath;

    @Override
    public void addResourceHandlers(ResourceHandlerRegistry registry) {
        // 第 2 周 4.7：静态资源目录改为读取配置，不再写死 D:/upload/...。
        // backend-a / backend-b 挂载同一共享卷后，/upload/**、/temp/** 才能访问到
        // 双实例共享的上传文件（容器内根路径为 /data/upload/file/、/data/upload/temp/）。
        registry.addResourceHandler("/upload/**")
                .addResourceLocations(toResourceLocation(uploadRootPath))
                .setCachePeriod(3600)
                .resourceChain(true);


        registry.addResourceHandler("/temp/**")
                .addResourceLocations(toResourceLocation(tempRootPath))
                .setCachePeriod(3600)
                .resourceChain(true);
    }

    /**
     * 把配置的本地目录转换为 Spring 静态资源 location 字符串
     * 例：/data/upload/file -> file:/data/upload/file/
     * 说明：addResourceLocations 要求目录路径以 / 结尾，否则会被当成文件处理导致 404。
     */
    private static String toResourceLocation(String rootPath) {
        String path = rootPath == null ? "" : rootPath.trim();
        if (!path.endsWith("/")) {
            path = path + "/";
        }
        return "file:" + path;
    }

    /**
     * 注册角色权限拦截器（课程 4.18 安全整改骨架）
     * 说明：拦截器对所有接口路径生效，但只会对标注了 @RequireRole 的 Controller 方法/类做角色校验，
     *      未标注的接口直接放行，不影响现有演示流程。
     */
    @Override
    public void addInterceptors(InterceptorRegistry registry) {
        registry.addInterceptor(roleInterceptor)
                .addPathPatterns("/**")
                // 错误页与静态资源不参与角色校验
                .excludePathPatterns("/error", "/upload/**", "/temp/**", "/favicon.ico");
    }
}
