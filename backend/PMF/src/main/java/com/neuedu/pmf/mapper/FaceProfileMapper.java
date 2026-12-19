package com.neuedu.pmf.mapper;

import com.neuedu.pmf.entity.FaceProfile;
import com.neuedu.pmf.vo.FaceProfileVO;
import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;

import java.util.ArrayList;

@Mapper
public interface FaceProfileMapper {

    FaceProfile findByUserId(@Param("userId") Integer userId);

    int upsert(FaceProfile profile);

    int deleteByUserId(@Param("userId") Integer userId);

    ArrayList<FaceProfileVO> listAllWithUser();
}
