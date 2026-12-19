package com.neuedu.pmf.service.impl;

import com.neuedu.pmf.client.HealthProbeClient;
import com.neuedu.pmf.service.SystemStatusService;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;

import java.util.LinkedHashMap;
import java.util.Locale;
import java.util.Map;

/**
 * /ai/status 实现：1s 超时探测四个 Python 服务，单点失败不影响整体，失败即 online=false。
 */
@Service
public class SystemStatusServiceImpl implements SystemStatusService {

    private final HealthProbeClient healthProbe;

    @Value("${llm.service.base-url:http://127.0.0.1:8004}")
    private String llmBaseUrl;

    @Value("${rag.service.base-url:http://127.0.0.1:8002}")
    private String ragBaseUrl;

    @Value("${graph.service.base-url:http://127.0.0.1:8003}")
    private String graphBaseUrl;

    @Value("${face.service.base-url:http://127.0.0.1:8001}")
    private String faceBaseUrl;

    public SystemStatusServiceImpl(HealthProbeClient healthProbe) {
        this.healthProbe = healthProbe;
    }

    @Override
    public Map<String, Object> status() {
        Map<String, Object> llmHealth = healthProbe.probe(health(llmBaseUrl));
        Map<String, Object> ragHealth = healthProbe.probe(health(ragBaseUrl));
        Map<String, Object> graphHealth = healthProbe.probe(health(graphBaseUrl));
        Map<String, Object> faceHealth = healthProbe.probe(health(faceBaseUrl));

        String ragEmbedding = ragHealth == null ? null : strOf(ragHealth.get("embedding"));

        // ---------------- llm ----------------
        Map<String, Object> llm = new LinkedHashMap<>();
        llm.put("online", llmHealth != null);
        Object model = llmHealth == null ? null : llmHealth.get("model");
        llm.put("model", model);
        if (llmHealth != null) {
            llm.put("loaded", llmHealth.get("loaded"));
            Object bgeLoaded = llmHealth.get("bge_loaded");
            llm.put("bgeLoaded", bgeLoaded);
        }
        String llmEmbedding = llmHealth == null ? null : firstNonBlank(
                strOf(llmHealth.get("bge_model")), strOf(llmHealth.get("embedding")));
        if (llmEmbedding == null && llmHealth != null && Boolean.TRUE.equals(llmHealth.get("bge_loaded"))) {
            llmEmbedding = "bge-small-zh-v1.5";
        }
        // llm 未上报 BGE 信息时，用 rag 实际 embedding 兜底（仅当已是 bge）
        if (llmEmbedding == null && ragEmbedding != null
                && ragEmbedding.toLowerCase(Locale.ROOT).startsWith("bge")) {
            llmEmbedding = ragEmbedding;
        }
        llm.put("embedding", llmEmbedding);

        // ---------------- rag ----------------
        Map<String, Object> rag = new LinkedHashMap<>();
        rag.put("online", ragHealth != null);
        rag.put("embedding", ragEmbedding);
        rag.put("llm", ragHealth == null ? null : ragHealth.get("llm"));
        rag.put("model", ragHealth == null ? null : ragHealth.get("llm_model"));
        if (ragHealth != null) {
            rag.put("llmServiceOnline", ragHealth.get("llm_service_online"));
        }

        // ---------------- graph ----------------
        Map<String, Object> graph = new LinkedHashMap<>();
        graph.put("online", graphHealth != null);
        graph.put("backend", graphHealth == null ? null : graphHealth.get("backend"));
        if (graphHealth != null) {
            graph.put("neo4j", graphHealth.get("neo4j"));
        }

        // ---------------- face ----------------
        Map<String, Object> face = new LinkedHashMap<>();
        face.put("online", faceHealth != null);
        if (faceHealth != null && faceHealth.get("status") != null) {
            face.put("status", faceHealth.get("status"));
        }

        Map<String, Object> result = new LinkedHashMap<>();
        result.put("llm", llm);
        result.put("rag", rag);
        result.put("graph", graph);
        result.put("face", face);
        return result;
    }

    private String health(String baseUrl) {
        if (baseUrl == null || baseUrl.isEmpty()) {
            return null;
        }
        String base = baseUrl.endsWith("/") ? baseUrl.substring(0, baseUrl.length() - 1) : baseUrl;
        return base + "/health";
    }

    private String strOf(Object value) {
        return value == null ? null : String.valueOf(value);
    }

    private String firstNonBlank(String first, String second) {
        if (first != null && !first.trim().isEmpty() && !"null".equals(first)) {
            return first;
        }
        if (second != null && !second.trim().isEmpty() && !"null".equals(second)) {
            return second;
        }
        return null;
    }
}
