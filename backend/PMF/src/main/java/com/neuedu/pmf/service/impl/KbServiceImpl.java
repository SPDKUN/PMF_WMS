package com.neuedu.pmf.service.impl;

import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.neuedu.pmf.client.GraphClient;
import com.neuedu.pmf.client.HealthProbeClient;
import com.neuedu.pmf.client.RagClient;
import com.neuedu.pmf.entity.KbChatMessage;
import com.neuedu.pmf.entity.KbDocument;
import com.neuedu.pmf.entity.KbKnowledgeBase;
import com.neuedu.pmf.exception.BusinessException;
import com.neuedu.pmf.mapper.KbChatMessageMapper;
import com.neuedu.pmf.mapper.KbDocumentMapper;
import com.neuedu.pmf.mapper.KbKnowledgeBaseMapper;
import com.neuedu.pmf.service.KbService;
import com.neuedu.pmf.vo.KbChatMessageVO;
import com.neuedu.pmf.vo.KbChatRequest;
import com.neuedu.pmf.vo.KbChatResponse;
import com.neuedu.pmf.vo.KbDocumentVO;
import com.neuedu.pmf.vo.KbFileDownload;
import com.neuedu.pmf.vo.KbOverviewVO;
import com.neuedu.pmf.vo.KbSearchVO;
import com.neuedu.pmf.vo.KbStatsVO;
import com.neuedu.pmf.vo.KbVO;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.core.io.FileSystemResource;
import org.springframework.stereotype.Service;
import org.springframework.web.multipart.MultipartFile;
import org.springframework.web.servlet.mvc.method.annotation.SseEmitter;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.nio.file.StandardOpenOption;
import java.security.MessageDigest;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Objects;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.Executor;

/**
 * 阶段2 任务2/3：知识库 / 文档 / RAG / GraphRAG 业务实现。
 *
 * 实现要点：
 * 1) 用户隔离：kb.user_id / doc.user_id 必须等于 JWT userId，否则 1201/1202；
 * 2) 文件非公开存储：{KB_UPLOAD_ROOT}/{userId}/{uuid}.{ext}（默认 ./project/upload/kb/），不进 /upload/**；
 * 3) 同步入库：落盘 -> 插 doc(status=0) -> rag /v1/ingest -> graph /v1/ingest(chunks) -> 回写状态；
 * 4) 删除尽力而为：rag/graph 不清文件与 DB 删除，删除失败只记日志不阻断。
 */
@Service
public class KbServiceImpl implements KbService {

    private static final Logger log = LoggerFactory.getLogger(KbServiceImpl.class);

    /** 契约允许的文档类型 */
    private static final Set<String> ALLOWED_TYPES = new LinkedHashSet<>(
            Arrays.asList("txt", "md", "pdf", "docx", "xlsx", "csv"));
    private static final long MAX_FILE_SIZE = 20L * 1024 * 1024;
    private static final int MAX_NAME_LENGTH = 100;
    private static final int MAX_DESCRIPTION_LENGTH = 500;
    private static final int MAX_QUESTION_LENGTH = 2000;

    private final KbKnowledgeBaseMapper kbMapper;
    private final KbDocumentMapper docMapper;
    private final KbChatMessageMapper msgMapper;
    private final RagClient ragClient;
    private final GraphClient graphClient;
    private final HealthProbeClient healthProbe;
    private final Executor sseExecutor;
    private final ObjectMapper objectMapper;

    @Value("${kb.upload.root-path:./project/upload/kb/}")
    private String rootPath;

    @Value("${rag.service.base-url:http://127.0.0.1:8002}")
    private String ragServiceBaseUrl;

    @Value("${graph.service.base-url:http://127.0.0.1:8003}")
    private String graphServiceBaseUrl;

    public KbServiceImpl(KbKnowledgeBaseMapper kbMapper,
                         KbDocumentMapper docMapper,
                         KbChatMessageMapper msgMapper,
                         RagClient ragClient,
                         GraphClient graphClient,
                         HealthProbeClient healthProbe,
                         @Qualifier("kbSseExecutor") Executor sseExecutor,
                         ObjectMapper objectMapper) {
        this.kbMapper = kbMapper;
        this.docMapper = docMapper;
        this.msgMapper = msgMapper;
        this.ragClient = ragClient;
        this.graphClient = graphClient;
        this.healthProbe = healthProbe;
        this.sseExecutor = sseExecutor;
        this.objectMapper = objectMapper;
    }

    // ==================== 知识库 ====================

    @Override
    public List<KbVO> listKbs(Integer userId) {
        ArrayList<KbKnowledgeBase> list = kbMapper.listByUser(userId);
        List<KbVO> result = new ArrayList<>(list.size());
        for (KbKnowledgeBase kb : list) {
            result.add(toKbVO(kb));
        }
        return result;
    }

