package com.neuedu.pmf.service;

import com.neuedu.pmf.common.ResultData;

public interface AgentService {
    ResultData createTask(Integer userId, String message);
    ResultData sendMessage(Integer userId, Long taskId, String message);
    ResultData getTask(Integer userId, Long taskId);
    ResultData execute(Integer userId, Long taskId);
    ResultData cancel(Integer userId, Long taskId);
}
