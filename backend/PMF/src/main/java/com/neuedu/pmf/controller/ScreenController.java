package com.neuedu.pmf.controller;

import com.neuedu.pmf.common.ResultData;
import com.neuedu.pmf.service.ScreenService;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

/**
 * 实时数据大屏接口（实训 4-3 第 3 周：课程 4.9）
 *
 * <p>说明：{@code /dashboard/screen} 是<b>公开只读</b>接口，已加入 JwtAuthenticationFilter 白名单，
 * 大屏展示端无需登录即可加载数据（现场演示大屏免登录展示）。该接口只做聚合查询、不接受任何写操作，
 * 不返回敏感信息（仅仓库/货物/任务/日志的展示字段），因此把免登录范围精确收敛在这一个路径上。</p>
 *
 * <p>与 WebSocket 的关系：大屏首屏先用本接口拉一次全量快照，随后由 {@code /ws/dashboard}
 * 每 3 秒推送同一结构的数据快照刷新（前端按需增量更新图表）；WebSocket 断线时前端降级为轮询本接口。</p>
 */
@RestController
@RequestMapping("/dashboard")
public class ScreenController {

    @Autowired
    private ScreenService screenService;

    /**
     * 获取大屏聚合数据（公开只读，免登录）。
     *
     * @return 统一返回结构 ResultData，data 为大屏 8 块数据（结构见 ScreenService 注释）
     */
    @GetMapping("/screen")
    public ResultData screen() {
        return ResultData.success(screenService.getScreenData());
    }
}
