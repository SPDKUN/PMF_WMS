package com.neuedu.pmf.client;

import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import okhttp3.MediaType;
import okhttp3.MultipartBody;
import okhttp3.OkHttpClient;
import okhttp3.Request;
import okhttp3.RequestBody;
import okhttp3.Response;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;
import org.springframework.web.multipart.MultipartFile;

import java.io.IOException;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.TimeUnit;

/**
 * Python 人脸服务（face-service，127.0.0.1:8001）的 HTTP 客户端。
 * 只传图片、收 JSON；Java 不接触特征向量（向量由 Python 服务保存）。
 */
@Component
public class FaceClient {

    private static final MediaType IMAGE_JPEG = MediaType.parse("image/jpeg");

    @Value("${face.service.base-url:http://127.0.0.1:8001}")
    private String baseUrl;

    @Value("${face.service.token:dev-face-token}")
    private String internalToken;

    private final OkHttpClient httpClient = new OkHttpClient.Builder()
            .connectTimeout(5, TimeUnit.SECONDS)
            .readTimeout(20, TimeUnit.SECONDS)
            .writeTimeout(20, TimeUnit.SECONDS)
            .build();

    private final ObjectMapper objectMapper = new ObjectMapper();

    public Map<String, Object> enroll(Integer userId, MultipartFile file) {
        MultipartBody.Builder builder = new MultipartBody.Builder().setType(MultipartBody.FORM)
                .addFormDataPart("user_id", String.valueOf(userId))
                .addFormDataPart("file", "face.jpg", toRequestBody(file));
        return post("/v1/enroll", builder.build());
    }

    public Map<String, Object> verify(MultipartFile file, Integer userId) {
        MultipartBody.Builder builder = new MultipartBody.Builder().setType(MultipartBody.FORM)
                .addFormDataPart("file", "face.jpg", toRequestBody(file));
        if (userId != null) {
            builder.addFormDataPart("user_id", String.valueOf(userId));
        }
        return post("/v1/verify", builder.build());
    }

    public Map<String, Object> liveness(List<MultipartFile> frames) {
        MultipartBody.Builder builder = new MultipartBody.Builder().setType(MultipartBody.FORM);
        int index = 0;
        for (MultipartFile frame : frames) {
            builder.addFormDataPart("files", "frame-" + (++index) + ".jpg", toRequestBody(frame));
        }
        return post("/v1/liveness", builder.build());
    }

    public Map<String, Object> deleteTemplate(Integer userId) {
        Request request = new Request.Builder()
                .url(base() + "/v1/template/" + userId)
                .header("X-Internal-Token", internalToken)
                .delete()
                .build();
        return execute(request);
    }

    public Map<String, Object> templateStatus(Integer userId) {
        Request request = new Request.Builder()
                .url(base() + "/v1/status/" + userId)
                .header("X-Internal-Token", internalToken)
                .get()
                .build();
        return execute(request);
    }

    private Map<String, Object> post(String path, RequestBody body) {
        Request request = new Request.Builder()
                .url(base() + path)
                .header("X-Internal-Token", internalToken)
                .post(body)
                .build();
        return execute(request);
    }

    private RequestBody toRequestBody(MultipartFile file) {
        try {
            return RequestBody.create(IMAGE_JPEG, file.getBytes());
        } catch (IOException e) {
            throw new FaceClientException(1103, "读取上传图片失败");
        }
    }

    private Map<String, Object> execute(Request request) {
        try (Response response = httpClient.newCall(request).execute()) {
            String body = response.body() == null ? "" : response.body().string();
            Map<String, Object> map;
            try {
                map = objectMapper.readValue(body, new TypeReference<Map<String, Object>>() {});
            } catch (Exception e) {
                throw new FaceClientException(1107, "人脸服务返回数据异常");
            }
            if (!response.isSuccessful() || Boolean.FALSE.equals(map.get("ok"))) {
                String code = String.valueOf(map.getOrDefault("code", "FACE_ERROR"));
                String message = String.valueOf(map.getOrDefault("message", "人脸服务处理失败"));
                throw new FaceClientException(mapErrorCode(code), message);
            }
            return map;
        } catch (IOException e) {
            throw new FaceClientException(1107, "人脸服务暂不可用，请确认 face-service 已启动");
        }
    }

    private int mapErrorCode(String code) {
        if (code == null) return 1107;
        switch (code) {
            case "NO_FACE":
            case "MULTI_FACE":
                return 1101;
            case "LOW_QUALITY":
            case "BAD_IMAGE":
                return 1103;
            case "UNAUTHORIZED":
            case "FACE_ERROR":
            default:
                return 1107;
        }
    }

    private String base() {
        return baseUrl.endsWith("/") ? baseUrl.substring(0, baseUrl.length() - 1) : baseUrl;
    }

    /** 供健康检查/调试使用 */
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
}