    @Override
    public KbVO createKb(Integer userId, String name, String description) {
        String normalizedName = name == null ? "" : name.trim();
        if (normalizedName.isEmpty()) {
            throw new BusinessException(400, "知识库名称不能为空");
        }
        if (normalizedName.length() > MAX_NAME_LENGTH) {
            throw new BusinessException(400, "知识库名称不能超过 " + MAX_NAME_LENGTH + " 个字符");
        }
        String normalizedDescription = normalizeDescription(description);
        if (kbMapper.findByUserAndName(userId, normalizedName) != null) {
            throw new BusinessException(400, "同名知识库已存在");
        }
        KbKnowledgeBase kb = new KbKnowledgeBase();
        kb.setUserId(userId);
        kb.setName(normalizedName);
        kb.setDescription(normalizedDescription);
        kb.setIsSystem(0);
        kb.setDocCount(0);
        kbMapper.save(kb);
        log.info("创建知识库 kb={} user={} name={}", kb.getKbId(), userId, normalizedName);
        return toKbVO(kbMapper.findById(kb.getKbId()));
    }

    @Override
    public KbVO updateKb(Integer userId, Long kbId, String name, String description) {
        KbKnowledgeBase kb = requireOwnedKb(userId, kbId);
        String normalizedName = name == null || name.trim().isEmpty() ? kb.getName() : name.trim();
        if (normalizedName.length() > MAX_NAME_LENGTH) {
            throw new BusinessException(400, "知识库名称不能超过 " + MAX_NAME_LENGTH + " 个字符");
        }
        if (!normalizedName.equals(kb.getName())) {
            KbKnowledgeBase exists = kbMapper.findByUserAndName(userId, normalizedName);
            if (exists != null && !Objects.equals(exists.getKbId(), kbId)) {
                throw new BusinessException(400, "同名知识库已存在");
            }
            kb.setName(normalizedName);
        }
        if (description != null) {
            kb.setDescription(normalizeDescription(description));
        }
        kbMapper.update(kb);
        return toKbVO(kbMapper.findById(kbId));
    }

    @Override
    public Map<String, Object> deleteKb(Integer userId, Long kbId) {
        KbKnowledgeBase kb = requireOwnedKb(userId, kbId);
        ArrayList<KbDocument> docs = docMapper.listByKb(kbId, userId);
        int fileDeleted = 0;
        int ragDeleted = 0;
        int graphDeleted = 0;
        for (KbDocument doc : docs) {
            if (ragClient.tryDeleteDoc(doc.getDocId())) {
                ragDeleted++;
            }
            if (graphClient.tryDeleteDoc(doc.getDocId())) {
                graphDeleted++;
            }
            if (deleteStoredFile(doc.getStoragePath())) {
                fileDeleted++;
            }
        }
        ragClient.tryDeleteKb(kbId);
        graphClient.tryDeleteKb(kbId);
        docMapper.deleteByKb(kbId);
        msgMapper.deleteByKb(kbId);
        kbMapper.deleteById(kbId);
        log.info("删除知识库 kb={} user={} 文档{} 文件{}", kbId, userId, docs.size(), fileDeleted);
        Map<String, Object> result = new LinkedHashMap<>();
        result.put("deleted", true);
        result.put("kbId", kbId);
        result.put("documents", docs.size());
        result.put("files", fileDeleted);
        result.put("ragDeleted", ragDeleted);
        result.put("graphDeleted", graphDeleted);
        return result;
    }

    // ==================== 文档 ====================

    @Override
    public List<KbDocumentVO> listDocuments(Integer userId, Long kbId) {
        requireOwnedKb(userId, kbId);
        ArrayList<KbDocument> docs = docMapper.listByKb(kbId, userId);
        List<KbDocumentVO> result = new ArrayList<>(docs.size());
        for (KbDocument doc : docs) {
            result.add(toDocumentVO(doc));
        }
        return result;
    }

    @Override
    public KbDocumentVO uploadDocument(Integer userId, Long kbId, MultipartFile file) {
        requireOwnedKb(userId, kbId);
        StoredFile stored = storeFile(userId, file);

        KbDocument doc = new KbDocument();
        doc.setKbId(kbId);
        doc.setUserId(userId);
        doc.setFilename(stored.filename());
        doc.setFileType(stored.fileType());
        doc.setFileSize(stored.size());
        doc.setStoragePath(stored.storagePath());
        doc.setSha256(stored.sha256());
        doc.setStatus(0);
        doc.setChunkCount(0);
        doc.setCharCount(0);
        doc.setGraphStatus(0);
        docMapper.save(doc);

        ingestDocument(doc, file);
        return toDocumentVO(docMapper.findById(doc.getDocId()));
    }

    @Override
    public KbDocumentVO replaceDocument(Integer userId, Long docId, MultipartFile file) {
        KbDocument doc = requireOwnedDocument(userId, docId);
        requireOwnedKb(userId, doc.getKbId());

        // 先保存新文件（校验失败不会破坏旧文档）
        StoredFile stored = storeFile(userId, file);

        ragClient.tryDeleteDoc(docId);
        graphClient.tryDeleteDoc(docId);
        deleteStoredFile(doc.getStoragePath());

        doc.setFilename(stored.filename());
        doc.setFileType(stored.fileType());
        doc.setFileSize(stored.size());
        doc.setStoragePath(stored.storagePath());
        doc.setSha256(stored.sha256());
        docMapper.updateFile(doc);

        ingestDocument(doc, file);
        return toDocumentVO(docMapper.findById(docId));
    }

