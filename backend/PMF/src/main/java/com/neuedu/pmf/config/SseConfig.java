package com.neuedu.pmf.config;

import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.scheduling.concurrent.ThreadPoolTaskExecutor;

/**
 * SSE 流式问答线程池：/kb/{kbId}/chat/stream 使用，避免占用 Tomcat 工作线程。
 */
@Configuration
public class SseConfig {

    @Bean(name = "kbSseExecutor")
    public ThreadPoolTaskExecutor kbSseExecutor() {
        ThreadPoolTaskExecutor executor = new ThreadPoolTaskExecutor();
        executor.setCorePoolSize(2);
        executor.setMaxPoolSize(4);
        executor.setQueueCapacity(32);
        executor.setThreadNamePrefix("kb-sse-");
        executor.setWaitForTasksToCompleteOnShutdown(false);
        return executor;
    }
}
