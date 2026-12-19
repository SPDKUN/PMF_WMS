package com.neuedu.pmf.client;

import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.neuedu.pmf.exception.BusinessException;
import okhttp3.HttpUrl;
import okhttp3.MediaType;
import okhttp3.OkHttpClient;
import okhttp3.Request;
import okhttp3.RequestBody;
import okhttp3.Response;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;

import java.io.IOException;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.TimeUnit;

/**
 * graph-service（Python/FastAPI + Neo4j，127.0.0.1:8003）HTTP 客户端。
 * 复用 Spring 容器里的 OkHttpClient Bean；失败抛 BusinessException(1206)。
 */
@Component
public class GraphClient {

    private static final Logger log = LoggerFactory.getLogger(GraphClient.class);

    private static final MediaType JSON = MediaType.parse("application/json; charset=utf-8");

    private final OkHttpClient httpClient;
    /** 统计类接口用短超时，避免 Python 服务卡住拖慢 /kb/{kbId}/stats */
    private final OkHttpClient statsClient;
    private final ObjectMapper objectMapper;

    @Value("${graph.service.base-url:http://127.0.0.1:8003}")
    private String baseUrl;

    @Value("${graph.service.token:dev-graph-token}")
    private String internalToken;

    public GraphClient(OkHttpClient httpClient, ObjectMapper objectMapper) {
        this.httpClient = httpClient;
        this.objectMapper = objectMapper;
        this.statsClient = httpClient.newBuilder()
                .connectTimeout(2, TimeUnit.SECONDS)
                .readTimeout(8, TimeUnit.SECONDS)
                .callTimeout(8, TimeUnit.SECONDS)
                .build();
    }

    /** 用 rag 返回的 chunks 构图 */
    public Map<String, Object> ingest(Long kbId, Long docId, Integer userId, String filename,
                                      List<Map<String, Object>> chunks) {
        Map<String, Object> payload = new HashMap<>();
        payload.put("kb_id", kbId);
        payload.put("doc_id", docId);
        payload.put("user_id", userId);
        payload.put("filename", filename);
        payload.put("chunks", chunks == null ? List.of() : chunks);
        String json;
        try {
            json = objectMapper.writeValueAsString(payload);
        } catch (Exception e) {
            throw new BusinessException(1206, "构造图谱入库请求失败");
        }
        Request request = new Request.Builder()
                .url(base() + "/v1/ingest")
                .header("X-Internal-Token", internalToken)
                .post(RequestBody.create(json, JSON))
                .build();
        return execute(request, "图谱入库服务不可用");
    }

    /** GraphRAG 检索：返回 nodes/edges/context（契约 v2 支持 hops、paths） */
    public Map<String, Object> retrieve(String query, Long kbId, Integer userId, int topK) {
        return retrieve(query, kbId, userId, topK, null);
    }

    /** GraphRAG 检索（可指定 hops，v2 契约支持 1~2 跳） */
    public Map<String, Object> retrieve(String query, Long kbId, Integer userId, int topK, Integer hops) {
        Map<String, Object> payload = new HashMap<>();
        payload.put("query", query);
        payload.put("kb_id", kbId);
        payload.put("user_id", userId);
        payload.put("top_k", topK);
        if (hops != null) {
            payload.put("hops", hops);
        }
        String json;
        try {
            json = objectMapper.writeValueAsString(payload);
        } catch (Exception e) {
            throw new BusinessException(1206, "构造图谱检索请求失败");
        }
        Request request = new Request.Builder()
                .url(base() + "/v1/retrieve")
                .header("X-Internal-Token", internalToken)
                .post(RequestBody.create(json, JSON))
                .build();
        return execute(request, "GraphRAG 检索服务不可用");
    }

    /** 图谱可视化数据（nodes/edges），供前端 ECharts */
    public Map<String, Object> graph(Long kbId, Integer userId, int limit) {
        HttpUrl httpUrl = HttpUrl.parse(base() + "/v1/graph/" + kbId);
        if (httpUrl == null) {
            throw new BusinessException(1206, "graph-service 地址配置错误");
        }
        HttpUrl url = httpUrl.newBuilder()
                .addQueryParameter("user_id", String.valueOf(userId))
                .addQueryParameter("limit", String.valueOf(limit))
                .build();
        Request request = new Request.Builder()
                .url(url)
                .header("X-Internal-Token", internalToken)
                .get()
                .build();
        return execute(request, "图谱服务不可用");
    }

