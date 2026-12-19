package com.neuedu.pmf.controller;

import com.neuedu.pmf.common.ResultData;
import com.neuedu.pmf.exception.BusinessException;
import com.neuedu.pmf.service.AgentService;
import jakarta.servlet.http.HttpServletRequest;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.web.bind.annotation.*;

import java.util.Map;

@RestController
@RequestMapping("/agent")
public class AgentController {

    @Autowired
    private AgentService agentService;

    /** 新建任务会话（用户第一次布置任务） */
    @PostMapping("/task")
    public ResultData create(@RequestBody Map<String, Object> body, HttpServletRequest request) {
        String message = body.get("message") == null ? "" : String.valueOf(body.get("message"));
        return agentService.createTask(currentUserId(request), message);
    }

    /** 继续对话（补充任务细节） */
    @PostMapping("/task/{taskId}/message")
    public ResultData message(@PathVariable Long taskId,
                              @RequestBody Map<String, Object> body,
                              HttpServletRequest request) {
        String message = body.get("message") == null ? "" : String.valueOf(body.get("message"));
        return agentService.sendMessage(currentUserId(request), taskId, message);
    }

    /** 查询任务卡片 */
    @GetMapping("/task/{taskId}")
    public ResultData get(@PathVariable Long taskId, HttpServletRequest request) {
        return agentService.getTask(currentUserId(request), taskId);
    }

    /** 点击“一键执行” */
    @PostMapping("/task/{taskId}/execute")
    public ResultData execute(@PathVariable Long taskId, HttpServletRequest request) {
        return agentService.execute(currentUserId(request), taskId);
    }

    /** 取消任务 */
    @PostMapping("/task/{taskId}/cancel")
    public ResultData cancel(@PathVariable Long taskId, HttpServletRequest request) {
        return agentService.cancel(currentUserId(request), taskId);
    }

    private Integer currentUserId(HttpServletRequest request) {
        Object value = request.getAttribute("userId");
        if (value == null) throw new BusinessException(1002, "令牌无效或已过期，请先登录");
        return ((Number) value).intValue();
    }
}
