package com.neuedu.pmf.controller;

import com.neuedu.pmf.common.ResultData;
import com.neuedu.pmf.exception.BusinessException;
import com.neuedu.pmf.service.KbService;
import com.neuedu.pmf.vo.KbChatRequest;
import com.neuedu.pmf.vo.KbFileDownload;
import jakarta.servlet.http.HttpServletRequest;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.core.io.Resource;
import org.springframework.http.ContentDisposition;
import org.springframework.http.HttpHeaders;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.multipart.MaxUploadSizeExceededException;
import org.springframework.web.multipart.MultipartFile;
import org.springframework.web.servlet.mvc.method.annotation.SseEmitter;

import java.nio.charset.StandardCharsets;
import java.util.Map;

/**
 * 阶段2 任务2/3：知识库 / RAG / GraphRAG 接口。
 * 全部接口需要 JWT（未被 JwtAuthenticationFilter 放行），使用过滤器写入的 userId 做用户隔离。
 */
@RestController
@RequestMapping("/kb")
public class KbController {

    @Autowired
    private KbService kbService;

    // ==================== 知识库 ====================

    /** 当前用户知识库列表（含 docCount） */
    @GetMapping("/list")
    public ResultData list(HttpServletRequest request) {
        return ResultData.success(kbService.listKbs(currentUserId(request)));
    }

    /** 新建知识库：{name, description} */
    @PostMapping
    public ResultData create(@RequestBody Map<String, Object> body, HttpServletRequest request) {
        return ResultData.success(kbService.createKb(
                currentUserId(request), str(body, "name"), str(body, "description")));
    }

    /** 重命名/改描述：{name, description} */
    @PutMapping("/{kbId}")
    public ResultData update(@PathVariable("kbId") Long kbId,
                             @RequestBody Map<String, Object> body,
                             HttpServletRequest request) {
        return ResultData.success(kbService.updateKb(
                currentUserId(request), kbId, str(body, "name"), str(body, "description")));
    }

    /** 删除知识库（含文档、向量、图谱、文件） */
    @DeleteMapping("/{kbId}")
    public ResultData delete(@PathVariable("kbId") Long kbId, HttpServletRequest request) {
        return ResultData.success(kbService.deleteKb(currentUserId(request), kbId));
    }

    // ==================== 文档 ====================

    /** 知识库文档列表 */
    @GetMapping("/{kbId}/documents")
    public ResultData documents(@PathVariable("kbId") Long kbId, HttpServletRequest request) {
        return ResultData.success(kbService.listDocuments(currentUserId(request), kbId));
    }

    /** 上传文档（multipart，字段名 file）：同步解析/向量化/构图 */
    @PostMapping("/{kbId}/documents")
    public ResultData upload(@PathVariable("kbId") Long kbId,
                             @RequestParam(value = "file", required = false) MultipartFile file,
                             HttpServletRequest request) {
        return ResultData.success(kbService.uploadDocument(currentUserId(request), kbId, file));
    }

    /** 替换文档（multipart，字段名 file）：删旧向量/图谱后重建 */
    @PutMapping("/documents/{docId}")
    public ResultData replace(@PathVariable("docId") Long docId,
                              @RequestParam(value = "file", required = false) MultipartFile file,
                              HttpServletRequest request) {
        return ResultData.success(kbService.replaceDocument(currentUserId(request), docId, file));
    }

    /** 删除文档（含向量、图谱、文件） */
    @DeleteMapping("/documents/{docId}")
    public ResultData deleteDocument(@PathVariable("docId") Long docId, HttpServletRequest request) {
        return ResultData.success(kbService.deleteDocument(currentUserId(request), docId));
    }

    /** 下载原文件（鉴权 + 归属校验，非公开目录） */
    @GetMapping("/documents/{docId}/download")
    public ResponseEntity<Resource> download(@PathVariable("docId") Long docId,
                                             HttpServletRequest request) {
        KbFileDownload download = kbService.downloadDocument(currentUserId(request), docId);
        ContentDisposition disposition = ContentDisposition.attachment()
                .filename(download.getFilename(), StandardCharsets.UTF_8)
                .build();
        return ResponseEntity.ok()
                .header(HttpHeaders.CONTENT_DISPOSITION, disposition.toString())
                .contentType(MediaType.parseMediaType(download.getContentType()))
                .body(download.getResource());
    }

