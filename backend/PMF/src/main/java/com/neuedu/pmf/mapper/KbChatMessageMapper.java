package com.neuedu.pmf.mapper;

import com.neuedu.pmf.entity.KbChatMessage;
import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;

import java.util.ArrayList;

@Mapper
public interface KbChatMessageMapper {

    int save(KbChatMessage message);

    /** 某知识库的最近问答记录（会话回放/审计用） */
    ArrayList<KbChatMessage> listRecent(@Param("kbId") Long kbId,
                                        @Param("userId") Integer userId,
                                        @Param("limit") Integer limit);

    /** 删除知识库时一并清理其问答记录 */
    int deleteByKb(@Param("kbId") Long kbId);

    /** 某 KB 的提问次数（role=user），统计用 */
    int countByKbRole(@Param("kbId") Long kbId,
                      @Param("userId") Integer userId,
                      @Param("role") String role);

    /** 当前用户全部提问次数，/kb/overview 用 */
    int countByUserRole(@Param("userId") Integer userId, @Param("role") String role);
}
