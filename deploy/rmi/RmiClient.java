import com.neuedu.pmf.rmi.InventoryQuery;

import java.rmi.Naming;
import java.rmi.registry.LocateRegistry;
import java.rmi.registry.Registry;
import java.util.Arrays;

/**
 * RMI 客户端（课程 4.3，宿主机独立运行，不参与 Maven 构建）
 *
 * <p>后端容器已把 RMI 端口映射到宿主机（1099 注册表、1100 远程对象），
 * 所以在宿主机（Windows 本机）直接连 localhost:1099 即可调用容器内发布的 RMI 服务。</p>
 *
 * <p>编译与运行（在项目根目录 <PROJECT_ROOT> 下执行，需 JDK 17+）：</p>
 * <pre>
 * javac -encoding UTF-8 -d deploy/rmi/out ^
 *       backend/PMF/src/main/java/com/neuedu/pmf/rmi/InventoryQuery.java ^
 *       deploy/rmi/RmiClient.java
 * java -cp deploy/rmi/out RmiClient
 * </pre>
 *
 * <p>说明：RMI 客户端依赖服务端同一个远程接口（com.neuedu.pmf.rmi.InventoryQuery），
 * 因此编译时把该接口源码一起编译；如果后端已经执行过 Maven 构建，也可以用
 * -cp backend/PMF/target/classes 代替直接编译接口源码。</p>
 */
public class RmiClient {

    /** RMI 注册表主机（docker-compose 已把容器 1099 映射到宿主机 localhost） */
    private static final String RMI_HOSTNAME = "localhost";

    /** RMI 注册表端口 */
    private static final int RMI_REGISTRY_PORT = 1099;

    /** 服务端绑定的完整 RMI 地址 */
    private static final String RMI_BIND_URL = "rmi://localhost:1099/InventoryQuery";

    /** 验收用的货物 ID */
    private static final int GOODS_ID = 1;

    public static void main(String[] args) {
        try {
            // 1. 连接宿主机上的 RMI 注册表（端口由 docker-compose 映射）
            Registry registry = LocateRegistry.getRegistry(RMI_HOSTNAME, RMI_REGISTRY_PORT);
            System.out.println("RMI 注册表连接成功：" + RMI_HOSTNAME + ":" + RMI_REGISTRY_PORT
                    + "，已绑定服务=" + Arrays.toString(registry.list()));

            // 2. 按绑定地址查找远程对象（得到服务端导出的 stub）
            InventoryQuery inventoryQuery = (InventoryQuery) Naming.lookup(RMI_BIND_URL);
            System.out.println("RMI 服务查找成功：" + RMI_BIND_URL);

            // 3. 调用远程方法：查询 goodsId=1 的库存合计
            long start = System.currentTimeMillis();
            int total = inventoryQuery.totalQuantityByGoodsId(GOODS_ID);
            long cost = System.currentTimeMillis() - start;
            System.out.println("RMI 调用结果：goodsId=" + GOODS_ID + "，库存合计=" + total + "，耗时=" + cost + "ms");
        } catch (Exception e) {
            // 注册表未启动、服务未绑定、网络不通等都在这里统一打印，便于排查
            System.err.println("RMI 调用失败：" + e.getMessage());
            e.printStackTrace();
        }
    }
}
