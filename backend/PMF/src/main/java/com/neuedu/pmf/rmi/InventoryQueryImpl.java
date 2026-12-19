package com.neuedu.pmf.rmi;

import com.neuedu.pmf.entity.Inventory;
import com.neuedu.pmf.mapper.InventoryMapper;
import jakarta.annotation.PostConstruct;
import jakarta.annotation.PreDestroy;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.stereotype.Component;

import java.rmi.Naming;
import java.rmi.RemoteException;
import java.rmi.registry.LocateRegistry;
import java.rmi.registry.Registry;
import java.rmi.server.UnicastRemoteObject;
import java.util.ArrayList;

/**
 * RMI 库存查询服务实现（课程 4.3）
 *
 * <p>应用启动时（{@link PostConstruct}）自动完成三件事：</p>
 * <ol>
 *   <li>在本机 1099 端口创建（或复用）RMI 注册表；</li>
 *   <li>把当前对象导出到固定端口 1100（docker-compose 已把该端口映射到宿主机）；</li>
 *   <li>以 "rmi://localhost:1099/InventoryQuery" 为名称绑定服务，供远程客户端查找。</li>
 * </ol>
 *
 * <p>容错策略：RMI 是课程附加能力，启动失败只记录 error 日志，绝不阻止 Spring 应用启动，
 * 保证 8088 端口的 HTTP/WebService 功能不受影响。应用关闭时（{@link PreDestroy}）取消导出并释放端口。</p>
 */
@Slf4j
@Component
public class InventoryQueryImpl implements InventoryQuery {

    /** RMI 注册表端口（与 docker-compose 暴露的 1099 对应） */
    private static final int RMI_REGISTRY_PORT = 1099;

    /** 远程对象导出端口（固定端口，便于 docker-compose 映射到宿主机直连验证） */
    private static final int RMI_EXPORT_PORT = 1100;

    /**
     * 对外声明的 RMI 主机名。
     * 容器内的真实 IP 是 172.x，宿主机无法回连；docker-compose 已把 1099/1100 映射到宿主机 localhost，
     * 因此这里统一声明为 localhost，客户端拿到的 stub 地址才能被宿主机访问。
     */
    private static final String RMI_HOSTNAME = "localhost";

    /** 完整 RMI 绑定地址 */
    private static final String RMI_BIND_URL = "rmi://localhost:1099/InventoryQuery";

    @Autowired
    private InventoryMapper inventoryMapper;

    /** 本进程创建的注册表引用，应用关闭时用于释放 1099 端口 */
    private Registry registry;

    /**
     * 启动 RMI 服务：创建注册表 -> 导出远程对象 -> 绑定服务名。
     * 全过程 try/catch，任何一步失败只记录日志，不影响应用启动。
     */
    @PostConstruct
    public void startRmiService() {
        long start = System.currentTimeMillis();
        try {
            // 1. 必须在导出远程对象之前设置主机名，否则 stub 中会带上容器内网 IP，宿主机连不上
            System.setProperty("java.rmi.server.hostname", RMI_HOSTNAME);

            // 2. 创建 RMI 注册表；端口已被占用（如同 JVM 重复初始化、热重启）时复用已有注册表
            try {
                registry = LocateRegistry.createRegistry(RMI_REGISTRY_PORT);
                log.info("RMI 注册表创建成功：{}:{}", RMI_HOSTNAME, RMI_REGISTRY_PORT);
            } catch (RemoteException e) {
                registry = LocateRegistry.getRegistry(RMI_HOSTNAME, RMI_REGISTRY_PORT);
                log.warn("RMI 注册表端口 {} 已被占用，改用已有注册表：{}", RMI_REGISTRY_PORT, e.getMessage());
            }

            // 3. 导出远程对象到固定端口 1100
            UnicastRemoteObject.exportObject(this, RMI_EXPORT_PORT);
            log.info("RMI 远程对象导出成功：端口 {}", RMI_EXPORT_PORT);

            // 4. 把服务名绑定到注册表，客户端通过该名称查找
            Naming.rebind(RMI_BIND_URL, this);
            log.info("RMI 库存查询服务启动成功：{}，启动耗时={}ms", RMI_BIND_URL,
                    System.currentTimeMillis() - start);
        } catch (Exception e) {
            // RMI 启动失败不影响应用其他功能（HTTP 接口、WebService 照常使用）
            log.error("RMI 库存查询服务启动失败（不影响应用启动，Web 接口仍可用）：{}", e.getMessage(), e);
        }
    }

    /**
     * 关闭 RMI 服务：取消导出远程对象，并释放注册表占用的 1099 端口。
     * 每一步单独 try/catch，避免关闭阶段抛异常影响容器优雅停机。
     */
    @PreDestroy
    public void stopRmiService() {
        try {
            UnicastRemoteObject.unexportObject(this, true);
            log.info("RMI 库存查询服务已停止：{}", RMI_BIND_URL);
        } catch (Exception e) {
            log.warn("RMI 远程对象取消导出失败：{}", e.getMessage());
        }
        try {
            if (registry != null) {
                UnicastRemoteObject.unexportObject(registry, true);
                registry = null;
                log.info("RMI 注册表已释放：端口 {}", RMI_REGISTRY_PORT);
            }
        } catch (Exception e) {
            log.warn("RMI 注册表释放失败：{}", e.getMessage());
        }
    }

    /**
     * 远程调用入口：按货物 ID 汇总库存数量。
     *
     * <p>用 InventoryMapper.findInventoryByGoodsId 查出该货物在所有仓库/库位/批次上的库存记录，
     * 再逐条累加 quantity；列表为空、记录为空、数量为空都按 0 处理，避免远程调用出现 NPE。</p>
     */
    @Override
    public int totalQuantityByGoodsId(int goodsId) throws RemoteException {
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
            log.info("RMI 调用完成：totalQuantityByGoodsId(goodsId={})，库存合计={}，耗时={}ms",
                    goodsId, total, System.currentTimeMillis() - start);
            return total;
        } catch (Exception e) {
            // 数据库异常等统一转成 RemoteException，客户端能明确感知调用失败
            log.error("RMI 调用失败：totalQuantityByGoodsId(goodsId={})，耗时={}ms，原因：{}",
                    goodsId, System.currentTimeMillis() - start, e.getMessage(), e);
            throw new RemoteException("查询货物库存合计失败：goodsId=" + goodsId, e);
        }
    }
}
