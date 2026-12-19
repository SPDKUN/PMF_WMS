<template>
  <!-- 通用 ECharts 容器：负责初始化、配置更新、尺寸自适应与销毁，页面只需传入 option / height -->
  <div ref="chartRef" class="base-chart" :style="{ height: chartHeight }"></div>
</template>

<script setup>
/**
 * BaseChart：ECharts 复用组件（课程第 7 周：实时数据大屏）
 *
 * 职责：
 * 1. echarts.init 初始化图表，并在组件销毁时 dispose，避免内存泄漏；
 * 2. 深度 watch option，数据变化时平滑刷新（首次/series 数量变化时全量替换，常规刷新合并更新）；
 * 3. ResizeObserver 监听容器尺寸变化并 resize，同时保留 window.resize 兜底；
 * 4. props：option（ECharts 配置对象）、height（数字按 px 处理，字符串原样透传）。
 *
 * 说明：按需求直接使用完整包 `import * as echarts from 'echarts'`，避免按需引入漏掉 geo / effectScatter 等组件。
 */
import { ref, computed, watch, onMounted, onBeforeUnmount, nextTick } from 'vue'
import * as echarts from 'echarts'

const props = defineProps({
  // ECharts 配置对象（页面用 computed 生成，每次数据刷新会得到新对象）
  option: {
    type: Object,
    default: () => ({}),
  },
  // 图表高度：数字按 px 处理，字符串原样透传（如 '314px'、'100%'）
  height: {
    type: [String, Number],
    default: '100%',
  },
})

const chartRef = ref(null)
let chartInstance = null
let resizeObserver = null
let resizeFrame = 0
let appliedSeriesCount = -1
let disposed = false

// 统一把 height 转成合法 CSS 值
const chartHeight = computed(() => {
  if (typeof props.height === 'number') return `${props.height}px`
  return props.height || '100%'
})

// 当前 option 的 series 数量：数量变化时需要全量替换，避免旧系列残留
function getSeriesCount(option) {
  return option && Array.isArray(option.series) ? option.series.length : 0
}

// 应用配置：首次（或 series 数量变化）全量替换；常规实时刷新走合并更新，动画平滑不闪烁
function applyOption() {
  if (!chartInstance || disposed) return
  const option = props.option
  if (!option || typeof option !== 'object') return
  const seriesCount = getSeriesCount(option)
  const needReplace = appliedSeriesCount === -1 || seriesCount !== appliedSeriesCount
  try {
    chartInstance.setOption(option, { notMerge: needReplace, lazyUpdate: false })
    appliedSeriesCount = seriesCount
  } catch (error) {
    // 单个图表配置异常不应影响其它图表；仅输出错误便于排查
    console.error('[BaseChart] setOption 失败：', error)
  }
}

// 尺寸自适应（requestAnimationFrame 合并多次触发）
function doResize() {
  resizeFrame = 0
  if (chartInstance && !disposed) {
    chartInstance.resize()
  }
}

function scheduleResize() {
  if (disposed || resizeFrame) return
  resizeFrame = requestAnimationFrame(doResize)
}

onMounted(() => {
  if (!chartRef.value) return
  chartInstance = echarts.init(chartRef.value)
  applyOption()
  if (typeof ResizeObserver !== 'undefined') {
    resizeObserver = new ResizeObserver(scheduleResize)
    resizeObserver.observe(chartRef.value)
  }
  // 兜底：少数环境 ResizeObserver 不可用或父级缩放时仍能跟随窗口变化
  window.addEventListener('resize', scheduleResize)
})

// 深度监听配置变化（大屏数据每 3 秒刷新，配置由 computed 整体生成）
watch(
  () => props.option,
  () => {
    applyOption()
  },
  { deep: true }
)

// 高度 prop 变化后，等待布局更新再 resize
watch(chartHeight, () => {
  nextTick(scheduleResize)
})

onBeforeUnmount(() => {
  disposed = true
  if (resizeFrame) {
    cancelAnimationFrame(resizeFrame)
    resizeFrame = 0
  }
  if (resizeObserver) {
    resizeObserver.disconnect()
    resizeObserver = null
  }
  window.removeEventListener('resize', scheduleResize)
  if (chartInstance) {
    chartInstance.dispose()
    chartInstance = null
  }
})

// 暴露方法：父组件在特殊场景（如容器显隐切换）可手动触发 resize 或获取实例
defineExpose({
  resize: scheduleResize,
  getInstance: () => chartInstance,
})
</script>

<style scoped>
.base-chart {
  width: 100%;
  min-width: 0;
  min-height: 0;
}
</style>
