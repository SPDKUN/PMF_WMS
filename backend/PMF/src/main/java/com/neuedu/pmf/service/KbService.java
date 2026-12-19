package com.neuedu.pmf.service;

import com.neuedu.pmf.vo.KbChatMessageVO;
import com.neuedu.pmf.vo.KbChatRequest;
import com.neuedu.pmf.vo.KbChatResponse;
import com.neuedu.pmf.vo.KbDocumentVO;
import com.neuedu.pmf.vo.KbFileDownload;
import com.neuedu.pmf.vo.KbOverviewVO;
import com.neuedu.pmf.vo.KbSearchVO;
import com.neuedu.pmf.vo.KbStatsVO;
import com.neuedu.pmf.vo.KbVO;
import org.springframework.web.multipart.MultipartFile;
import org.springframework.web.servlet.mvc.method.annotation.SseEmitter;

import java.util.List;
import java.util.Map;

/**
 * 阶段2 任务2/3：知识库 / RAG / GraphRAG 业务接口。
 * 所有方法都以当前 JWT userId 做归属校验（用户隔离）。
 */
public interface KbService {

    List<KbVO> listKbs(Integer userId);

    KbVO createKb(Integer userId, String name, String description);

    KbVO updateKb(Integer userId, Long kbId, String name, String description);

    /** 删除 KB + 各文档向量/图谱 + 本地文件 */
    Map<String, Object> deleteKb(Integer userId, Long kbId);

    List<KbDocumentVO> listDocuments(Integer userId, Long kbId);

    /** 上传文档：非公开目录落盘 -> 建 doc(status=0) -> 同步 RAG 向量化 + 图谱构图 */
    KbDocumentVO uploadDocument(Integer userId, Long kbId, MultipartFile file);

    /** 替换文档：先存新文件，再删旧向量/图谱/旧文件，最后重建 */
    KbDocumentVO replaceDocument(Integer userId, Long docId, MultipartFile file);

    Map<String, Object> deleteDocument(Integer userId, Long docId);

    KbFileDownload downloadDocument(Integer userId, Long docId);

    /** 代理 graph-service 的图谱数据（nodes/edges） */
    Map<String, Object> graph(Integer userId, Long kbId, Integer limit);

    /** 知识库问答：rag 直接调 /v1/chat；graph 先 /v1/retrieve 再带 graph_context 调 /v1/chat */
    KbChatResponse chat(Integer userId, Long kbId, KbChatRequest request);

    // ==================== 高级契约 v2 ====================

    /** KB 统计：MySQL 聚合 + rag /v1/stats + graph /v1/stats（服务不可用时自动降级） */
    KbStatsVO getStats(Integer userId, Long kbId);

    /** 当前用户所有 KB 聚合概览 */
    KbOverviewVO getOverview(Integer userId);

    /** 语义检索（代理 rag /v1/retrieve） */
    KbSearchVO search(Integer userId, Long kbId, String query, Integer topK);

    /** 该 KB 最近的问答历史（kb_chat_message，时间正序） */
    List<KbChatMessageVO> listMessages(Integer userId, Long kbId, Integer limit);

    /** SSE 流式问答：stage/retrieval/graph/token/done/error 事件，超时 180s */
    SseEmitter chatStream(Integer userId, Long kbId, String question, String mode, String sessionId);
}