    @Override
    public Map<String, Object> deleteDocument(Integer userId, Long docId) {
        KbDocument doc = requireOwnedDocument(userId, docId);
        requireOwnedKb(userId, doc.getKbId());

        boolean ragDeleted = ragClient.tryDeleteDoc(docId);
        boolean graphDeleted = graphClient.tryDeleteDoc(docId);
        boolean fileDeleted = deleteStoredFile(doc.getStoragePath());
        docMapper.deleteById(docId);
        kbMapper.refreshDocCount(doc.getKbId());
        log.info("删除文档 doc={} user={} file={} rag={} graph={}",
                docId, userId, fileDeleted, ragDeleted, graphDeleted);

        Map<String, Object> result = new LinkedHashMap<>();
        result.put("deleted", true);
        result.put("docId", docId);
        result.put("fileDeleted", fileDeleted);
        result.put("ragDeleted", ragDeleted);
        result.put("graphDeleted", graphDeleted);
        return result;
    }

    @Override
    public KbFileDownload downloadDocument(Integer userId, Long docId) {
        KbDocument doc = requireOwnedDocument(userId, docId);
        requireOwnedKb(userId, doc.getKbId());
        Path path = resolveStored(doc.getStoragePath());
        if (!Files.exists(path) || !Files.isRegularFile(path)) {
            throw new BusinessException(1202, "文档文件不存在或已被清理");
        }
        return new KbFileDownload(doc.getFilename(), contentTypeOf(doc), new FileSystemResource(path));
    }

    // ==================== 图谱 / 问答 ====================

    @Override
    public Map<String, Object> graph(Integer userId, Long kbId, Integer limit) {
        requireOwnedKb(userId, kbId);
        int safeLimit = limit == null ? 300 : Math.max(1, Math.min(limit, 1000));
        Map<String, Object> graphResult = graphClient.graph(kbId, userId, safeLimit);
        Map<String, Object> data = new LinkedHashMap<>();
        data.put("nodes", graphResult.get("nodes") == null ? new ArrayList<>() : graphResult.get("nodes"));
        data.put("edges", graphResult.get("edges") == null ? new ArrayList<>() : graphResult.get("edges"));
        return data;
    }

    @Override
    public KbChatResponse chat(Integer userId, Long kbId, KbChatRequest request) {
        requireOwnedKb(userId, kbId);
        if (request == null || request.getQuestion() == null || request.getQuestion().trim().isEmpty()) {
            throw new BusinessException(400, "问题不能为空");
        }
        String question = request.getQuestion().trim();
        if (question.length() > MAX_QUESTION_LENGTH) {
            throw new BusinessException(400, "问题长度不能超过 " + MAX_QUESTION_LENGTH + " 个字符");
        }
        String mode = request.getMode() != null && "graph".equalsIgnoreCase(request.getMode().trim()) ? "graph" : "rag";
        String sessionId = request.getSessionId() == null || request.getSessionId().trim().isEmpty()
                ? UUID.randomUUID().toString().replace("-", "")
                : request.getSessionId().trim();

        Map<String, Object> graphResult = null;
        String graphContext = null;
        if ("graph".equals(mode)) {
            graphResult = graphClient.retrieve(question, kbId, userId, 10);
            Object context = graphResult.get("context");
            graphContext = context == null ? "" : String.valueOf(context);
        }

        List<Map<String, Object>> history = request.getHistory() == null
                ? new ArrayList<>()
                : request.getHistory();
        Map<String, Object> ragResult = ragClient.chat(question, kbId, userId, mode, graphContext, history);

        Object answerObject = ragResult.get("answer");
        String answer = answerObject == null ? "知识库中未找到相关内容。" : String.valueOf(answerObject);
        Object providerObject = ragResult.get("provider");
        String provider = providerObject == null ? "unknown" : String.valueOf(providerObject);
        Object citations = ragResult.get("citations");

        saveChatMessage(userId, kbId, sessionId, "user", question, mode, null);
        saveChatMessage(userId, kbId, sessionId, "assistant", answer, mode, citations);

        KbChatResponse response = new KbChatResponse();
        response.setAnswer(answer);
        response.setProvider(provider);
        response.setCitations(citations);
        response.setGraph(graphResult);
        response.setMode(mode);
        response.setSessionId(sessionId);
        log.info("知识库问答 kb={} user={} mode={} provider={} session={}",
                kbId, userId, mode, provider, sessionId);
        return response;
    }

    // ==================== 入库流水线 ====================