    /** 图谱统计（高级契约 v2 /v1/stats/{kb_id}），失败抛 1206 */
    public Map<String, Object> stats(Long kbId, Integer userId) {
        HttpUrl httpUrl = HttpUrl.parse(base() + "/v1/stats/" + kbId);
        if (httpUrl == null) {
            throw new BusinessException(1206, "graph-service 地址配置错误");
        }
        HttpUrl url = httpUrl.newBuilder()
                .addQueryParameter("user_id", String.valueOf(userId))
                .build();
        Request request = new Request.Builder()
                .url(url)
                .header("X-Internal-Token", internalToken)
                .get()
                .build();
        return executeStats(request, "图谱统计服务不可用");
    }

    /** 统计接口短超时版本：服务未实现（404）或不可用时返回 null，供 /kb/stats 降级 */
    public Map<String, Object> tryStats(Long kbId, Integer userId) {
        try {
            return stats(kbId, userId);
        } catch (Exception e) {
            log.debug("graph /v1/stats 暂不可用：{}", e.getMessage());
            return null;
        }
    }

    /** 图谱可视化数据的降级版本：失败返回 null（用于统计兜底计数） */
    public Map<String, Object> tryGraph(Long kbId, Integer userId, int limit) {
        try {
            return graph(kbId, userId, limit);
        } catch (Exception e) {
            log.debug("graph /v1/graph 暂不可用：{}", e.getMessage());
            return null;
        }
    }

    public boolean tryDeleteDoc(Long docId) {
        return tryDelete("/v1/doc/" + docId, "删除图谱文档");
    }

    public boolean tryDeleteKb(Long kbId) {
        return tryDelete("/v1/kb/" + kbId, "删除图谱知识库");
    }

    public Map<String, Object> health() {
        Map<String, Object> result = new HashMap<>();
        try {
            Request request = new Request.Builder().url(base() + "/health").get().build();
            try (Response response = httpClient.newCall(request).execute()) {
                result.put("ok", response.isSuccessful());
                result.put("status", response.code());
            }
        } catch (Exception e) {
            result.put("ok", false);
            result.put("message", e.getMessage());
        }
        return result;
    }

    private boolean tryDelete(String path, String action) {
        try {
            Request request = new Request.Builder()
                    .url(base() + path)
                    .header("X-Internal-Token", internalToken)
                    .delete()
                    .build();
            try (Response response = httpClient.newCall(request).execute()) {
                boolean ok = response.isSuccessful();
                if (!ok) {
                    log.warn("{}失败 {}，HTTP {}", action, path, response.code());
                }
                return ok;
            }
        } catch (Exception e) {
            log.warn("{}异常 {}：{}", action, path, e.getMessage());
            return false;
        }
    }

    private Map<String, Object> execute(Request request, String defaultMsg) {
        try (Response response = httpClient.newCall(request).execute()) {
            String body = response.body() == null ? "" : response.body().string();
            Map<String, Object> map;
            try {
                map = objectMapper.readValue(body, new TypeReference<Map<String, Object>>() { });
            } catch (Exception e) {
                log.error("graph-service 返回非 JSON：{}", body);
                throw new BusinessException(1206, defaultMsg + "（服务返回数据异常）");
            }
            if (!response.isSuccessful() || Boolean.FALSE.equals(map.get("ok"))) {
                String message = map.get("message") == null ? defaultMsg : String.valueOf(map.get("message"));
                throw new BusinessException(1206, message);
            }
            return map;
        } catch (IOException e) {
            log.error("调用 graph-service 失败：{}", e.getMessage());
            throw new BusinessException(1206, defaultMsg + "，请确认 graph-service 已启动");
        }
    }

    private Map<String, Object> executeStats(Request request, String defaultMsg) {
        try (Response response = statsClient.newCall(request).execute()) {
            String body = response.body() == null ? "" : response.body().string();
            Map<String, Object> map;
            try {
                map = objectMapper.readValue(body, new TypeReference<Map<String, Object>>() { });
            } catch (Exception e) {
                throw new BusinessException(1206, defaultMsg + "（服务返回数据异常）");
            }
            if (!response.isSuccessful() || Boolean.FALSE.equals(map.get("ok"))) {
                String message = map.get("message") == null ? defaultMsg : String.valueOf(map.get("message"));
                throw new BusinessException(1206, message);
            }
            return map;
        } catch (IOException e) {
            throw new BusinessException(1206, defaultMsg + "，请确认 graph-service 已启动");
        }
    }

    private String base() {
        return baseUrl.endsWith("/") ? baseUrl.substring(0, baseUrl.length() - 1) : baseUrl;
    }
}
