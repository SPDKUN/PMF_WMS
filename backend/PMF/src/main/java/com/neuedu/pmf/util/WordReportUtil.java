package com.neuedu.pmf.util;

import com.neuedu.pmf.entity.Batch;
import com.neuedu.pmf.entity.Goods;
import com.neuedu.pmf.entity.QualityCheckDetail;
import com.neuedu.pmf.entity.QualityCheckHead;
import com.neuedu.pmf.entity.User;
import jakarta.servlet.ServletOutputStream;
import jakarta.servlet.http.HttpServletResponse;
import org.apache.poi.xwpf.usermodel.ParagraphAlignment;
import org.apache.poi.xwpf.usermodel.TableRowAlign;
import org.apache.poi.xwpf.usermodel.XWPFDocument;
import org.apache.poi.xwpf.usermodel.XWPFParagraph;
import org.apache.poi.xwpf.usermodel.XWPFRun;
import org.apache.poi.xwpf.usermodel.XWPFTable;
import org.apache.poi.xwpf.usermodel.XWPFTableCell;
import org.apache.poi.xwpf.usermodel.XWPFTableRow;
import org.openxmlformats.schemas.wordprocessingml.x2006.main.CTTbl;
import org.openxmlformats.schemas.wordprocessingml.x2006.main.CTTblGrid;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Component;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.math.BigInteger;
import java.net.URLEncoder;
import java.nio.charset.StandardCharsets;
import java.time.LocalDateTime;
import java.time.format.DateTimeFormatter;

/**
 * POI Word 质检报告生成工具（实训 4-3 第 4 周：课程 4.16 常用组件复用——原生 POI）。
 *
 * <p>与项目里 EasyExcel 导出的关系：EasyExcel 底层同样基于 Apache POI，但只封装了 Excel 列表导出；
 * 本工具直接使用 POI 4.1.2 的 OOXML 高级 API（{@link XWPFDocument} / {@link XWPFParagraph} /
 * {@link XWPFRun} / {@link XWPFTable}）生成 Word 质检报告，补齐"原生 POI 的 Word 能力"，
 * 展示标题、字体（黑体/宋体）、表格边框与底纹、段落缩进与行距等排版控制。</p>
 *
 * <p>报告结构（与课程要求一致）：</p>
 * <ol>
 *   <li>标题：预制菜WMS 质检报告（黑体、22pt、居中、加粗）；</li>
 *   <li>一、基本信息表：质检单号、批次号、货物名称、质检类型、质检员、状态、质检时间、备注；</li>
 *   <li>二、质检明细表：检验结果、缺陷原因、处理建议（来自 quality_check_detail）；</li>
 *   <li>三、质检结论段落：按检验结果生成"合格 / 不合格 / 未检"结论，并补充缺陷原因与处理建议；</li>
 *   <li>生成时间（yyyy-MM-dd HH:mm:ss）与报告说明。</li>
 * </ol>
 *
 * <p>为什么生成 byte[] 再写响应：先把文档在内存中完整生成，成功后再设置响应头并写出；
 * 这样生成阶段若出错，Controller 仍可返回 JSON 错误（响应尚未提交），不会出现"下载到半个损坏的 docx"。</p>
 */
@Component
public class WordReportUtil {

    private static final Logger log = LoggerFactory.getLogger(WordReportUtil.class);

    /** 正文字体：宋体 */
    private static final String FONT_SONG = "宋体";

    /** 标题/小标题/表头字体：黑体 */
    private static final String FONT_HEI = "黑体";

    /** 标题与表头文字颜色（深蓝） */
    private static final String COLOR_TITLE = "1F3864";

    /** 正文文字颜色（深灰，避免纯黑刺眼） */
    private static final String COLOR_TEXT = "262626";

    /** 辅助信息文字颜色（灰色） */
    private static final String COLOR_MUTED = "7F7F7F";

    /** 表格标签列底纹（浅蓝） */
    private static final String COLOR_LABEL_BG = "EAF1FB";

    /** 表格外边框颜色 */
    private static final String COLOR_BORDER = "B4C6E7";

    /** 表格内边框颜色 */
    private static final String COLOR_INNER_BORDER = "D9E2F3";

    /** Word 2007+ 文档标准 MIME 类型 */
    private static final String DOCX_CONTENT_TYPE =
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document";

    /** 时间格式：报告内所有时间统一为 yyyy-MM-dd HH:mm:ss */
    private static final DateTimeFormatter DATE_TIME_FORMATTER = DateTimeFormatter.ofPattern("yyyy-MM-dd HH:mm:ss");

    /** 空值占位符：避免表格出现空白单元格 */
    private static final String EMPTY_VALUE = "—";

