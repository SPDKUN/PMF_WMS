package com.neuedu.pmf.config;

import com.neuedu.pmf.context.DataSourceContext;
import com.zaxxer.hikari.HikariDataSource;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.context.annotation.Primary;
import org.springframework.jdbc.datasource.lookup.AbstractRoutingDataSource;
import org.springframework.util.StringUtils;

import javax.sql.DataSource;
import java.util.HashMap;
import java.util.Map;

/**
 * 动态数据源配置：MySQL 一主一从的读写分离（实训 4-3 第 2 周 / 课程 4.6）
 *
 * <p>整体链路：</p>
 * <pre>
 * Service 查询方法标 @ReadOnly
 *        ↓（ReadOnlyAspect：方法执行期间设置 DataSourceContext 只读标记）
 * MyBatis 执行 SQL、向 DataSource 取 Connection
 *        ↓
 * RoutingDataSource.determineCurrentLookupKey()
 *        ↓
 * 只读标记 = true 且配置了从库 → "slave"（从库，只读）
 * 其余情况                     → "master"（主库，写库）
 * </pre>
 *
 * <p>关键设计（答辩口径）：</p>
 * <ul>
 *   <li><b>连接串来源</b>：容器部署优先读环境变量 DB_MASTER_URL / DB_SLAVE_URL / DB_USERNAME / DB_PASSWORD，
 *       未配置时回落到原有的 spring.datasource.*（本机直接运行、单机 MySQL 仍可用）；</li>
 *   <li><b>从库可选</b>：DB_SLAVE_URL 为空表示没启用读写分离，此时所有请求走主库，启动日志 warn 提示，
 *       保证“没搭从库也能正常启动”（故障降级的思想）；</li>
 *   <li><b>为什么用 AbstractRoutingDataSource</b>：它会在获取连接时回调 determineCurrentLookupKey()，
 *       按返回值从 targetDataSources 里挑一个真实连接池；MyBatis 只认这一个 @Primary DataSource，
 *       业务代码、Mapper XML 完全不用改；</li>
 *   <li><b>连接池参数</b>：主/从各一个 Hikari 池（maximumPoolSize=10 / minimumIdle=2），
 *       connectionTimeout=3s，从库不可用时快速失败，避免请求被长时间挂起；</li>
 *   <li><b>不回写从库</b>：@ReadOnly 只影响路由，写操作没有注解永远走主库，避免主从延迟导致的“写后读不一致”。</li>
 * </ul>
 */
@Configuration
public class DataSourceConfig {

    private static final Logger log = LoggerFactory.getLogger(DataSourceConfig.class);

    /** 路由键：主库（写） */
    public static final String LOOKUP_KEY_MASTER = "master";

    /** 路由键：从库（只读查询） */
    public static final String LOOKUP_KEY_SLAVE = "slave";

    /** MySQL 8 驱动类名（与 application.yaml 的 driver-class-name 保持一致） */
    private static final String DRIVER_CLASS_NAME = "com.mysql.cj.jdbc.Driver";

    /** 每个池的最大连接数 */
    private static final int MAXIMUM_POOL_SIZE = 10;

    /** 每个池的最小空闲连接数 */
    private static final int MINIMUM_IDLE = 2;

    /** 获取连接的超时时间（毫秒）：从库/主库不可用时快速失败，避免请求被长时间挂起 */
    private static final long CONNECTION_TIMEOUT_MS = 3000L;

    /** 主库连接串：DB_MASTER_URL 非空时用环境变量，否则回落到 spring.datasource.url */
    private final String effectiveMasterUrl;

    /** 从库连接串：DB_SLAVE_URL，允许为空（为空表示未启用读写分离，读写均走主库） */
    private final String effectiveSlaveUrl;

    /** 数据库账号：DB_USERNAME 优先，回落到 spring.datasource.username */
    private final String effectiveUsername;

    /** 数据库密码：DB_PASSWORD 优先，回落到 spring.datasource.password（只传给连接池，绝不打印日志） */
    private final String effectivePassword;

