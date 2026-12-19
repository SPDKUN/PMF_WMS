import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import { compression } from 'vite-plugin-compression2'
import path from 'path'

export default defineConfig({
  plugins: [
    vue(),
    // 第 3 周 4.11 构建压缩：对 >= 1KB 的文本资源同时产出 .gz 与 .br 预压缩文件，
    // Nginx 已开启 gzip_static，会优先直接返回 .gz（省去运行时压缩 CPU；.br 供支持 brotli 的环境使用）
    compression({
      algorithms: ['gzip', 'brotliCompress'],
      threshold: 1024
    })
  ],
  resolve: {
    alias: {
      '@': path.resolve(__dirname, './src')
    }
  },
  // http:localhost:8080/api/login ==> http://localhost:8088/login
  // 浏览器不能直接访问后端的域名，这样配置后浏览器认为访问的是同一个域名的数据，解决跨域问题
  server : {
    port: 8080,
    open: true,
    proxy:{
    '/api': {
        target: 'http://localhost:8088', // 后端接口地址
        changeOrigin: true, // 开启跨域
        rewrite: (path) => path.replace(/^\/api/, '') // 重写路径
      }      
    }
  },
  build: {
    // 第 3 周 4.11 拆包：把体积大、更新频率低的第三方库拆成独立 chunk，
    // 避免全部打进主包导致首屏 JS 过大；同时文件名带 hash，利于浏览器长期缓存。
    rollupOptions: {
      output: {
        manualChunks(id) {
          if (!id.includes('node_modules')) return
          // 统一为 POSIX 路径，兼容 Windows 开发环境
          const filePath = id.replace(/\\/g, '/')
          // 仅拆分 JS 模块；CSS 交给 Vite 按入口/异步页面自行拆分，
          // 避免把 main.js 里全局引入的 element-plus 样式绑进 element-plus JS chunk，导致首屏提前加载整包 JS
          if (/\.css(\?|$)/.test(filePath)) return
          // ECharts 体积最大且仅图表页/大屏使用，单独成包，按需加载
          if (filePath.includes('/node_modules/echarts/') || filePath.includes('/node_modules/zrender/')) {
            return 'echarts'
          }
          // Vue 运行时、编译器辅助模块与路由。
          // 注意：Vite 8 底层使用 Rolldown，manualChunks 分组会递归并入被捕获模块的依赖，并按分组名顺序处理；
          // 若此处命名为 vue（排在 element-plus 之后），Vue 运行时会被并入 element-plus 包。
          // 命名为 @vue 可让 Vue 运行时/路由独立成包，element-plus 包只保留 UI 库及其自身依赖。
          if (
            filePath.includes('/node_modules/vue/') ||
            filePath.includes('/node_modules/@vue/') ||
            filePath.includes('/node_modules/vue-router/')
          ) {
            return '@vue'
          }
          // Element Plus 及其图标库（组件、消息提示、表格等）
          if (filePath.includes('/node_modules/element-plus/') || filePath.includes('/node_modules/@element-plus/')) {
            return 'element-plus'
          }
          // 其余第三方依赖（axios、dayjs、js-cookie 等）归入 vendor
          return 'vendor'
        }
      }
    }
  }
})
