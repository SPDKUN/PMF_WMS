package com.neuedu.pmf.aop;

import com.neuedu.pmf.context.DataSourceContext;
import org.aspectj.lang.ProceedingJoinPoint;
import org.aspectj.lang.annotation.Around;
import org.aspectj.lang.annotation.Aspect;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.core.Ordered;
import org.springframework.core.annotation.Order;
import org.springframework.stereotype.Component;

/**
 * 只读查询切面（实训 4-3 第 2 周：MySQL 读写分离 / 课程 4.6）
 *
 * <p>职责：拦截 {@link com.neuedu.pmf.annotation.ReadOnly @ReadOnly} 标注的方法，
 * 在方法执行期间把当前线程标记为只读，使 {@link com.neuedu.pmf.config.DataSourceConfig.RoutingDataSource}
 * 把 SQL 路由到从库；方法结束（正常返回或抛异常）后在 finally 中恢复旧值。</p>
 *
 * <p>三个实现要点（答辩口径）：</p>
 * <ol>
 *   <li><b>为什么用 AOP 而不是每个方法里手写</b>：数据源切换属于横切关注点，注解 + 切面把“哪些方法读从库”
 *       收敛到一处，业务代码零侵入，后续新增只读接口只加注解即可；</li>
 *   <li><b>嵌套/异常安全</b>：进入前先保存旧标记（Boolean，可能为 null），finally 恢复旧标记
 *       （旧值为 null 时 clear），既支持“只读方法里再调只读方法”的嵌套，也保证抛异常不会把只读状态泄漏给线程池；</li>
 *   <li><b>最高优先级</b>：{@code Ordered.HIGHEST_PRECEDENCE} 保证本切面在最外层执行，
 *       先于 {@code @Cacheable} 等缓存拦截器，保证缓存未命中真正查库时只读标记已经就位。</li>
 * </ol>
 */
@Aspect
@Component
@Order(Ordered.HIGHEST_PRECEDENCE)
public class ReadOnlyAspect {

    private static final Logger log = LoggerFactory.getLogger(ReadOnlyAspect.class);

    /**
     * 拦截方法级 @ReadOnly。
     *
     * @param joinPoint 被拦截的查询方法
     * @return 方法返回值
     * @throws Throwable 方法本身抛出的异常原样向上抛
     */
    @Around("@annotation(com.neuedu.pmf.annotation.ReadOnly)")
    public Object aroundMethod(ProceedingJoinPoint joinPoint) throws Throwable {
        return executeWithReadOnlyContext(joinPoint);
    }

    /**
     * 拦截类级 @ReadOnly（标注在整个 Service 实现类上时，该类所有方法都按只读查询处理）。
     *
     * @param joinPoint 被拦截的查询方法
     * @return 方法返回值
     * @throws Throwable 方法本身抛出的异常原样向上抛
     */
    @Around("@within(com.neuedu.pmf.annotation.ReadOnly)")
    public Object aroundClass(ProceedingJoinPoint joinPoint) throws Throwable {
        return executeWithReadOnlyContext(joinPoint);
    }

    /**
     * 设置只读上下文并执行目标方法，finally 中恢复旧值（支持嵌套、异常也恢复）。
     *
     * @param joinPoint 被拦截的方法
     * @return 方法返回值
     * @throws Throwable 方法本身抛出的异常
     */
    private Object executeWithReadOnlyContext(ProceedingJoinPoint joinPoint) throws Throwable {
        // 先保存旧值：如果外层已经是只读（嵌套调用），结束后要恢复成 true，不能直接清空
        Boolean previous = DataSourceContext.get();
        DataSourceContext.set(true);
        if (log.isDebugEnabled()) {
            log.debug("[读写分离] 进入只读方法：{}，当前线程标记为只读（SQL 路由到从库，未配置从库时回落主库）",
                    joinPoint.getSignature().toShortString());
        }
        try {
            return joinPoint.proceed();
        } finally {
            // 正常返回和抛异常都要恢复：旧值为 null 说明外层没有标记，直接清除，避免线程池复用时状态串扰
            if (previous == null) {
                DataSourceContext.clear();
            } else {
                DataSourceContext.set(previous);
            }
            if (log.isDebugEnabled()) {
                log.debug("[读写分离] 退出只读方法：{}，恢复线程只读标记为：{}",
                        joinPoint.getSignature().toShortString(), DataSourceContext.isReadOnly());
            }
        }
    }
}
