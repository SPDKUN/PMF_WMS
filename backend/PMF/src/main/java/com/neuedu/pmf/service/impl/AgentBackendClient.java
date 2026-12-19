package com.neuedu.pmf.service.impl;

import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.neuedu.pmf.entity.User;
import com.neuedu.pmf.exception.BusinessException;
import com.neuedu.pmf.mapper.UserMapper;
import com.neuedu.pmf.util.JwtUtil;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;

import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.time.Duration;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;

/**
 * Agent 的工具层：复用项目现有 REST 接口（/batch、/inbound/create、/inventory/...）。
 * 用当前用户 JWT 调用自身后端，保证权限/事务/校验逻辑与手工页面完全一致。
 */
@Component
public class AgentBackendClient {

    private final ObjectMapper objectMapper = new ObjectMapper();
    private final HttpClient httpClient = HttpClient.newBuilder()
            .connectTimeout(Duration.ofSeconds(3))
            .build();

    @Autowired private JwtUtil jwtUtil;
    @Autowired private UserMapper userMapper;

    @Value("$" + "{server.port:8088}")
    private int serverPort;

    private String baseUrl() {
        return "http://127.0.0.1:" + serverPort;
    }

    private String token(int userId) {
        User user = userMapper.findById(userId);
        if (user == null) throw new BusinessException(1002, "用户不存在或登录已失效");
        return jwtUtil.generateToken((long) userId, user.getUsername());
    }

    public Object getData(int userId, String path) {
        try {
            HttpRequest request = HttpRequest.newBuilder()
                    .uri(URI.create(baseUrl() + path))
                    .timeout(Duration.ofSeconds(20))
                    .header("Authorization", "Bearer " + token(userId))
                    .GET()
                    .build();
            HttpResponse<String> response = httpClient.send(request, HttpResponse.BodyHandlers.ofString());
            Map<String, Object> body = objectMapper.readValue(response.body(), new TypeReference<Map<String, Object>>() {});
            if (toInt(body.get("code")) != 200) {
                throw new BusinessException(1304, body.get("msg") == null ? "系统接口返回失败" : String.valueOf(body.get("msg")));
            }
            return body.get("data");
        } catch (BusinessException e) {
            throw e;
        } catch (Exception e) {
            throw new BusinessException(1304, "调用系统接口失败：" + e.getMessage());
        }
    }

    public List<Map<String, Object>> getList(int userId, String path) {
        Object data = getData(userId, path);
        if (data instanceof List) {
            List<Map<String, Object>> list = new ArrayList<>();
            for (Object item : (List<?>) data) {
                if (item instanceof Map) {
                    @SuppressWarnings("unchecked")
                    Map<String, Object> map = (Map<String, Object>) item;
                    list.add(map);
                }
            }
            return list;
        }
        return new ArrayList<>();
    }

    public Map<String, Object> post(int userId, String path, Object payload) {
        try {
            String bodyJson = objectMapper.writeValueAsString(payload);
            HttpRequest request = HttpRequest.newBuilder()
                    .uri(URI.create(baseUrl() + path))
                    .timeout(Duration.ofSeconds(30))
                    .header("Authorization", "Bearer " + token(userId))
                    .header("Content-Type", "application/json")
                    .POST(HttpRequest.BodyPublishers.ofString(bodyJson))
                    .build();
            HttpResponse<String> response = httpClient.send(request, HttpResponse.BodyHandlers.ofString());
            Map<String, Object> body = objectMapper.readValue(response.body(), new TypeReference<Map<String, Object>>() {});
            if (toInt(body.get("code")) != 200) {
                throw new BusinessException(1304, body.get("msg") == null ? "操作失败" : String.valueOf(body.get("msg")));
            }
            Object data = body.get("data");
            if (data instanceof Map) {
                @SuppressWarnings("unchecked")
                Map<String, Object> map = (Map<String, Object>) data;
                return map;
            }
            return new java.util.LinkedHashMap<>();
        } catch (BusinessException e) {
            throw e;
        } catch (Exception e) {
            throw new BusinessException(1304, "执行系统操作失败：" + e.getMessage());
        }
    }

    private Integer toInt(Object value) {
        if (value == null) return null;
        try { return Integer.parseInt(String.valueOf(value)); } catch (Exception e) { return null; }
    }
}