    /**
     * 生成质检报告 docx 字节内容（纯内存生成，不写磁盘、不依赖运行目录）。
     *
     * @param head      质检单头（必填，提供单号/类型/状态/质检员/质检时间/备注）
     * @param detail    质检明细（可为 null：明细缺失时报告中对应字段显示占位符）
     * @param batch     批次信息（可为 null：明细缺少批次号时用批次表的 batch_id 兜底展示）
     * @param goods     货物信息（可为 null：货物名称显示占位符）
     * @param inspector 质检员用户（可为 null：质检员显示用户 id 或占位符）
     * @return 生成好的 .docx 文件字节数组
     * @throws IOException 写 OOXML 包失败时抛出
     */
    public byte[] buildQualityCheckReport(QualityCheckHead head, QualityCheckDetail detail, Batch batch,
                                          Goods goods, User inspector) throws IOException {
        if (head == null) {
            throw new IllegalArgumentException("质检单信息不能为空，无法生成质检报告");
        }

        try (XWPFDocument document = new XWPFDocument();
             ByteArrayOutputStream output = new ByteArrayOutputStream()) {
            // 文档属性：在 Word 的"文件-属性"里可看到标题/作者/说明（POI 核心属性 API）
            document.getProperties().getCoreProperties().setTitle("预制菜WMS 质检报告");
            document.getProperties().getCoreProperties().setCreator("预制菜WMS");
            document.getProperties().getCoreProperties().setSubjectProperty("质检报告");
            document.getProperties().getCoreProperties().setDescription("由预制菜WMS系统自动生成");

            // 标题
            addTitle(document, "预制菜WMS 质检报告");

            // 一、基本信息（8 项，顺序与前端/接口文档约定一致）
            addSectionHeading(document, "一、基本信息");
            String checkNo = display(head.getQuality_check_no());
            // 批次号优先取质检明细里的 batch_id；明细缺失或为空时用批次表的 batch_id 兜底
            String detailBatchId = detail == null ? null : detail.getBatch_id();
            String batchId = display(detailBatchId != null && !detailBatchId.trim().isEmpty()
                    ? detailBatchId : (batch == null ? null : batch.getBatch_id()));
            String goodsName = display(goods == null ? null : goods.getGoods_name());
            String inspectorName = resolveInspectorName(inspector, head.getInspector_id());
            String inspectionTime = head.getInspection_time() == null
                    ? EMPTY_VALUE : head.getInspection_time().format(DATE_TIME_FORMATTER);
            String[][] basicRows = {
                    {"质检单号", checkNo},
                    {"批次号", batchId},
                    {"货物名称", goodsName},
                    {"质检类型", display(head.getCheck_type())},
                    {"质检员", inspectorName},
                    {"状态", display(head.getOrder_status())},
                    {"质检时间", inspectionTime},
                    {"备注", display(head.getRemark())}
            };
            createKeyValueTable(document, basicRows);

            // 二、质检明细（检验结果 / 缺陷原因 / 处理建议）
            addSectionHeading(document, "二、质检明细");
            String inspectionResult = display(detail == null ? null : detail.getInspection_result());
            String[][] detailRows = {
                    {"检验结果", inspectionResult},
                    {"缺陷原因", display(detail == null ? null : detail.getDefect_reason())},
                    {"处理建议", display(detail == null ? null : detail.getHandling_suggestion())}
            };
            createKeyValueTable(document, detailRows);

            // 三、质检结论（根据检验结果自动组织结论段落）
            addSectionHeading(document, "三、质检结论");
            addConclusionParagraph(document, buildConclusion(detail, head));

            // 生成时间 + 报告说明
            addGenerationInfo(document);

            document.write(output);
            byte[] content = output.toByteArray();
            log.info("质检报告生成成功：qualityCheckNo={}，文件大小={} 字节", head.getQuality_check_no(), content.length);
            return content;
        }
    }

