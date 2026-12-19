package com.neuedu.pmf.webservice;

import com.neuedu.pmf.entity.Inventory;
import com.neuedu.pmf.mapper.InventoryMapper;
import jakarta.jws.WebService;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.stereotype.Service;

import java.util.ArrayList;

/**
 * 库存查询 Web Service 实现（课程 4.4）
 *
 * <p>实现 InventoryWebService 接口，由 CxfConfig 发布为 SOAP 服务。
 * 数据来源与 RMI 服务一致：调用 InventoryMapper.findInventoryByGoodsId 汇总库存数量，
 * 返回中文可读字符串，便于在浏览器 WSDL 页面 / SoapUI 中直接验收。</p>
 */
@Slf4j
@Service
@WebService(endpointInterface = "com.neuedu.pmf.webservice.InventoryWebService",
        serviceName = "InventoryWebService")
public class InventoryWebServiceImpl implements InventoryWebService {

    @Autowired
    private InventoryMapper inventoryMapper;

    /**
     * 按货物 ID 查询库存合计。
     *
     * <p>查询失败不抛 SOAP Fault，而是返回带失败原因的字符串，方便调用方直接看到结果；
     * 真正的异常堆栈写入 error 日志，便于排查。</p>
     */
    @Override
    public String stockOf(int goodsId) {
        long start = System.currentTimeMillis();
        try {
            ArrayList<Inventory> inventoryList = inventoryMapper.findInventoryByGoodsId(goodsId);
            int total = 0;
            if (inventoryList != null) {
                for (Inventory inventory : inventoryList) {
                    if (inventory != null && inventory.getQuantity() != null) {
                        total += inventory.getQuantity();
                    }
                }
            }
            String result = "goodsId=" + goodsId + " 库存合计=" + total;
            log.info("WebService 调用完成：stockOf(goodsId={}) -> {}，耗时={}ms",
                    goodsId, result, System.currentTimeMillis() - start);
            return result;
        } catch (Exception e) {
            log.error("WebService 调用失败：stockOf(goodsId={})，耗时={}ms，原因：{}",
                    goodsId, System.currentTimeMillis() - start, e.getMessage(), e);
            return "goodsId=" + goodsId + " 库存查询失败：" + e.getMessage();
        }
    }
}
