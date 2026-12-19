package com.neuedu.pmf.mapper;

import com.neuedu.pmf.entity.KbDocument;
import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;

import java.util.ArrayList;

@Mapper
public interface KbDocumentMapper {

    ArrayList<KbDocument> listByKb(@Param("kbId") Long kbId, @Param("userId") Integer userId);

    KbDocument findById(@Param("docId") Long docId);

    int save(KbDocument doc);

    /** 入库结束后更新状态/块数/字数/图谱状态/错误信息 */
    int updateAfterIngest(KbDocument doc);

    /** 替换文件时更新文件元信息并重置处理状态 */
    int updateFile(KbDocument doc);

    int deleteById(@Param("docId") Long docId);

    int deleteByKb(@Param("kbId") Long kbId);

    int countByKb(@Param("kbId") Long kbId);

    /** 单 KB 聚合：docCount / chunkCount / charCount（统计降级与兜底） */
    java.util.Map<String, Object> sumByKb(@Param("kbId") Long kbId);

    /** 当前用户所有文档聚合：docCount / chunkCount / charCount（/kb/overview） */
    java.util.Map<String, Object> sumByUser(@Param("userId") Integer userId);

    /** 文档类型分布：[{type,count}] */
    java.util.List<java.util.Map<String, Object>> countByType(@Param("kbId") Long kbId);
}