    /**
     * 把生成的 docx 字节写入 HTTP 响应，供浏览器下载。
     *
     * <p>响应头说明：</p>
     * <ul>
     *   <li>{@code Content-Type}：Word 2007+ 标准 MIME，浏览器识别为 .docx 文档；</li>
     *   <li>{@code Content-Disposition}：{@code attachment; filename*=UTF-8''<URLEncoder 编码后的文件名>}，
     *       按 RFC 5987 用 UTF-8 百分号编码中文文件名，避免中文变乱码；空格编码成 %20（而非 +）。</li>
     * </ul>
     *
     * @param response  HTTP 响应
     * @param content   docx 文件字节内容
     * @param fileName  下载文件名（含 .docx 后缀，可为中文）
     * @throws IOException 写响应流失败时抛出
     */
    public void writeDocx(HttpServletResponse response, byte[] content, String fileName) throws IOException {
        if (content == null) {
            throw new IllegalArgumentException("质检报告内容不能为空");
        }
        // 中文文件名 URL 编码：URLEncoder 会把空格编码为 "+"，浏览器按 RFC 5987 解析 filename* 时应为 %20
        String encodedFileName = URLEncoder.encode(fileName, StandardCharsets.UTF_8).replace("+", "%20");

        // 响应体是二进制 OOXML，Content-Type 保持 docx 标准 MIME 即可；文件名编码已在 Content-Disposition 中声明 UTF-8
        response.setContentType(DOCX_CONTENT_TYPE);
        response.setHeader("Content-Disposition", "attachment; filename*=UTF-8''" + encodedFileName);
        // 报告按请求实时生成，禁止浏览器/代理缓存，避免不同质检单拿到旧报告
        response.setHeader("Cache-Control", "no-store");
        response.setContentLength(content.length);

        ServletOutputStream outputStream = response.getOutputStream();
        outputStream.write(content);
        outputStream.flush();
    }

    /**
     * 标题：黑体 22pt 加粗居中，与正文拉开段距。
     */
    private void addTitle(XWPFDocument document, String title) {
        XWPFParagraph paragraph = document.createParagraph();
        paragraph.setAlignment(ParagraphAlignment.CENTER);
        paragraph.setSpacingBefore(120);
        paragraph.setSpacingAfter(160);
        XWPFRun run = paragraph.createRun();
        run.setText(title);
        run.setBold(true);
        run.setFontSize(22);
        run.setColor(COLOR_TITLE);
        applyFont(run, FONT_HEI);
    }

    /**
     * 小节标题：黑体 14pt 加粗，左对齐。
     */
    private void addSectionHeading(XWPFDocument document, String heading) {
        XWPFParagraph paragraph = document.createParagraph();
        paragraph.setAlignment(ParagraphAlignment.LEFT);
        paragraph.setSpacingBefore(220);
        paragraph.setSpacingAfter(100);
        XWPFRun run = paragraph.createRun();
        run.setText(heading);
        run.setBold(true);
        run.setFontSize(14);
        run.setColor(COLOR_TITLE);
        applyFont(run, FONT_HEI);
    }

    /**
     * 结论段落：宋体 12pt、两端对齐、首行缩进 2 字符、1.5 倍行距。
     */
    private void addConclusionParagraph(XWPFDocument document, String text) {
        XWPFParagraph paragraph = document.createParagraph();
        paragraph.setAlignment(ParagraphAlignment.BOTH);
        paragraph.setSpacingBefore(60);
        paragraph.setSpacingAfter(120);
        paragraph.setSpacingBetween(1.5);
        // 首行缩进约 2 个汉字：12pt 字号下 2 字约 24pt = 480 twips（1pt = 20 twips）
        paragraph.setIndentationFirstLine(480);
        XWPFRun run = paragraph.createRun();
        run.setText(text);
        run.setFontSize(12);
        run.setColor(COLOR_TEXT);
        applyFont(run, FONT_SONG);
    }

    /**
     * 创建"标签-值"两列表格：标签列浅蓝底纹 + 黑体加粗，值列宋体；外边框与内边框均为细实线。
     *
     * @param document 文档
     * @param rows     每行两个元素：[标签, 值]
     */
    private void createKeyValueTable(XWPFDocument document, String[][] rows) {
        // createTable(rows, 2)：rows 行 2 列，POI 会自动为每个单元格创建空段落
        XWPFTable table = document.createTable(rows.length, 2);
        table.setWidth("100%");
        table.setTableAlignment(TableRowAlign.CENTER);
        // 单元格内边距（twips）：上、左、下、右
        table.setCellMargins(60, 120, 60, 120);
        // POI 4.1.2 的 createTable(rows, cols) 不会生成 <w:tblGrid>（OOXML 规范要求表格必须有列网格），
        // 缺少时 Word 可能能打开但 python-docx 等严格解析器会报错、列宽也会退化为自动；
        // 这里显式补齐列网格（2 列：24% / 76%，用相对 twips 宽度 2400 / 7600 表示）。
        ensureTwoColumnGrid(table);
        // 显式设置边框：POI 默认表格无边框，直接显示会"没有表格线"
        XWPFTable.XWPFBorderType borderType = XWPFTable.XWPFBorderType.SINGLE;
        table.setTopBorder(borderType, 4, 0, COLOR_BORDER);
        table.setBottomBorder(borderType, 4, 0, COLOR_BORDER);
        table.setLeftBorder(borderType, 4, 0, COLOR_BORDER);
        table.setRightBorder(borderType, 4, 0, COLOR_BORDER);
        table.setInsideHBorder(borderType, 4, 0, COLOR_INNER_BORDER);
        table.setInsideVBorder(borderType, 4, 0, COLOR_INNER_BORDER);

        for (int i = 0; i < rows.length; i++) {
            XWPFTableRow row = table.getRow(i);
            if (row == null) {
                continue;
            }
            fillLabelCell(row.getCell(0), rows[i][0]);
            fillValueCell(row.getCell(1), rows[i][1]);
        }
    }

