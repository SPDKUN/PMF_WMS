package com.neuedu.pmf.client;

/**
 * 人脸服务调用异常：携带业务错误码，由 FaceServiceImpl 转成 BusinessException
 */
public class FaceClientException extends RuntimeException {
    private final int code;

    public FaceClientException(int code, String message) {
        super(message);
        this.code = code;
    }

    public int getCode() {
        return code;
    }
}