    // ==================== 图谱 / 问答 ====================

    /** 代理 graph-service 的图谱数据，供前端 ECharts */
    @GetMapping("/{kbId}/graph")
    public ResultData graph(@PathVariable("kbId") Long kbId,
                            @RequestParam(value = "limit", required = false) Integer limit,
                            HttpServletRequest request) {
        return ResultData.success(kbService.graph(currentUserId(request), kbId, limit));
    }

    /** 知识库问答：{question, mode: "rag"|"graph", history: [], sessionId?} */
    @PostMapping("/{kbId}/chat")
    public ResultData chat(@PathVariable("kbId") Long kbId,
                           @RequestBody KbChatRequest body,
                           HttpServletRequest request) {
        return ResultData.success(kbService.chat(currentUserId(request), kbId, body));
    }

    // ==================== 高级契约 v2：统计 / 检索 / 历史 / 流式 ====================

    /** 当前用户所有知识库聚合概览（AI 能力中心首页） */
    @GetMapping("/overview")
    public ResultData overview(HttpServletRequest request) {
        return ResultData.success(kbService.getOverview(currentUserId(request)));
    }

    /** 知识库统计：MySQL 聚合 + rag /v1/stats + graph /v1/stats（服务异常自动降级） */
    @GetMapping("/{kbId}/stats")
    public ResultData stats(@PathVariable("kbId") Long kbId, HttpServletRequest request) {
        return ResultData.success(kbService.getStats(currentUserId(request), kbId));
    }

    /** 语义检索测试：代理 rag /v1/retrieve，返回 docId/filename/text/score */
    @GetMapping("/{kbId}/search")
    public ResultData search(@PathVariable("kbId") Long kbId,
                             @RequestParam("q") String q,
                             @RequestParam(value = "topK", required = false) Integer topK,
                             HttpServletRequest request) {
        return ResultData.success(kbService.search(currentUserId(request), kbId, q, topK));
    }

    /** 该 KB 最近问答历史（kb_chat_message，时间正序） */
    @GetMapping("/{kbId}/messages")
    public ResultData messages(@PathVariable("kbId") Long kbId,
                               @RequestParam(value = "limit", required = false) Integer limit,
                               HttpServletRequest request) {
        return ResultData.success(kbService.listMessages(currentUserId(request), kbId, limit));
    }

    /** SSE 流式问答：stage/retrieval/graph/token/done/error，超时 180s */
    @GetMapping(value = "/{kbId}/chat/stream", produces = MediaType.TEXT_EVENT_STREAM_VALUE)
    public SseEmitter chatStream(@PathVariable("kbId") Long kbId,
                                 @RequestParam("question") String question,
                                 @RequestParam(value = "mode", required = false) String mode,
                                 @RequestParam(value = "sessionId", required = false) String sessionId,
                                 HttpServletRequest request) {
        return kbService.chatStream(currentUserId(request), kbId, question, mode, sessionId);
    }

    // ==================== 辅助 ====================

    /** 超过 Spring multipart 上限时返回契约错误码 1207 */
    @ExceptionHandler(MaxUploadSizeExceededException.class)
    public ResultData handleMaxUploadSize(MaxUploadSizeExceededException e) {
        return ResultData.fail(1207, "文件过大，单个文件不能超过 20MB");
    }

    private Integer currentUserId(HttpServletRequest request) {
        Object value = request.getAttribute("userId");
        if (value == null) {
            throw new BusinessException(1002, "令牌无效或已过期，请先登录");
        }
        return ((Number) value).intValue();
    }

    private String str(Map<String, Object> body, String key) {
        if (body == null) {
            return null;
        }
        Object value = body.get(key);
        return value == null ? null : String.valueOf(value);
    }
}