    /**
     * 同步入库：RAG 解析/向量化成功后回写块数/字数，再构图。
     * RAG 失败：doc.status=2 + error_msg 并抛出；图谱失败：只把 graph_status 置 2，不影响文档可用。
     */
    private void ingestDocument(KbDocument doc, MultipartFile file) {
        Map<String, Object> ragResult;
        try {
            ragResult = ragClient.ingest(file, doc.getKbId(), doc.getDocId(), doc.getUserId(), doc.getFilename());
        } catch (BusinessException e) {
            doc.setStatus(2);
            doc.setGraphStatus(2);
            doc.setErrorMsg(truncate(e.getMessage(), 500));
            docMapper.updateAfterIngest(doc);
            kbMapper.refreshDocCount(doc.getKbId());
            log.warn("文档 {} RAG 入库失败：{}", doc.getDocId(), e.getMessage());
            throw e;
        }

        doc.setStatus(1);
        doc.setChunkCount(toInt(ragResult.get("chunks"), 0));
        doc.setCharCount(toInt(ragResult.get("chars"), 0));
        doc.setErrorMsg(null);

        List<Map<String, Object>> chunks = toChunkList(ragResult.get("chunks_data"));
        try {
            Map<String, Object> graphResult = graphClient.ingest(
                    doc.getKbId(), doc.getDocId(), doc.getUserId(), doc.getFilename(), chunks);
            doc.setGraphStatus(1);
            log.info("文档 {} 图谱入库完成 nodes={} edges={}",
                    doc.getDocId(), graphResult.get("nodes"), graphResult.get("edges"));
        } catch (Exception e) {
            doc.setGraphStatus(2);
            log.warn("文档 {} 图谱入库失败（不影响文档可用）：{}", doc.getDocId(), e.getMessage());
        }
        docMapper.updateAfterIngest(doc);
        kbMapper.refreshDocCount(doc.getKbId());
    }

    // ==================== 文件存储 ====================

    private StoredFile storeFile(Integer userId, MultipartFile file) {
        if (file == null || file.isEmpty()) {
            throw new BusinessException(1208, "上传文件为空");
        }
        if (file.getSize() > MAX_FILE_SIZE) {
            throw new BusinessException(1207, "文件过大，单个文件不能超过 20MB");
        }
        String filename = sanitizeFilename(file.getOriginalFilename());
        String fileType = extOf(filename);
        if (fileType.isEmpty() || !ALLOWED_TYPES.contains(fileType)) {
            throw new BusinessException(1203, "不支持的文件类型，仅支持 txt/md/pdf/docx/xlsx/csv");
        }
        try {
            byte[] bytes = file.getBytes();
            Path dir = kbRoot().resolve(String.valueOf(userId));
            Files.createDirectories(dir);
            String storedName = UUID.randomUUID().toString().replace("-", "") + "." + fileType;
            Path target = dir.resolve(storedName);
            Files.write(target, bytes, StandardOpenOption.CREATE, StandardOpenOption.TRUNCATE_EXISTING);
            String relativePath = userId + "/" + storedName;
            return new StoredFile(filename, fileType, bytes.length, relativePath, sha256Hex(bytes));
        } catch (IOException e) {
            throw new BusinessException(1208, "保存上传文件失败：" + e.getMessage());
        }
    }

    private boolean deleteStoredFile(String storagePath) {
        try {
            return Files.deleteIfExists(resolveStored(storagePath));
        } catch (Exception e) {
            log.warn("删除文件失败 {}：{}", storagePath, e.getMessage());
            return false;
        }
    }

    private Path kbRoot() {
        String configured = rootPath == null || rootPath.trim().isEmpty()
                ? "./project/upload/kb/"
                : rootPath;
        return Paths.get(configured).toAbsolutePath().normalize();
    }

    /** 只允许访问 kb 根目录下的相对路径，防目录穿越 */
    private Path resolveStored(String storagePath) {
        if (storagePath == null || storagePath.trim().isEmpty()) {
            throw new BusinessException(1202, "文档存储路径缺失");
        }
        Path root = kbRoot();
        Path path = root.resolve(storagePath).normalize();
        if (!path.startsWith(root)) {
            throw new BusinessException(1202, "文档存储路径非法");
        }
        return path;
    }

    private String sanitizeFilename(String originalFilename) {
        String name = originalFilename == null ? "" : originalFilename.replace('\\', '/');
        int slash = name.lastIndexOf('/');
        if (slash >= 0) {
            name = name.substring(slash + 1);
        }
        name = name.trim();
        if (name.isEmpty()) {
            name = "unnamed.txt";
        }
        if (name.length() > 200) {
            String extension = extOf(name);
            int keep = extension.isEmpty() ? 200 : 200 - extension.length() - 1;
            name = name.substring(0, Math.max(keep, 1)) + (extension.isEmpty() ? "" : "." + extension);
        }
        return name;
    }

    private String extOf(String filename) {
        int dot = filename.lastIndexOf('.');
        if (dot < 0 || dot == filename.length() - 1) {
            return "";
        }
        return filename.substring(dot + 1).toLowerCase(Locale.ROOT);
    }

    private String sha256Hex(byte[] bytes) {
        try {
            MessageDigest digest = MessageDigest.getInstance("SHA-256");
            byte[] hash = digest.digest(bytes);
            StringBuilder builder = new StringBuilder(hash.length * 2);
            for (byte value : hash) {
                builder.append(String.format("%02x", value));
            }
            return builder.toString();
        } catch (Exception e) {
            log.warn("计算文件 sha256 失败：{}", e.getMessage());
            return null;
        }
    }