    /**
     * 构造时完成“环境变量优先、application.yaml 兜底”的取值，并校验主库连接串。
     * 使用构造器注入 @Value，配置项缺失时也能明确知道是哪一个参数缺失。
     *
     * @param dbMasterUrl             环境变量 DB_MASTER_URL（容器部署时由 docker-compose 注入）
     * @param dbSlaveUrl              环境变量 DB_SLAVE_URL（未配置读写分离时为空）
     * @param dbUsername              环境变量 DB_USERNAME
     * @param dbPassword              环境变量 DB_PASSWORD
     * @param springDatasourceUrl     application.yaml 的 spring.datasource.url（本机开发兜底）
     * @param springDatasourceUsername application.yaml 的 spring.datasource.username
     * @param springDatasourcePassword application.yaml 的 spring.datasource.password
     */
    public DataSourceConfig(@Value("${DB_MASTER_URL:}") String dbMasterUrl,
                            @Value("${DB_SLAVE_URL:}") String dbSlaveUrl,
                            @Value("${DB_USERNAME:}") String dbUsername,
                            @Value("${DB_PASSWORD:}") String dbPassword,
                            @Value("${spring.datasource.url:}") String springDatasourceUrl,
                            @Value("${spring.datasource.username:}") String springDatasourceUsername,
                            @Value("${spring.datasource.password:}") String springDatasourcePassword) {
        // 主库连接串：DB_MASTER_URL 优先，否则用 spring.datasource.url（兼容第 1 周的本机配置）
        this.effectiveMasterUrl = StringUtils.hasText(dbMasterUrl) ? dbMasterUrl.trim() : trimToEmpty(springDatasourceUrl);
        this.effectiveSlaveUrl = trimToEmpty(dbSlaveUrl);
        this.effectiveUsername = StringUtils.hasText(dbUsername) ? dbUsername : trimToEmpty(springDatasourceUsername);
        this.effectivePassword = StringUtils.hasText(dbPassword) ? dbPassword : trimToEmpty(springDatasourcePassword);
        if (!StringUtils.hasText(this.effectiveMasterUrl)) {
            throw new IllegalStateException(
                    "数据库主库连接串为空：请配置环境变量 DB_MASTER_URL，或在 application.yaml 中配置 spring.datasource.url");
        }
    }

    /**
     * 主库连接池（写库 + 没有 @ReadOnly 的查询）。
     *
     * @return 主库 Hikari 连接池
     */
    @Bean(name = "masterDataSource")
    public HikariDataSource masterDataSource() {
        return buildHikariDataSource(LOOKUP_KEY_MASTER, effectiveMasterUrl, effectiveUsername, effectivePassword);
    }

    /**
     * 从库连接池（只有 @ReadOnly 查询才会路由过来）。
     *
     * <p>从库未配置时该池同样指向主库地址：Hikari 是懒初始化（第一次 getConnection 才真正建连），
     * 且此时路由函数永远不会返回 "slave"，不会额外占用主库连接；保持两个池 Bean 始终存在，
     * 使 dataSource() 的依赖注入和本地单机开发都不需要额外条件分支。</p>
     *
     * @return 从库 Hikari 连接池
     */
    @Bean(name = "slaveDataSource")
    public HikariDataSource slaveDataSource() {
        String slavePoolUrl = StringUtils.hasText(effectiveSlaveUrl) ? effectiveSlaveUrl : effectiveMasterUrl;
        return buildHikariDataSource(LOOKUP_KEY_SLAVE, slavePoolUrl, effectiveUsername, effectivePassword);
    }

    /**
     * 路由数据源：MyBatis / 事务管理器使用的唯一 @Primary DataSource。
     *
     * <p>@Primary 保证 Spring Boot 的 MyBatis 自动配置在存在多个 DataSource Bean（master/slave）
     * 时仍然选中本路由数据源，Mapper XML、Service 代码无需任何改动。</p>
     *
     * @param masterDataSource 主库连接池
     * @param slaveDataSource  从库连接池
     * @return 读写分离路由数据源
     */
    @Bean
    @Primary
    public DataSource dataSource(@Qualifier("masterDataSource") DataSource masterDataSource,
                                 @Qualifier("slaveDataSource") DataSource slaveDataSource) {
        if (StringUtils.hasText(effectiveSlaveUrl)) {
            // 只打印 URL（不含账号密码），方便验收时在启动日志里确认主从配置生效
            log.info("[读写分离] 已启用 MySQL 主从读写分离：主库 URL = {}，从库 URL = {}；"
                    + "@ReadOnly 查询走从库，其余请求走主库", effectiveMasterUrl, effectiveSlaveUrl);
        } else {
            log.warn("未配置 DB_SLAVE_URL，读写均走主库");
        }
        return new RoutingDataSource(masterDataSource, slaveDataSource, effectiveSlaveUrl);
    }

