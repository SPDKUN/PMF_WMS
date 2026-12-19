package com.neuedu.pmf.mapper;

import com.neuedu.pmf.entity.FaceAuditLog;
import org.apache.ibatis.annotations.Mapper;

@Mapper
public interface FaceAuditLogMapper {
    int insert(FaceAuditLog log);
}
