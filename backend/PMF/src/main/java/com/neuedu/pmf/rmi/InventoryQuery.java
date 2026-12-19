package com.neuedu.pmf.rmi;

import java.rmi.Remote;
import java.rmi.RemoteException;

/**
 * RMI 远程库存查询接口（课程 4.3）
 *
 * <p>RMI 远程接口的约定：</p>
 * <ol>
 *   <li>接口必须继承 {@link java.rmi.Remote}；</li>
 *   <li>接口中所有远程方法必须声明 {@code throws RemoteException}；</li>
 *   <li>服务端实现后通过 RMI 注册表绑定，客户端用 Naming.lookup 按名称查找。</li>
 * </ol>
 *
 * <p>本接口供宿主机上的独立客户端（deploy/rmi/RmiClient.java）调用，
 * 用于验证后端已发布的 RMI 服务是否可用。</p>
 */
public interface InventoryQuery extends Remote {

    /**
     * 按货物 ID 汇总库存数量（同一货物可能分布在多个仓库、库位、批次上）
     *
     * @param goodsId 货物 ID
     * @return 该货物的库存数量合计；无库存记录或数量为空时返回 0
     * @throws RemoteException 远程调用或数据库查询异常
     */
    int totalQuantityByGoodsId(int goodsId) throws RemoteException;
}