    private String contentTypeOf(KbDocument doc) {
        String fileType = doc.getFileType() == null ? "" : doc.getFileType().toLowerCase(Locale.ROOT);
        switch (fileType) {
            case "pdf":
                return "application/pdf";
            case "txt":
            case "md":
                return "text/plain; charset=utf-8";
            case "csv":
                return "text/csv; charset=utf-8";
            case "docx":
                return "application/vnd.openxmlformats-officedocument.wordprocessingml.document";
            case "xlsx":
                return "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";
            default:
                return "application/octet-stream";
        }
    }

    // ==================== 高级契约 v2：统计 / 检索 / 历史 / SSE 流式 ====================

    private static final long SSE_TIMEOUT_MS = 180_000L;
    private static final int RETRIEVAL_TOP_K = 5;
    private static final int GRAPH_TOP_K = 10;
    private static final int GRAPH_HOPS = 2;
    private static final int MAX_OVERVIEW_KBS = 20;
    private static final int[] TOKEN_CHUNK_SIZES = {3, 4, 5, 2, 6};

    @Override
    public KbStatsVO getStats(Integer userId, Long kbId) {
        requireOwnedKb(userId, kbId);

        // 1) MySQL 统计（source of truth 兜底）
        Map<String, Object> sums = docMapper.sumByKb(kbId);
        long docCount = longOf(sums, "docCount", 0L);
        long chunkCount = longOf(sums, "chunkCount", 0L);
        long charCount = longOf(sums, "charCount", 0L);
        List<Map<String, Object>> docTypes = docMapper.countByType(kbId);
        int queryCount = msgMapper.countByKbRole(kbId, userId, "user");

        // 2) rag /v1/stats（未实现或不可用时降级为 MySQL 数字）
        Map<String, Object> ragStats = ragClient.tryStats(kbId, userId);
        Map<String, Object> ragHealth = healthProbe.probe(trimSlash(ragServiceBaseUrl) + "/health");
        String embedding = ragStats == null ? null : strOf(ragStats.get("embedding"));
        if (ragStats != null) {
            docCount = longOf(ragStats, "documents", docCount);
            chunkCount = longOf(ragStats, "chunks", chunkCount);
            charCount = longOf(ragStats, "chars", charCount);
        }
        if (embedding == null && ragHealth != null) {
            embedding = strOf(ragHealth.get("embedding"));
        }
        String llm = ragHealth == null ? null : strOf(ragHealth.get("llm"));

        // 3) graph /v1/stats；404/不可用时用 /v1/graph 视图计数兜底
        Map<String, Object> graphStats = graphClient.tryStats(kbId, userId);
        int entityCount = 0;
        int relationCount = 0;
        if (graphStats != null) {
            entityCount = toInt(graphStats.get("entities"), 0);
            relationCount = toInt(graphStats.get("relations"), 0);
        } else {
            Map<String, Object> graphView = graphClient.tryGraph(kbId, userId, 1000);
            if (graphView != null) {
                entityCount = sizeOf(graphView.get("nodes"));
                relationCount = sizeOf(graphView.get("edges"));
            }
        }
        Map<String, Object> graphHealth = healthProbe.probe(trimSlash(graphServiceBaseUrl) + "/health");
        String graphBackend = graphHealth == null ? null : strOf(graphHealth.get("backend"));

        KbStatsVO vo = new KbStatsVO();
        vo.setKbId(kbId);
        vo.setDocCount(docCount);
        vo.setChunkCount(chunkCount);
        vo.setCharCount(charCount);
        vo.setEntityCount(entityCount);
        vo.setRelationCount(relationCount);
        vo.setQueryCount(queryCount);
        vo.setDocTypes(docTypes == null ? new ArrayList<>() : docTypes);
        vo.setEmbedding(embedding);
        vo.setLlm(llm);
        vo.setGraph(graphBackend);
        return vo;
    }

    @Override
    public KbOverviewVO getOverview(Integer userId) {
        KbOverviewVO vo = new KbOverviewVO();
        vo.setKbCount(kbMapper.countByUser(userId));

        Map<String, Object> sums = docMapper.sumByUser(userId);
        vo.setDocCount(longOf(sums, "docCount", 0L));
        vo.setChunkCount(longOf(sums, "chunkCount", 0L));
        vo.setCharCount(longOf(sums, "charCount", 0L));
        vo.setQueryCount(msgMapper.countByUserRole(userId, "user"));

        int entityCount = 0;
        int relationCount = 0;
        ArrayList<KbKnowledgeBase> kbs = kbMapper.listByUser(userId);
        int limit = Math.min(kbs.size(), MAX_OVERVIEW_KBS);
        for (int i = 0; i < limit; i++) {
            Long kbId = kbs.get(i).getKbId();
            Map<String, Object> graphStats = graphClient.tryStats(kbId, userId);
            if (graphStats != null) {
                entityCount += toInt(graphStats.get("entities"), 0);
                relationCount += toInt(graphStats.get("relations"), 0);
            } else {
                Map<String, Object> graphView = graphClient.tryGraph(kbId, userId, 1000);
                if (graphView != null) {
                    entityCount += sizeOf(graphView.get("nodes"));
                    relationCount += sizeOf(graphView.get("edges"));
                }
            }
        }
        vo.setEntityCount(entityCount);
        vo.setRelationCount(relationCount);
        return vo;
    }

