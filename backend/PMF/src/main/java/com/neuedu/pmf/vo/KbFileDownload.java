package com.neuedu.pmf.vo;

import lombok.AllArgsConstructor;
import lombok.Data;
import lombok.NoArgsConstructor;
import org.springframework.core.io.Resource;

/**
 * 文档下载载体：控制器据此拼 Content-Disposition 与 Content-Type
 */
@Data
@AllArgsConstructor
@NoArgsConstructor
public class KbFileDownload {
    private String filename;
    private String contentType;
    private Resource resource;
}
