package com.neuedu.pmf.vo;

import lombok.Data;

import java.util.ArrayList;
import java.util.List;
import java.util.Map;

/**
 * 语义检索测试结果（高级契约 v2）：代理 rag /v1/retrieve。
 * results 元素：docId / chunkId / filename / index / text / score
 */
@Data
public class KbSearchVO {
    private String query;
    private Integer topK;
    private List<Map<String, Object>> results = new ArrayList<>();
}
