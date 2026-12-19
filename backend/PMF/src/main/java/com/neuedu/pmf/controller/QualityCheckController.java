package com.neuedu.pmf.controller;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.neuedu.pmf.common.ResultCode;
import com.neuedu.pmf.common.ResultData;
import com.neuedu.pmf.entity.Batch;
import com.neuedu.pmf.entity.Goods;
import com.neuedu.pmf.entity.QualityCheckDetail;
import com.neuedu.pmf.entity.QualityCheckHead;
import com.neuedu.pmf.entity.User;
import com.neuedu.pmf.mapper.BatchMapper;
import com.neuedu.pmf.mapper.GoodsMapper;
import com.neuedu.pmf.mapper.QualityCheckDetailMapper;
import com.neuedu.pmf.mapper.QualityCheckHeadMapper;
import com.neuedu.pmf.mapper.UserMapper;
import com.neuedu.pmf.service.QualityCheckService;
import com.neuedu.pmf.util.WordReportUtil;
import com.neuedu.pmf.vo.CreateQcRequest;
import com.neuedu.pmf.vo.CompleteQcRequest;
import jakarta.servlet.http.HttpServletResponse;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.web.bind.annotation.*;

import java.io.IOException;

@RestController
@RequestMapping("/qualityCheck")
public class QualityCheckController {

    private static final Logger log = LoggerFactory.getLogger(QualityCheckController.class);

    @Autowired
    private QualityCheckService qualityCheckService;

    /** 以下 Mapper 仅用于"下载 Word 质检报告"接口按需查数（课程 4.16 原生 POI 组件复用） */
    @Autowired
    private QualityCheckHeadMapper qualityCheckHeadMapper;

    @Autowired
    private QualityCheckDetailMapper qualityCheckDetailMapper;

    @Autowired
    private BatchMapper batchMapper;

    @Autowired
    private GoodsMapper goodsMapper;

    @Autowired
    private UserMapper userMapper;

    /** Word 质检报告生成工具（POI XWPFDocument） */
    @Autowired
    private WordReportUtil wordReportUtil;

    /** 用于写出统一 JSON 错误响应（单据不存在 / 报告生成失败时） */
    @Autowired
    private ObjectMapper objectMapper;

    @PostMapping("/create")
    public ResultData create(@RequestBody CreateQcRequest request) {
        try {
            return ResultData.success(qualityCheckService.createQualityCheckTask(request));
        } catch (RuntimeException e) {
            return ResultData.fail(ResultCode.FAILED.getCode(), e.getMessage());
        }
    }

    @PutMapping("/complete/{taskId}")
    public ResultData complete(@PathVariable Integer taskId, @RequestBody CompleteQcRequest request) {
        try {
            qualityCheckService.completeQualityCheck(taskId, request);
            return ResultData.success();
        } catch (RuntimeException e) {
            return ResultData.fail(ResultCode.FAILED.getCode(), e.getMessage());
        }
    }

    @GetMapping("/myTasks")
    public ResultData myTasks(@RequestParam Integer assigneeId) {
        return ResultData.success(qualityCheckService.getMyTasks(assigneeId));
    }

    /**
     * 下载质检报告（Word .docx，实训 4-3 第 4 周：课程 4.16 常用组件复用——原生 POI）。
     *
     * <p>接口路径：{@code GET /qualityCheck/report/{qualityCheckNo}}（经 Nginx 为 {@code /api/qualityCheck/report/{qualityCheckNo}}）。</p>
     *
     * <p>响应约定：</p>
     * <ul>
     *   <li>成功：HTTP 200，{@code Content-Type: application/vnd.openxmlformats-officedocument.wordprocessingml.document}，
     *       {@code Content-Disposition: attachment; filename*=UTF-8''<URLEncoder 编码后的"质检报告_单号.docx">}，响应体为 docx 二进制；</li>
     *   <li>质检单不存在：不抛异常、不返回 500 空白页，返回统一 JSON（HTTP 200 + body.code=404 风格）；</li>
     *   <li>报告生成/写出异常：记录 error 日志，响应未提交时返回统一 JSON（body.code=500）。</li>
     * </ul>
     *
     * <p>数据来源：单头 quality_check_head（单号/类型/状态/质检员/质检时间/备注）、
     * 明细 quality_check_detail（批次号/货物/检验结果/缺陷原因/处理建议）、
     * 批次 batch、货物 goods、用户 user（质检员姓名）按需查询；任一关联数据缺失时报告用占位符展示，不因空指针失败。</p>
     *
     * <p>鉴权：本接口不在 JWT 白名单内，需要登录后访问（大屏只有 /dashboard/screen 是公开只读的）。</p>
     *
     * @param qualityCheckNo 质检单号（如 C20261219001）
     * @param response       HTTP 响应（直接写文件流）
     */
    @GetMapping("/report/{qualityCheckNo}")
    public void downloadReport(@PathVariable String qualityCheckNo, HttpServletResponse response) {
        // 1. 先查质检单头：单据不存在时返回统一 JSON（code=404 风格），不抛栈
        QualityCheckHead head = qualityCheckHeadMapper.findById(qualityCheckNo);
        if (head == null) {
            writeJsonError(response, ResultData.fail(ResultCode.NOT_FOUND.getCode(), "质检单不存在：" + qualityCheckNo));
            return;
        }

        try {
            // 2. 按需取关联数据：明细 -> 批次 -> 货物；质检员由单头 inspector_id 查用户
            QualityCheckDetail detail = qualityCheckDetailMapper.findByCheckNo(qualityCheckNo);
            Batch batch = null;
            if (detail != null && detail.getBatch_id() != null && !detail.getBatch_id().isEmpty()) {
                batch = batchMapper.findById(detail.getBatch_id());
            }
            Integer goodsId = detail == null ? null : detail.getGoods_id();
            if (goodsId == null && batch != null) {
                // 明细里没有 goods_id 时用批次的 goods_id 兜底
                goodsId = batch.getGoods_id();
            }
            Goods goods = goodsId == null ? null : goodsMapper.findById(goodsId);
            User inspector = head.getInspector_id() == null ? null : userMapper.findById(head.getInspector_id());

            // 3. 生成 Word 报告：先内存生成完整 docx，成功后再设置响应头，避免失败时用户下载到损坏文件
            byte[] report = wordReportUtil.buildQualityCheckReport(head, detail, batch, goods, inspector);

            // 4. 写入响应：docx 的 Content-Type + URLEncoder 编码的中文文件名
            wordReportUtil.writeDocx(response, report, "质检报告_" + qualityCheckNo + ".docx");
        } catch (Exception e) {
            // 生成/写出异常：记录 error 日志；若响应尚未提交则返回统一 JSON，避免前端收到空白 500
            log.error("下载质检报告失败：qualityCheckNo={}", qualityCheckNo, e);
            if (!response.isCommitted()) {
                writeJsonError(response, ResultData.fail(ResultCode.FAILED.getCode(), "质检报告生成失败，请稍后重试"));
            }
        }
    }

    /**
     * 写出统一 JSON 错误响应（与项目 ResultData 约定一致：HTTP 200 + body.code 表示业务状态）。
     */
    private void writeJsonError(HttpServletResponse response, ResultData resultData) {
        try {
            response.setContentType("application/json;charset=UTF-8");
            response.setCharacterEncoding("UTF-8");
            response.getWriter().write(objectMapper.writeValueAsString(resultData));
            response.getWriter().flush();
        } catch (IOException e) {
            log.warn("写出质检报告错误响应失败：{}", e.getMessage());
        }
    }
}
