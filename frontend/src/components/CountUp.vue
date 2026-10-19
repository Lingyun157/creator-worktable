<script setup lang="ts">
/**
 * 数字滚动（CountUp）：进入页面时从 0（或旧值）缓动到目标值
 * easeOutQuart + rAF，尊重「减少动态效果」偏好（直接落最终值）
 */
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { prefersReducedMotion } from '@/composables/useMotion'

const props = withDefaults(
  defineProps<{
    value: number
    /** 数字格式化函数，如 formatNumber / formatBytesLong */
    format?: (n: number) => string
    duration?: number
  }>(),
  { duration: 950 },
)

const current = ref(0)
let frame = 0

const display = computed(() =>
  props.format ? props.format(current.value) : Math.round(current.value).toLocaleString('zh-CN'),
)

/** easeOutQuart：起步迅捷、尾段悠长，Apple 数字动效同款体感 */
const ease = (t: number) => 1 - Math.pow(1 - t, 4)

function animate(from: number, to: number) {
  if (frame) cancelAnimationFrame(frame)
  if (prefersReducedMotion() || from === to) {
    current.value = to
    return
  }
  const t0 = performance.now()
  const step = (now: number) => {
    const t = Math.min(1, (now - t0) / props.duration)
    current.value = from + (to - from) * ease(t)
    if (t < 1) frame = requestAnimationFrame(step)
    else frame = 0
  }
  frame = requestAnimationFrame(step)
}

watch(
  () => props.value,
  (v, old = 0) => animate(current.value, v ?? old),
)

onMounted(() => animate(0, props.value))
onUnmounted(() => {
  if (frame) cancelAnimationFrame(frame)
})
</script>

<template>
  <span class="count-up">{{ display }}</span>
</template>
