package com.neuedu.pmf.annotation;

import java.lang.annotation.Documented;
import java.lang.annotation.ElementType;
import java.lang.annotation.Retention;
import java.lang.annotation.RetentionPolicy;
import java.lang.annotation.Target;

/**
 * 角色权限校验注解（课程 4.18 安全整改）
 *
 * 用法：标注在 Controller 方法或类上，由 RoleInterceptor 在进入 Controller 前做角色校验。
 * 示例：@RequireRole("主管")
 *
 * 说明：
 *   1. 当前项目角色即用户表中的 position（职位）字段，按“包含”关系匹配：
 *      例如 position="仓储主管" 可以匹配 @RequireRole("主管")；
 *   2. 可以在方法上标注，也可以标注在整个 Controller 类上（方法注解优先）；
 *   3. 校验不通过时由拦截器直接返回 {code:403, msg:"..."} JSON。
 */
@Target({ElementType.METHOD, ElementType.TYPE})
@Retention(RetentionPolicy.RUNTIME)
@Documented
public @interface RequireRole {

    /**
     * 允许访问的角色名称（对应 user.position 字段内容）
     * 多个角色用英文逗号分隔，满足其一即可（例如 "主管,管理员"）
     */
    String value();
}
