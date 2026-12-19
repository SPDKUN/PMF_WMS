package com.neuedu.pmf.context;

/**
 * 数据源路由上下文（实训 4-3 第 2 周：MySQL 读写分离 / 课程 4.6）
 *
 * <p>用 ThreadLocal 保存“当前线程本次请求是不是只读查询”，生命周期与线程绑定：</p>
 * <ul>
 *   <li>{@link com.neuedu.pmf.aop.ReadOnlyAspect} 在进入 {@code @ReadOnly} 方法前 {@link #set(boolean) set(true)}，
 *       方法结束（含抛异常）后恢复旧值；</li>
 *   <li>{@link com.neuedu.pmf.config.DataSourceConfig.RoutingDataSource} 在每次获取连接时通过
 *       {@link #isReadOnly()} 决定走主库还是从库；</li>
 *   <li>请求结束后必须清除，避免 Tomcat 线程池复用线程时把“只读”状态带到下一个写请求。</li>
 * </ul>
 *
 * <p>为什么用 ThreadLocal：Spring MVC 一次请求固定在一个线程上执行，数据源路由发生在
 * Mapper 执行、获取 Connection 的瞬间，没有参数可以传递，ThreadLocal 是成本最低的“隐式参数”。</p>
 */
public final class DataSourceContext {

    /**
     * 当前线程的只读标记：
     * null = 未标记（默认走主库）；Boolean.TRUE = 只读查询；Boolean.FALSE = 显式非只读。
     */
    private static final ThreadLocal<Boolean> READ_ONLY = new ThreadLocal<>();

    private DataSourceContext() {
        // 工具类禁止实例化
    }

    /**
     * 设置当前线程的只读标记。
     *
     * @param readOnly true 表示本次查询可以走从库
     */
    public static void set(boolean readOnly) {
        READ_ONLY.set(readOnly);
    }

    /**
     * 取出当前线程的只读标记（可能为 null，用于切面保存/恢复旧值，支持嵌套调用）。
     *
     * @return null / Boolean.TRUE / Boolean.FALSE
     */
    public static Boolean get() {
        return READ_ONLY.get();
    }

    /**
     * 当前线程是否处于只读查询上下文（未设置或显式设置 false 都返回 false）。
     *
     * @return true 表示可以路由到从库
     */
    public static boolean isReadOnly() {
        return Boolean.TRUE.equals(READ_ONLY.get());
    }

    /**
     * 清除当前线程的只读标记（必须在请求/方法结束时调用，防止线程复用造成状态串扰）。
     */
    public static void clear() {
        READ_ONLY.remove();
    }
}
