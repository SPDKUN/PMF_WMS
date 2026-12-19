package com.neuedu.pmf.service;

import java.util.Map;

/**
 * AI 能力中心服务状态：探测 llm(8004) / rag(8002) / graph(8003) / face(8001)。
 */
public interface SystemStatusService {

    /**
     * 契约 v2 结构：
     * {"llm":{"online":true,"model":"...","embedding":"bge-small-zh-v1.5"},
     *  "rag":{"online":true,"embedding":"...","llm":"local_http"},
     *  "graph":{"online":true,"backend":"neo4j"},
     *  "face":{"online":false}}
     */
    Map<String, Object> status();
}
