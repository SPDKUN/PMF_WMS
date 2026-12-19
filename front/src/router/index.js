import { createRouter, createWebHashHistory } from 'vue-router'

// 第 3 周（课程 4-3 第 7 周）路由调整：
// 1. 所有页面组件（以及 MainLayout）统一改为路由懒加载 () => import(...)，首屏只加载当前路由所需代码；
// 2. 顶层新增 /screen 实时数据大屏路由（与 /login、/regist 同级）：
//    - 不放进 MainLayout children，因此没有侧边栏/顶栏，独立全屏展示；
//    - 不设置 requiresAuth，免登录即可访问（大屏数据接口 /dashboard/screen 与 /ws/** 后端已放行）；
//    - 路由使用 hash 模式，访问地址为 /#/screen；
// 3. 其余路由的 path / name / meta / redirect 均保持原有含义不变（redirect 仍为字符串 '/login' 与命名路由对象）。

const routes = [
  {
    path: '/login',
    name: 'Login',
    component: () => import('@/pages/login/index.vue')
  },
  {
    path: '/regist',
    name: 'Regist',
    component: () => import('@/pages/regist/index.vue')
  },
  {
    // 实时数据大屏：独立全屏，不套 MainLayout，免登录（公开只读数据）
    path: '/screen',
    name: 'Screen',
    component: () => import('@/pages/screen/index.vue')
  },
  {
    path: '/',
    component: () => import('@/layouts/MainLayout.vue'),
    redirect: '/login',
    children: [
      {
        path: 'home',
        name: 'Home',
        component: () => import('@/pages/home/index.vue'),
        meta: { requiresAuth: true }
      },
      {
        path: 'manage',
        name: 'Manage',
        component: () => import('@/pages/manage/index.vue'),
        meta: { requiresAuth: true, requirePosition: '主管' }//主管才能访问
      },
      {
        path: 'dashboard',
        name: 'Dashboard',
        component: () => import('@/pages/dashboard/index.vue'),
        meta: { requiresAuth: true }
      },
      {
        path: 'query',
        name: 'Query',
        component: () => import('@/pages/query/index.vue'),
        meta: { requiresAuth: true }
      },
      {
        path: 'tasks',
        name: 'Tasks',
        component: () => import('@/pages/tasks/index.vue'),
        meta: { requiresAuth: true }
      },
      {
        path: 'ai',
        name: 'AiChat',
        component: () => import('@/pages/ai/index.vue'),
        meta: { requiresAuth: true }
      },
      {
        // 旧的独立 Agent 入口：统一收口到 AI 助手 Agent 模式
        path: 'agent',
        redirect: { name: 'AiChat', query: { mode: 'agent' } }
      },
      {
        path: 'knowledge',
        name: 'Knowledge',
        component: () => import('@/pages/knowledge/index.vue'),
        meta: { requiresAuth: true }
      },
      {
        // AI 能力中心：指标 / 服务状态 / 图表 / 演示模式，懒加载
        path: 'ai-center',
        name: 'AiCenter',
        component: () => import('@/pages/ai-center/index.vue'),
        meta: { requiresAuth: true }
      },
      {
        path: 'profile',
        name: 'Profile',
        component: () => import('@/pages/profile/index.vue'),
        meta: { requiresAuth: true }
      }
    ]
  }
]

const router = createRouter({
  history: createWebHashHistory(),
  routes
})

router.beforeEach((to, from, next) => {
  const token = localStorage.getItem('token')//检查有没有令牌
  if (to.matched.some(record => record.meta.requiresAuth)) {
    if (!token) {
      next({ name: 'Login' })//没令牌就跳转到登录页面
      return
    }
    const requirePosition = to.meta.requirePosition
    if (requirePosition) {
      const stored = localStorage.getItem('userInfo')
      if (stored) {
        try {
          const user = JSON.parse(stored)
          if (user.position !== requirePosition) {
            next({ name: 'Home' })//不是主管，跳转至主页
            return
          }
        } catch (e) { /* ignore */ }
      }
    }
    next()
  } else {
    next()
  }
})

export default router