    /**
     * 编程式创建一个 Hikari 连接池（池参数：最大 10、最小空闲 2、获取连接超时 3s）。
     *
     * @param poolName 池名称，日志/监控里用于区分主从（master / slave）
     * @param jdbcUrl  JDBC 连接串
     * @param username 数据库账号
     * @param password 数据库密码（不打印）
     * @return Hikari 连接池
     */
    private HikariDataSource buildHikariDataSource(String poolName, String jdbcUrl, String username, String password) {
        HikariDataSource dataSource = new HikariDataSource();
        dataSource.setPoolName(poolName);
        dataSource.setDriverClassName(DRIVER_CLASS_NAME);
        dataSource.setJdbcUrl(jdbcUrl);
        dataSource.setUsername(username);
        dataSource.setPassword(password);
        dataSource.setMaximumPoolSize(MAXIMUM_POOL_SIZE);
        dataSource.setMinimumIdle(MINIMUM_IDLE);
        // 3 秒拿不到连接就抛异常快速失败（与 Redis 2s 超时、缓存降级思路一致），避免主从故障时请求被长时间挂起
        dataSource.setConnectionTimeout(CONNECTION_TIMEOUT_MS);
        return dataSource;
    }

    /**
     * 空安全的 trim：配置项未注入时得到空串而不是 null，避免后续 NPE。
     *
     * @param value 原始配置值
     * @return 去掉首尾空白后的字符串；null 返回 ""
     */
    private static String trimToEmpty(String value) {
        return value == null ? "" : value.trim();
    }

    /**
     * 读写分离路由数据源。
     *
     * <p>继承 Spring 的 {@link AbstractRoutingDataSource}：每次业务代码（MyBatis）获取 Connection 时，
     * Spring 会回调 {@link #determineCurrentLookupKey()}，按返回的路由键从 targetDataSources 里取真实连接池；
     * 这样“读写分离”对业务代码完全透明。</p>
     */
    public static final class RoutingDataSource extends AbstractRoutingDataSource {

        private static final Logger log = LoggerFactory.getLogger(RoutingDataSource.class);

        /** 从库连接串：为空表示未配置从库，只读查询也只能回落主库 */
        private final String slaveUrl;

        /**
         * 构造路由数据源：注册主/从两个目标数据源，并把主库设为默认数据源。
         *
         * <p>注意：targetDataSources 的解析由 AbstractRoutingDataSource#afterPropertiesSet()（InitializingBean）
         * 在 Bean 初始化时完成，这里只负责设置属性，不能提前手动调用 afterPropertiesSet()。</p>
         *
         * @param masterDataSource 主库连接池
         * @param slaveDataSource  从库连接池
         * @param slaveUrl         从库连接串，可为空
         */
        public RoutingDataSource(DataSource masterDataSource, DataSource slaveDataSource, String slaveUrl) {
            this.slaveUrl = trimToEmpty(slaveUrl);
            Map<Object, Object> targetDataSources = new HashMap<>(2);
            targetDataSources.put(LOOKUP_KEY_MASTER, masterDataSource);
            // 从库未配置时 "slave" 键也指向主库：保证 targetDataSources 完整；
            // 同时 determineCurrentLookupKey() 不会返回 "slave"，所以该池实际不会被使用
            targetDataSources.put(LOOKUP_KEY_SLAVE, StringUtils.hasText(this.slaveUrl) ? slaveDataSource : masterDataSource);
            setTargetDataSources(targetDataSources);
            setDefaultTargetDataSource(masterDataSource);
        }

        /**
         * 决定本次 SQL 用哪个数据源：
         * 当且仅当“当前线程处于只读上下文”且“配置了从库”时返回 "slave"，否则返回 "master"。
         *
         * @return 路由键 master / slave
         */
        @Override
        protected Object determineCurrentLookupKey() {
            boolean readOnly = DataSourceContext.isReadOnly();
            boolean slaveAvailable = StringUtils.hasText(slaveUrl);
            String lookupKey = (readOnly && slaveAvailable) ? LOOKUP_KEY_SLAVE : LOOKUP_KEY_MASTER;
            if (log.isDebugEnabled()) {
                // 验收时可在启动日志里看到每条查询的路由结果，例如：
                // [读写分离] 路由选择：thread=http-nio-8088-exec-1, readOnly=true, 从库可用=true, 实际数据源=slave
                log.debug("[读写分离] 路由选择：thread={}, readOnly={}, 从库可用={}, 实际数据源={}",
                        Thread.currentThread().getName(), readOnly, slaveAvailable, lookupKey);
            }
            return lookupKey;
        }
    }
}
