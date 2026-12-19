package com.neuedu.pmf.mapper;

import com.neuedu.pmf.entity.AgentTask;
import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;

@Mapper
public interface AgentTaskMapper {
    int insert(AgentTask task);
    AgentTask findByIdAndUser(@Param("taskId") Long taskId, @Param("userId") Integer userId);
    int update(AgentTask task);
}
