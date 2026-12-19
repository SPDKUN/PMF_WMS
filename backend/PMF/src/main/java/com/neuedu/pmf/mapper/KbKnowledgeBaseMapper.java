package com.neuedu.pmf.mapper;

import com.neuedu.pmf.entity.KbKnowledgeBase;
import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;

import java.util.ArrayList;

@Mapper
public interface KbKnowledgeBaseMapper {

    /** 当前用户的知识库列表（按更新时间倒序） */
    ArrayList<KbKnowledgeBase> listByUser(@Param("userId") Integer userId);

    KbKnowledgeBase findById(@Param("kbId") Long kbId);

    KbKnowledgeBase findByUserAndName(@Param("userId") Integer userId, @Param("name") String name);

    int save(KbKnowledgeBase kb);

    int update(KbKnowledgeBase kb);

    int deleteById(@Param("kbId") Long kbId);

    /** 依据 kb_document 实际条数刷新 doc_count */
    int refreshDocCount(@Param("kbId") Long kbId);

    /** 当前用户知识库数量（/kb/overview 用） */
    int countByUser(@Param("userId") Integer userId);
}