    @Override
    public KbSearchVO search(Integer userId, Long kbId, String query, Integer topK) {
        requireOwnedKb(userId, kbId);
        if (query == null || query.trim().isEmpty()) {
            throw new BusinessException(400, "检索关键词不能为空");
        }
        String keyword = query.trim();
        if (keyword.length() > MAX_QUESTION_LENGTH) {
            throw new BusinessException(400, "检索关键词不能超过 " + MAX_QUESTION_LENGTH + " 个字符");
        }
        int safeTopK = topK == null ? 5 : Math.max(1, Math.min(topK, 20));
        Map<String, Object> ragResult = ragClient.retrieve(keyword, kbId, userId, safeTopK);
        KbSearchVO vo = new KbSearchVO();
        vo.setQuery(keyword);
        vo.setTopK(safeTopK);
        vo.setResults(toSearchResults(ragResult.get("results")));
        return vo;
    }

    @Override
    public List<KbChatMessageVO> listMessages(Integer userId, Long kbId, Integer limit) {
        requireOwnedKb(userId, kbId);
        int safeLimit = limit == null ? 20 : Math.max(1, Math.min(limit, 100));
        ArrayList<KbChatMessage> recent = msgMapper.listRecent(kbId, userId, safeLimit);
        List<KbChatMessageVO> result = new ArrayList<>(recent.size());
        // listRecent 是倒序，这里转成时间正序，方便前端按对话顺序渲染
        for (int i = recent.size() - 1; i >= 0; i--) {
            KbChatMessage message = recent.get(i);
            KbChatMessageVO vo = new KbChatMessageVO();
            vo.setMsgId(message.getMsgId());
            vo.setKbId(message.getKbId());
            vo.setSessionId(message.getSessionId());
            vo.setRole(message.getRole());
            vo.setContent(message.getContent());
            vo.setCitations(parseCitations(message.getCitations()));
            vo.setMode(message.getMode());
            vo.setCreatedAt(message.getCreatedAt());
            result.add(vo);
        }
        return result;
    }

    @Override
    public SseEmitter chatStream(Integer userId, Long kbId, String question, String mode, String sessionId) {
        requireOwnedKb(userId, kbId);
        if (question == null || question.trim().isEmpty()) {
            throw new BusinessException(400, "问题不能为空");
        }
        final String finalQuestion = question.trim();
        if (finalQuestion.length() > MAX_QUESTION_LENGTH) {
            throw new BusinessException(400, "问题长度不能超过 " + MAX_QUESTION_LENGTH + " 个字符");
        }
        final String finalMode = mode != null && "graph".equalsIgnoreCase(mode.trim()) ? "graph" : "rag";
        final String finalSessionId = sessionId == null || sessionId.trim().isEmpty()
                ? UUID.randomUUID().toString().replace("-", "")
                : sessionId.trim();

        SseEmitter emitter = new SseEmitter(SSE_TIMEOUT_MS);
        emitter.onTimeout(emitter::complete);
        emitter.onError(e -> log.debug("SSE 客户端断开 kb={} user={}: {}", kbId, userId, e.getMessage()));
        sseExecutor.execute(() -> runChatStream(emitter, userId, kbId, finalQuestion, finalMode, finalSessionId));
        return emitter;
    }

    /** SSE 主体：stage/retrieval/(graph)/token/done/error */
    private void runChatStream(SseEmitter emitter, Integer userId, Long kbId,
                               String question, String mode, String sessionId) {
        try {
            // 1) 检索知识库
            sendEvent(emitter, "stage", stagePayload("retrieval", "检索知识库", "running"));
            Map<String, Object> retrieval = ragClient.retrieve(question, kbId, userId, RETRIEVAL_TOP_K);
            List<Map<String, Object>> results = toSearchResults(retrieval.get("results"));
            sendEvent(emitter, "retrieval", payload("results", results));
            sendEvent(emitter, "stage", stagePayload("retrieval", "检索知识库", "done"));

            // 2) GraphRAG 图谱扩展（仅 graph 模式）
            Map<String, Object> graphResult = null;
            String graphContext = "";
            if ("graph".equals(mode)) {
                sendEvent(emitter, "stage", stagePayload("graph", "图谱扩展", "running"));
                graphResult = graphClient.retrieve(question, kbId, userId, GRAPH_TOP_K, GRAPH_HOPS);
                sendEvent(emitter, "graph", graphPayload(graphResult));
                sendEvent(emitter, "stage", stagePayload("graph", "图谱扩展", "done"));
                Object context = graphResult.get("context");
                graphContext = context == null ? "" : String.valueOf(context);
            }

            // 3) 生成回答
            sendEvent(emitter, "stage", stagePayload("generate", "生成回答", "running"));
            Map<String, Object> ragResult = ragClient.chat(question, kbId, userId, mode, graphContext, new ArrayList<>());
            Object answerObject = ragResult.get("answer");
            String answer = answerObject == null ? "知识库中未找到相关内容。" : String.valueOf(answerObject);
            Object provider = ragResult.get("provider") == null ? "unknown" : ragResult.get("provider");
            Object citations = ragResult.get("citations");

            // 4) 按 2~6 字符切片模拟打字机
            emitTokenChunks(emitter, answer);
            sendEvent(emitter, "stage", stagePayload("generate", "生成回答", "done"));

            // 5) done 事件
            Map<String, Object> done = new LinkedHashMap<>();
            done.put("answer", answer);
            done.put("provider", provider);
            done.put("citations", citations == null ? new ArrayList<>() : citations);
            done.put("mode", mode);
            done.put("sessionId", sessionId);
            sendEvent(emitter, "done", done);
            emitter.complete();

            // 6) 落库（与非流式问答复用同一套记录）
            saveChatMessage(userId, kbId, sessionId, "user", question, mode, null);
            saveChatMessage(userId, kbId, sessionId, "assistant", answer, mode, citations);
            log.info("SSE 问答完成 kb={} user={} mode={} provider={} session={}",
                    kbId, userId, mode, provider, sessionId);
        } catch (BusinessException e) {
            sendErrorQuietly(emitter, e.getCode(), e.getMessage());
            log.warn("SSE 问答业务失败 kb={} user={}：{}", kbId, userId, e.getMessage());
        } catch (Exception e) {
            sendErrorQuietly(emitter, 1205, "流式问答失败：" + e.getMessage());
            log.error("SSE 问答异常 kb={} user={}", kbId, userId, e);
        }
    }

