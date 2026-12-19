package com.neuedu.pmf.service;

import com.neuedu.pmf.common.ResultData;
import jakarta.servlet.http.HttpServletRequest;
import org.springframework.web.multipart.MultipartFile;

public interface FaceService {

    ResultData register(Integer userId, MultipartFile file, String password, HttpServletRequest request);

    ResultData login(MultipartFile file, HttpServletRequest request);

    ResultData loginWithLiveness(java.util.List<MultipartFile> frames, HttpServletRequest request);

    ResultData status(Integer userId);

    ResultData update(Integer userId, MultipartFile file, String password, HttpServletRequest request);

    ResultData delete(Integer userId, String password, HttpServletRequest request);

    ResultData adminList(Integer operatorId);

    ResultData adminUpdate(Integer operatorId, Integer userId, MultipartFile file, HttpServletRequest request);

    ResultData adminDelete(Integer operatorId, Integer userId, HttpServletRequest request);
}
