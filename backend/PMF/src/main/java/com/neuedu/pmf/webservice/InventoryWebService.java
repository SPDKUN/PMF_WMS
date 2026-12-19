package com.neuedu.pmf.webservice;

import jakarta.jws.WebMethod;
import jakarta.jws.WebParam;
import jakarta.jws.WebService;

/**
 * 库存查询 Web Service 接口（课程 4.4）
 *
 * <p>通过 CXF 发布为 SOAP 服务，命名空间固定为 http://ws.pmf.neuedu.com/，
 * 服务名为 InventoryWebService（会体现在生成的 WSDL 中）。</p>
 *
 * <p>注意：Spring Boot 3 已切换到 jakarta.* 命名空间，因此注解来自 jakarta.jws，
 * 而不是旧版 JDK 自带的 javax.jws。</p>
 */
// 注意：JAX-WS 规范不允许 SEI（接口）上的 @WebService 同时写 serviceName/portName/endpointInterface，
// 否则 CXF 启动会抛 "Attributes portName, serviceName and endpointInterface are not allowed in the @WebService annotation of an SEI"，
// 因此 serviceName 只写在实现类 InventoryWebServiceImpl 上（2026-12-13 实测踩坑修复）。
@WebService(targetNamespace = "http://ws.pmf.neuedu.com/")
public interface InventoryWebService {

    /**
     * 按货物 ID 查询库存合计
     *
     * @param goodsId 货物 ID（WSDL 参数名为 goodsId）
     * @return 便于人工验收的字符串，如 "goodsId=1 库存合计=40"
     */
    @WebMethod
    String stockOf(@WebParam(name = "goodsId") int goodsId);
}