    private void sendEvent(SseEmitter emitter, String name, Object data) throws IOException {
        String json = objectMapper.writeValueAsString(data);
        emitter.send(SseEmitter.event().name(name).data(json));
    }

    private void emitTokenChunks(SseEmitter emitter, String answer) throws IOException, InterruptedException {
        if (answer == null || answer.isEmpty()) {
            return;
        }
        int cursor = 0;
        int index = 0;
        while (cursor < answer.length()) {
            int step = TOKEN_CHUNK_SIZES[index++ % TOKEN_CHUNK_SIZES.length];
            int end = Math.min(cursor + step, answer.length());
            // 不把代理对（emoji 等）从中间切开
            if (end < answer.length() && Character.isLowSurrogate(answer.charAt(end))) {
                end = Math.min(answer.length(), end + 1);
            }
            String chunk = answer.substring(cursor, end);
            sendEvent(emitter, "token", payload("text", chunk));
            cursor = end;
            Thread.sleep(12L);
        }
    }

    private void sendErrorQuietly(SseEmitter emitter, int code, String message) {
        try {
            Map<String, Object> data = new LinkedHashMap<>();
            data.put("code", code);
            data.put("msg", message);
            sendEvent(emitter, "error", data);
        } catch (Exception ignored) {
            // 客户端已断开
        }
        try {
            emitter.complete();
        } catch (Exception ignored) {
            // ignore
        }
    }

    private Map<String, Object> stagePayload(String stage, String label, String status) {
        Map<String, Object> data = new LinkedHashMap<>();
        data.put("stage", stage);
        data.put("label", label);
        data.put("status", status);
        return data;
    }

    private Map<String, Object> graphPayload(Map<String, Object> graphResult) {
        Map<String, Object> data = new LinkedHashMap<>();
        data.put("nodes", graphResult.get("nodes") == null ? new ArrayList<>() : graphResult.get("nodes"));
        data.put("edges", graphResult.get("edges") == null ? new ArrayList<>() : graphResult.get("edges"));
        data.put("matched", graphResult.get("matched") == null ? new ArrayList<>() : graphResult.get("matched"));
        data.put("context", graphResult.get("context") == null ? "" : graphResult.get("context"));
        data.put("paths", graphResult.get("paths") == null ? new ArrayList<>() : graphResult.get("paths"));
        return data;
    }

    private Map<String, Object> payload(String key, Object value) {
        Map<String, Object> data = new LinkedHashMap<>();
        data.put(key, value);
        return data;
    }

    private List<Map<String, Object>> toSearchResults(Object raw) {
        List<Map<String, Object>> results = new ArrayList<>();
        if (!(raw instanceof List)) {
            return results;
        }
        for (Object item : (List<?>) raw) {
            if (!(item instanceof Map)) {
                continue;
            }
            Map<?, ?> source = (Map<?, ?>) item;
            Map<String, Object> result = new LinkedHashMap<>();
            result.put("docId", source.get("doc_id"));
            result.put("chunkId", source.get("chunk_id"));
            result.put("filename", source.get("filename"));
            result.put("index", source.get("index"));
            result.put("text", source.get("text"));
            result.put("score", source.get("score"));
            results.add(result);
        }
        return results;
    }

    private Object parseCitations(String citations) {
        if (citations == null || citations.trim().isEmpty()) {
            return new ArrayList<>();
        }
        try {
            return objectMapper.readValue(citations, new TypeReference<List<Map<String, Object>>>() { });
        } catch (Exception e) {
            return citations;
        }
    }

