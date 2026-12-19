package com.neuedu.pmf.controller;

import com.neuedu.pmf.common.ResultData;
import com.neuedu.pmf.service.SystemStatusService;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

/**
 * AI 能力中心：服务状态探测（高级契约 v2）。
 * 需要 JWT（未被 JwtAuthenticationFilter 放行）。
 */
@RestController
@RequestMapping("/ai")
public class AiStatusController {

    @Autowired
    private SystemStatusService systemStatusService;

    /** 探测 llm(8004) / rag(8002) / graph(8003) / face(8001)，1s 超时，失败即 false */
    @GetMapping("/status")
    public ResultData status() {
        return ResultData.success(systemStatusService.status());
    }
}