    /**
     * 为两列表格补齐 OOXML 列网格（{@code <w:tblGrid><w:gridCol w:w="..."/></w:tblGrid>}）。
     *
     * <p>POI 4.1.2 的 {@code createTable(rows, cols)} 只创建 tblPr 与 tr/tc，不创建 tblGrid；
     * 按 OOXML 规范 tblGrid 是表格的必需子元素（且必须位于 tblPr 之后、tr 之前）。
     * 这里通过 XmlBeans 的 CTTbl API 补齐两列网格；XmlBeans 会按 schema 顺序把 tblGrid 序列化到
     * tblPr 之后，从而得到规范、可被 Word / python-docx / LibreOffice 正常解析的表格。</p>
     *
     * @param table 两列键值表格
     */
    private void ensureTwoColumnGrid(XWPFTable table) {
        CTTbl ctTbl = table.getCTTbl();
        if (ctTbl.getTblGrid() != null) {
            // 已存在列网格（例如后续 POI 版本 createTable 自动补齐）则不重复添加
            return;
        }
        CTTblGrid grid = ctTbl.addNewTblGrid();
        // 与单元格宽度 24% / 76% 对应的相对列宽（Word 以 gridCol 宽度分配列宽）
        grid.addNewGridCol().setW(BigInteger.valueOf(2400L));
        grid.addNewGridCol().setW(BigInteger.valueOf(7600L));
    }

    /**
     * 标签单元格：宽 24%，浅蓝底纹，黑体 11pt 加粗居中，垂直居中。
     */
    private void fillLabelCell(XWPFTableCell cell, String label) {
        if (cell == null) {
            return;
        }
        cell.setColor(COLOR_LABEL_BG);
        cell.setVerticalAlignment(XWPFTableCell.XWPFVertAlign.CENTER);
        cell.setWidth("24%");
        XWPFParagraph paragraph = cell.getParagraphs().get(0);
        paragraph.setAlignment(ParagraphAlignment.CENTER);
        paragraph.setSpacingBefore(30);
        paragraph.setSpacingAfter(30);
        XWPFRun run = paragraph.createRun();
        run.setText(label == null ? "" : label);
        run.setBold(true);
        run.setFontSize(11);
        run.setColor(COLOR_TITLE);
        applyFont(run, FONT_HEI);
    }

    /**
     * 值单元格：宽 76%，宋体 11pt 左对齐，垂直居中；自动换行由 Word 处理。
     */
    private void fillValueCell(XWPFTableCell cell, String value) {
        if (cell == null) {
            return;
        }
        cell.setVerticalAlignment(XWPFTableCell.XWPFVertAlign.CENTER);
        cell.setWidth("76%");
        XWPFParagraph paragraph = cell.getParagraphs().get(0);
        paragraph.setAlignment(ParagraphAlignment.LEFT);
        paragraph.setSpacingBefore(30);
        paragraph.setSpacingAfter(30);
        XWPFRun run = paragraph.createRun();
        run.setText(value == null ? "" : value);
        run.setFontSize(11);
        run.setColor(COLOR_TEXT);
        applyFont(run, FONT_SONG);
    }

    /**
     * 生成时间（右对齐）与报告说明（居中、灰色小字）。
     */
    private void addGenerationInfo(XWPFDocument document) {
        XWPFParagraph timeParagraph = document.createParagraph();
        timeParagraph.setAlignment(ParagraphAlignment.RIGHT);
        timeParagraph.setSpacingBefore(260);
        timeParagraph.setSpacingAfter(60);
        XWPFRun timeRun = timeParagraph.createRun();
        timeRun.setText("生成时间：" + LocalDateTime.now().format(DATE_TIME_FORMATTER));
        timeRun.setFontSize(10);
        timeRun.setColor(COLOR_MUTED);
        applyFont(timeRun, FONT_SONG);

        XWPFParagraph noteParagraph = document.createParagraph();
        noteParagraph.setAlignment(ParagraphAlignment.CENTER);
        noteParagraph.setSpacingBefore(40);
        XWPFRun noteRun = noteParagraph.createRun();
        noteRun.setText("本报告由预制菜WMS系统自动生成，仅用于内部质检记录。");
        noteRun.setFontSize(9);
        noteRun.setColor(COLOR_MUTED);
        applyFont(noteRun, FONT_SONG);
    }

