package com.neuedu.pmf.webservice;

import jakarta.xml.ws.Endpoint;
import org.apache.cxf.Bus;
import org.apache.cxf.jaxws.EndpointImpl;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

/**
 * CXF Web Service 配置（课程 4.4）
 *
 * <p>把 InventoryWebService 发布到 CXF 的 Servlet 下：publish 的地址是 "/ws/inventory"，
 * 再叠加 cxf.path（未显式配置时默认 /services），因此完整访问路径为：</p>
 * <ul>
 *   <li>WSDL：http://&lt;host&gt;:8088/services/ws/inventory?wsdl</li>
 *   <li>调用入口：http://&lt;host&gt;:8088/services/ws/inventory</li>
 * </ul>
 *
 * <p>依赖 cxf-spring-boot-starter-jaxws（pom 已引入），Bus 由 starter 自动配置，
 * Spring Boot 启动后该 Endpoint 会自动注册到 CXF Servlet。</p>
 */
@Configuration
public class CxfConfig {

    /**
     * 发布库存查询 SOAP 服务
     *
     * <p>注意返回类型：CXF 4.x 的 EndpointImpl 继承自 JAX-WS 的 jakarta.xml.ws.Endpoint
     * （不是 org.apache.cxf.endpoint.Endpoint），这是 CXF 官方 Spring Boot 示例的写法：
     * new EndpointImpl(bus, impl) -> publish(address) -> return endpoint。</p>
     *
     * @param bus                 CXF 总线（自动注入）
     * @param inventoryWebService 库存查询 Web Service 实现（@Service 注入）
     * @return 已发布的 CXF Endpoint（EndpointImpl 是 jakarta.xml.ws.Endpoint 的子类）
     */
    @Bean
    public Endpoint inventoryEndpoint(Bus bus, InventoryWebService inventoryWebService) {
        EndpointImpl endpoint = new EndpointImpl(bus, inventoryWebService);
        // 发布地址：最终 URL 为 cxf.path(/services) + /ws/inventory
        endpoint.publish("/ws/inventory");
        return endpoint;
    }
}
