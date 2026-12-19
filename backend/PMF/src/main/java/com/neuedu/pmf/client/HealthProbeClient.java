package com.neuedu.pmf.client;

import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import okhttp3.OkHttpClient;
import okhttp3.Request;
import okhttp3.Response;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Component;

import java.util.Map;
import java.util.concurrent.TimeUnit;

/**
 * 轻量健康探测客户端：契约要求 /ai/status 用 1s 短超时探测各 Python 服务，
 * 探测失败一律视为 offline（返回 null），不抛出异常、不影响主流程。
 */
@Component
public class HealthProbeClient {

    private static final Logger log = LoggerFactory.getLogger(HealthProbeClient.class);

    private final OkHttpClient fastClient;
    private final ObjectMapper objectMapper;

    public HealthProbeClient(OkHttpClient httpClient, ObjectMapper objectMapper) {
        this.objectMapper = objectMapper;
        this.fastClient = httpClient.newBuilder()
                .connectTimeout(1, TimeUnit.SECONDS)
                .readTimeout(1, TimeUnit.SECONDS)
                .writeTimeout(1, TimeUnit.SECONDS)
                .callTimeout(1, TimeUnit.SECONDS)
                .build();
    }

    /** 探测 GET {url}，2xx 且返回 JSON 对象时返回解析结果，否则返回 null */
    public Map<String, Object> probe(String url) {
        if (url == null || url.isEmpty()) {
            return null;
        }
        Request request = new Request.Builder().url(url).get().build();
        try (Response response = fastClient.newCall(request).execute()) {
            if (!response.isSuccessful() || response.body() == null) {
                return null;
            }
            String body = response.body().string();
            try {
                return objectMapper.readValue(body, new TypeReference<Map<String, Object>>() { });
            } catch (Exception e) {
                log.debug("健康探测返回非 JSON：{}", url);
                return null;
            }
        } catch (Exception e) {
            log.debug("健康探测失败 {}：{}", url, e.getMessage());
            return null;
        }
    }

    public boolean isOnline(String url) {
        return probe(url) != null;
    }
}