    /**
     * 根据检验结果/缺陷原因/处理建议组织结论文字：
     * <ul>
     *   <li>检验结果为"合格"：同意按正常流程入库；</li>
     *   <li>检验结果为"不合格"：需按不合格品流程处理，并补充缺陷原因与处理建议；</li>
     *   <li>检验结果为空（如状态仍为待检）：说明尚未录入检验结果，不臆造结论；</li>
     *   <li>其他结果：如实描述检验结果。</li>
     * </ul>
     */
    private String buildConclusion(QualityCheckDetail detail, QualityCheckHead head) {
        String result = detail == null || detail.getInspection_result() == null
                ? "" : detail.getInspection_result().trim();
        String status = head.getOrder_status() == null ? "" : head.getOrder_status().trim();
        StringBuilder conclusion = new StringBuilder();

        if (result.isEmpty()) {
            String statusText = status.isEmpty() ? "待检" : status;
            conclusion.append("本质检单当前状态为“").append(statusText)
                    .append("”，尚未录入检验结果；待质检完成并录入结果后，可重新生成含最终结论的质检报告。");
            return conclusion.toString();
        }

        if ("合格".equals(result)) {
            conclusion.append("经质检员检验，本批次货物检验结果为“合格”，符合入库质量要求，同意按正常流程办理入库。");
        } else if ("不合格".equals(result)) {
            conclusion.append("经质检员检验，本批次货物检验结果为“不合格”，不符合入库质量要求，需按不合格品流程处理。");
        } else {
            conclusion.append("经质检员检验，本批次货物检验结果为“").append(result).append("”。");
        }

        // 缺陷原因、处理建议：有内容才追加，避免出现"缺陷原因：—"这类无意义句子
        String defectReason = detail == null ? null : detail.getDefect_reason();
        if (defectReason != null && !defectReason.trim().isEmpty()) {
            conclusion.append("缺陷原因：").append(ensureSentence(defectReason));
        }
        String handlingSuggestion = detail == null ? null : detail.getHandling_suggestion();
        if (handlingSuggestion != null && !handlingSuggestion.trim().isEmpty()) {
            conclusion.append("处理建议：").append(ensureSentence(handlingSuggestion));
        }
        return conclusion.toString();
    }

    /**
     * 质检员显示名：优先真实姓名，其次用户名，再退化为用户 id，最后占位符。
     */
    private String resolveInspectorName(User inspector, Integer inspectorId) {
        if (inspector != null) {
            if (inspector.getReal_name() != null && !inspector.getReal_name().trim().isEmpty()) {
                return inspector.getReal_name().trim();
            }
            if (inspector.getUsername() != null && !inspector.getUsername().trim().isEmpty()) {
                return inspector.getUsername().trim();
            }
        }
        if (inspectorId != null) {
            return "用户#" + inspectorId;
        }
        return EMPTY_VALUE;
    }

    /**
     * 统一设置字体：{@code setFontFamily(font)} 设置西文字体，再显式指定 eastAsia，
     * 保证中文在 Word 中也按宋体/黑体渲染（POI 4.1.2 的 FontCharRange 枚举支持 eastAsia）。
     */
    private void applyFont(XWPFRun run, String fontFamily) {
        run.setFontFamily(fontFamily);
        run.setFontFamily(fontFamily, XWPFRun.FontCharRange.eastAsia);
    }

    /**
     * 单元格/段落显示值：null 或空白显示占位符；把换行归一为空格（避免 Word 中换行丢失或错位）。
     */
    private String display(String value) {
        if (value == null) {
            return EMPTY_VALUE;
        }
        String normalized = value.replace('\r', ' ').replace('\n', ' ').trim();
        return normalized.isEmpty() ? EMPTY_VALUE : normalized;
    }

    /**
     * 保证一句话以句号/分号/感叹号结尾，避免拼接时出现"。。"或缺少标点。
     */
    private String ensureSentence(String text) {
        String trimmed = text.trim();
        if (trimmed.isEmpty()) {
            return "";
        }
        char last = trimmed.charAt(trimmed.length() - 1);
        if (last == '。' || last == '；' || last == ';' || last == '.' || last == '！' || last == '!') {
            return trimmed;
        }
        return trimmed + "。";
    }
}
