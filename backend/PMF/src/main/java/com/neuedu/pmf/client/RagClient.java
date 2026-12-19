package com.neuedu.pmf.client;

import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.neuedu.pmf.exception.BusinessException;
import okhttp3.HttpUrl;
import okhttp3.MediaType;
import okhttp3.MultipartBody;
import okhttp3.OkHttpClient;
import okhttp3.Request;
import okhttp3.RequestBody;
import okhttp3.Response;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;
import org.springframework.web.multipart.MultipartFile;

import java.io.IOException;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.TimeUnit;

/**
 * rag-service（Python/FastAPI，127.0.0.1:8002）HTTP 客户端。
 * 复用 Spring 容器里的 OkHttpClient Bean；所有请求带 X-Internal-Token。
 * 失败统一抛 BusinessException（1203/1204/1205），由 GlobalExceptionHandler 转统一返回。
 */
@Component
public class RagClient {

    private static final Logger log = LoggerFactory.getLogger(RagClient.class);

    private static final MediaType JSON = MediaType.parse("application/json; charset=utf-8");
    private static final MediaType OCTET_STREAM = MediaType.parse("application/octet-stream");

    private final OkHttpClient httpClient;
    /** 统计类接口用短超时，避免 Python 服务卡住拖慢 /kb/{kbId}/stats */
    private final OkHttpClient statsClient;
    private final ObjectMapper objectMapper;

    @Value("${rag.service.base-url:http://127.0.0.1:8002}")
    private String baseUrl;

    @Value("${rag.service.token:dev-rag-token}")
    private String internalToken;

    public RagClient(OkHttpClient httpClient, ObjectMapper objectMapper) {
        this.httpClient = httpClient;
        this.objectMapper = objectMapper;
        this.statsClient = httpClient.newBuilder()
                .connectTimeout(2, TimeUnit.SECONDS)
                .readTimeout(5, TimeUnit.SECONDS)
                .callTimeout(5, TimeUnit.SECONDS)
                .build();
    }

    /** 上传文档并解析/切块/向量化；返回 chunks/chars/chunks_data 等 */
    public Map<String, Object> ingest(MultipartFile file, Long kbId, Long docId, Integer userId, String filename) {
        MultipartBody.Builder builder = new MultipartBody.Builder().setType(MultipartBody.FORM)
                .addFormDataPart("kb_id", String.valueOf(kbId))
                .addFormDataPart("doc_id", String.valueOf(docId))
                .addFormDataPart("user_id", String.valueOf(userId))
                .addFormDataPart("filename", filename == null ? "" : filename);
        try {
            builder.addFormDataPart("file",
                    filename == null || filename.isEmpty() ? "document" : filename,
                    RequestBody.create(file.getBytes(), OCTET_STREAM));
        } catch (IOException e) {
            throw new BusinessException(1208, "读取上传文件失败：" + e.getMessage());
        }
        Request request = new Request.Builder()
                .url(base() + "/v1/ingest")
                .header("X-Internal-Token", internalToken)
                .post(builder.build())
                .build();
        return execute(request, 1205, "RAG 服务解析失败");
    }

    /** 知识库问答；graphContext 为 GraphRAG 检索出的实体关系文本 */
    public Map<String, Object> chat(String question, Long kbId, Integer userId, String mode,
                                    String graphContext, List<Map<String, Object>> history) {
        Map<String, Object> payload = new HashMap<>();
        payload.put("question", question);
        payload.put("kb_id", kbId);
        payload.put("user_id", userId);
        payload.put("mode", mode);
        if (graphContext != null && !graphContext.isEmpty()) {
            payload.put("graph_context", graphContext);
        }
        if (history != null && !history.isEmpty()) {
            payload.put("history", history);
        }
        String json;
        try {
            json = objectMapper.writeValueAsString(payload);
        } catch (Exception e) {
            throw new BusinessException(1205, "构造 RAG 请求失败");
        }
        Request request = new Request.Builder()
                .url(base() + "/v1/chat")
                .header("X-Internal-Token", internalToken)
                .post(RequestBody.create(json, JSON))
                .build();
        return execute(request, 1205, "RAG 问答服务不可用");
    }

