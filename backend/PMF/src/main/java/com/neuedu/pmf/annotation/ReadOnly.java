package com.neuedu.pmf.annotation;

import java.lang.annotation.Documented;
import java.lang.annotation.ElementType;
import java.lang.annotation.Retention;
import java.lang.annotation.RetentionPolicy;
import java.lang.annotation.Target;

/**
 * 只读查询注解（实训 4-3 第 2 周：MySQL 读写分离 / 课程 4.6）
 *
 * <p>用法：标注在 Service 实现类的“纯查询”方法上（也可以标注在类上，表示该类所有方法都是只读查询），
 * 由 {@link com.neuedu.pmf.aop.ReadOnlyAspect} 在方法执行期间把当前线程标记为“只读”，
 * 动态数据源 {@link com.neuedu.pmf.config.DataSourceConfig.RoutingDataSource} 据此把 SQL 路由到从库；
 * 没有该注解的方法一律走主库（写库），避免主从延迟导致“刚写就查不到”。</p>
 *
 * <p>注意：本注解只影响“去哪个数据源执行”，不改变任何业务逻辑，也不参与事务控制；
 * 被标注的方法必须是纯查询（SELECT），不能在里面写库，否则会命中只读的从库而报错。</p>
 */
@Target({ElementType.METHOD, ElementType.TYPE})
@Retention(RetentionPolicy.RUNTIME)
@Documented
public @interface ReadOnly {
}