    private long longOf(Map<String, Object> map, String key, long defaultValue) {
        if (map == null) {
            return defaultValue;
        }
        Object value = map.get(key);
        if (value instanceof Number) {
            return ((Number) value).longValue();
        }
        if (value == null) {
            return defaultValue;
        }
        try {
            return Long.parseLong(String.valueOf(value));
        } catch (NumberFormatException e) {
            return defaultValue;
        }
    }

    private String strOf(Object value) {
        return value == null ? null : String.valueOf(value);
    }

    private int sizeOf(Object value) {
        return value instanceof List ? ((List<?>) value).size() : 0;
    }

    private String trimSlash(String url) {
        if (url == null) {
            return "";
        }
        return url.endsWith("/") ? url.substring(0, url.length() - 1) : url;
    }

    // ==================== 查询与转换 ====================

    private KbKnowledgeBase requireOwnedKb(Integer userId, Long kbId) {
        if (kbId == null) {
            throw new BusinessException(1201, "知识库不存在或无权访问");
        }
        KbKnowledgeBase kb = kbMapper.findById(kbId);
        if (kb == null || !Objects.equals(kb.getUserId(), userId)) {
            throw new BusinessException(1201, "知识库不存在或无权访问");
        }
        return kb;
    }

    private KbDocument requireOwnedDocument(Integer userId, Long docId) {
        if (docId == null) {
            throw new BusinessException(1202, "文档不存在或无权访问");
        }
        KbDocument doc = docMapper.findById(docId);
        if (doc == null || !Objects.equals(doc.getUserId(), userId)) {
            throw new BusinessException(1202, "文档不存在或无权访问");
        }
        return doc;
    }

    private void saveChatMessage(Integer userId, Long kbId, String sessionId, String role,
                                 String content, String mode, Object citations) {
        try {
            KbChatMessage message = new KbChatMessage();
            message.setUserId(userId);
            message.setKbId(kbId);
            message.setSessionId(sessionId);
            message.setRole(role);
            message.setContent(content);
            message.setMode(mode);
            if (citations != null) {
                message.setCitations(objectMapper.writeValueAsString(citations));
            }
            msgMapper.save(message);
        } catch (Exception e) {
            log.warn("保存问答记录失败（不影响回答）：{}", e.getMessage());
        }
    }

    private KbVO toKbVO(KbKnowledgeBase kb) {
        KbVO vo = new KbVO();
        vo.setKbId(kb.getKbId());
        vo.setUserId(kb.getUserId());
        vo.setName(kb.getName());
        vo.setDescription(kb.getDescription());
        vo.setIsSystem(kb.getIsSystem());
        vo.setDocCount(kb.getDocCount());
        vo.setCreatedAt(kb.getCreatedAt());
        vo.setUpdatedAt(kb.getUpdatedAt());
        return vo;
    }

    private KbDocumentVO toDocumentVO(KbDocument doc) {
        KbDocumentVO vo = new KbDocumentVO();
        vo.setDocId(doc.getDocId());
        vo.setKbId(doc.getKbId());
        vo.setUserId(doc.getUserId());
        vo.setFilename(doc.getFilename());
        vo.setFileType(doc.getFileType());
        vo.setFileSize(doc.getFileSize());
        vo.setStatus(doc.getStatus());
        vo.setChunkCount(doc.getChunkCount());
        vo.setCharCount(doc.getCharCount());
        vo.setGraphStatus(doc.getGraphStatus());
        vo.setErrorMsg(doc.getErrorMsg());
        vo.setCreatedAt(doc.getCreatedAt());
        vo.setUpdatedAt(doc.getUpdatedAt());
        vo.setDownloadUrl("/kb/documents/" + doc.getDocId() + "/download");
        return vo;
    }

    private String normalizeDescription(String description) {
        if (description == null) {
            return null;
        }
        String normalized = description.trim();
        if (normalized.length() > MAX_DESCRIPTION_LENGTH) {
            throw new BusinessException(400, "知识库描述不能超过 " + MAX_DESCRIPTION_LENGTH + " 个字符");
        }
        return normalized;
    }

    private int toInt(Object value, int defaultValue) {
        if (value instanceof Number) {
            return ((Number) value).intValue();
        }
        if (value == null) {
            return defaultValue;
        }
        try {
            return Integer.parseInt(String.valueOf(value));
        } catch (NumberFormatException e) {
            return defaultValue;
        }
    }

    private List<Map<String, Object>> toChunkList(Object value) {
        List<Map<String, Object>> result = new ArrayList<>();
        if (!(value instanceof List)) {
            return result;
        }
        for (Object item : (List<?>) value) {
            if (!(item instanceof Map)) {
                continue;
            }
            Map<String, Object> chunk = new LinkedHashMap<>();
            for (Map.Entry<?, ?> entry : ((Map<?, ?>) item).entrySet()) {
                chunk.put(String.valueOf(entry.getKey()), entry.getValue());
            }
            result.add(chunk);
        }
        return result;
    }

    private String truncate(String text, int maxLength) {
        if (text == null) {
            return null;
        }
        return text.length() <= maxLength ? text : text.substring(0, maxLength);
    }

    /** 落盘结果 */
    private record StoredFile(String filename, String fileType, long size,
                              String storagePath, String sha256) {
    }
}