    /** 语义检索（代理 /v1/retrieve），供 /kb/{kbId}/search；失败抛 1205 */
    public Map<String, Object> retrieve(String query, Long kbId, Integer userId, int topK) {
        Map<String, Object> payload = new HashMap<>();
        payload.put("query", query);
        payload.put("kb_id", kbId);
        payload.put("user_id", userId);
        payload.put("top_k", topK);
        String json;
        try {
            json = objectMapper.writeValueAsString(payload);
        } catch (Exception e) {
            throw new BusinessException(1205, "构造 RAG 检索请求失败");
        }
        Request request = new Request.Builder()
                .url(base() + "/v1/retrieve")
                .header("X-Internal-Token", internalToken)
                .post(RequestBody.create(json, JSON))
                .build();
        return execute(request, 1205, "RAG 检索服务不可用");
    }

    /** 知识库统计（高级契约 v2 /v1/stats），失败抛 1205 */
    public Map<String, Object> stats(Long kbId, Integer userId) {
        HttpUrl httpUrl = HttpUrl.parse(base() + "/v1/stats");
        if (httpUrl == null) {
            throw new BusinessException(1205, "rag-service 地址配置错误");
        }
        HttpUrl url = httpUrl.newBuilder()
                .addQueryParameter("kb_id", String.valueOf(kbId))
                .addQueryParameter("user_id", String.valueOf(userId))
                .build();
        Request request = new Request.Builder()
                .url(url)
                .header("X-Internal-Token", internalToken)
                .get()
                .build();
        return executeStats(request, 1205, "RAG 统计服务不可用");
    }

    /** 统计接口短超时版本：服务未实现（404）或不可用时返回 null，供 /kb/stats 降级 */
    public Map<String, Object> tryStats(Long kbId, Integer userId) {
        try {
            return stats(kbId, userId);
        } catch (Exception e) {
            log.debug("rag /v1/stats 暂不可用：{}", e.getMessage());
            return null;
        }
    }

    /** 删除某文档的向量（尽力而为，不阻断业务删除） */
    public boolean tryDeleteDoc(Long docId) {
        return tryDelete("/v1/doc/" + docId, "删除文档向量");
    }

    /** 删除整个知识库的向量（尽力而为） */
    public boolean tryDeleteKb(Long kbId) {
        return tryDelete("/v1/kb/" + kbId, "删除知识库向量");
    }

    /** 健康检查（排障用） */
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

    private Map<String, Object> execute(Request request, int defaultCode, String defaultMsg) {
        try (Response response = httpClient.newCall(request).execute()) {
            String body = response.body() == null ? "" : response.body().string();
            Map<String, Object> map;
            try {
                map = objectMapper.readValue(body, new TypeReference<Map<String, Object>>() { });
            } catch (Exception e) {
                log.error("RAG 服务返回非 JSON：{}", body);
                throw new BusinessException(defaultCode, defaultMsg + "（服务返回数据异常）");
            }
            if (!response.isSuccessful() || Boolean.FALSE.equals(map.get("ok"))) {
                String code = map.get("code") == null ? "" : String.valueOf(map.get("code"));
                String message = map.get("message") == null ? defaultMsg : String.valueOf(map.get("message"));
                throw new BusinessException(mapErrorCode(code, defaultCode), message);
            }
            return map;
        } catch (IOException e) {
            log.error("调用 RAG 服务失败：{}", e.getMessage());
            throw new BusinessException(defaultCode, defaultMsg + "，请确认 rag-service 已启动");
        }
    }

    private Map<String, Object> executeStats(Request request, int defaultCode, String defaultMsg) {
        try (Response response = statsClient.newCall(request).execute()) {
            String body = response.body() == null ? "" : response.body().string();
            Map<String, Object> map;
            try {
                map = objectMapper.readValue(body, new TypeReference<Map<String, Object>>() { });
            } catch (Exception e) {
                throw new BusinessException(defaultCode, defaultMsg + "（服务返回数据异常）");
            }
            if (!response.isSuccessful() || Boolean.FALSE.equals(map.get("ok"))) {
                String message = map.get("message") == null ? defaultMsg : String.valueOf(map.get("message"));
                throw new BusinessException(defaultCode, message);
            }
            return map;
        } catch (IOException e) {
            throw new BusinessException(defaultCode, defaultMsg + "，请确认 rag-service 已启动");
        }
    }

    private int mapErrorCode(String code, int defaultCode) {
        if ("UNSUPPORTED_TYPE".equals(code)) {
            return 1203;
        }
        if ("PARSE_ERROR".equals(code) || "EMPTY_TEXT".equals(code)) {
            return 1204;
        }
        return defaultCode;
    }

    private String base() {
        return baseUrl.endsWith("/") ? baseUrl.substring(0, baseUrl.length() - 1) : baseUrl;
    }
}
