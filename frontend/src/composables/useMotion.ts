/**
 * 动效引擎 —— Apple 级运动质感
 *
 * 能力矩阵：
 * - prefersReducedMotion：尊重系统「减少动态效果」偏好，一键降级全部动效
 * - v-reveal / v-reveal-group：IntersectionObserver 滚动揭示，支持错峰（stagger）
 * - replayReveal：列表数据变化时重播错峰入场（无过渡收回 → 带延迟释放）
 * - v-tilt：3D 卡片倾斜（只写 CSS 变量，不抢元素的 transform）
 * - v-magnetic：CTA 磁吸（指针靠近时朝光标方向轻微位移）
 * - useDockScroll：滚动进度 + 指挥坞收缩状态（rAF 合帧）
 * - usePointerParallax：全局指针视差（氛围光斑跟随）
 */
import {
  onBeforeUnmount,
  onMounted,
  ref,
  type ObjectDirective,
  type Ref,
} from 'vue'

/* ================= 减少动态效果 ================= */

const motionQuery =
  typeof window !== 'undefined' ? window.matchMedia('(prefers-reduced-motion: reduce)') : null

export function prefersReducedMotion(): boolean {
  return motionQuery?.matches ?? false
}

/* ================= 滚动揭示 ================= */

let revealObserver: IntersectionObserver | null = null

function getRevealObserver(): IntersectionObserver {
  if (revealObserver) return revealObserver
  revealObserver = new IntersectionObserver(
    (entries) => {
      for (const entry of entries) {
        if (entry.isIntersecting) {
          entry.target.classList.add('is-in')
          revealObserver?.unobserve(entry.target)
        }
      }
    },
    { root: null, rootMargin: '0px 0px -6% 0px', threshold: 0.06 },
  )
  return revealObserver
}

interface RevealOptions {
  /** 延迟毫秒 */
  delay?: number
}

export const revealDirective: ObjectDirective<HTMLElement, RevealOptions> = {
  mounted(el, binding) {
    if (prefersReducedMotion()) {
      el.classList.add('is-in')
      return
    }
    const opts = binding.value ?? {}
    if (opts.delay) el.style.setProperty('--reveal-delay', `${opts.delay}ms`)
    getRevealObserver().observe(el)
  },
  unmounted(el) {
    revealObserver?.unobserve(el)
  },
}

/**
 * 容器指令：为子级 .wt-reveal 自动分配错峰延迟，并代为注册滚动观察。
 * 这样凡是包在 v-reveal-group 内的元素无需逐个加 v-reveal 也能被揭示，
 * 避免「只加了类、漏加指令 → 永久隐藏」的隐患。
 */
export const revealGroupDirective: ObjectDirective<
  HTMLElement,
  { step?: number; max?: number }
> = {
  mounted(el, binding) {
    const step = binding.value?.step ?? 55
    const max = binding.value?.max ?? 10
    const children = Array.from(el.querySelectorAll<HTMLElement>('.wt-reveal'))
    if (prefersReducedMotion()) {
      children.forEach((child) => child.classList.add('is-in'))
      return
    }
    children.forEach((child, i) => {
      child.style.setProperty('--reveal-delay', `${Math.min(i, max) * step}ms`)
      getRevealObserver().observe(child)
    })
  },
  unmounted(el) {
    if (!revealObserver) return
    const children = Array.from(el.querySelectorAll<HTMLElement>('.wt-reveal'))
    children.forEach((child) => revealObserver?.unobserve(child))
  },
}

/**
 * 列表数据变化时重播错峰入场：
 * 先以「无过渡」瞬间收回隐藏态并强制回流，再在下一帧带延迟释放，
 * 避免出现「先淡出再淡入」的闪烁。
 */
export function replayReveal(
  container: HTMLElement,
  opts: { step?: number; max?: number } = {},
): void {
  const step = opts.step ?? 45
  const max = opts.max ?? 11
  const items = Array.from(container.querySelectorAll<HTMLElement>('.wt-reveal'))
  if (!items.length) return
  items.forEach((el, i) => {
    el.style.transition = 'none'
    el.classList.remove('is-in')
    el.style.setProperty('--reveal-delay', `${Math.min(i, max) * step}ms`)
  })
  void items[0].offsetWidth // 强制回流，锁定隐藏起点
  requestAnimationFrame(() => {
    items.forEach((el) => {
      el.style.transition = ''
      el.classList.add('is-in')
    })
  })
}

/* ================= 3D 倾斜 ================= */

interface TiltOptions {
  /** 最大倾斜角（deg） */
  max?: number
  /** 是否启用指针高光 */
  glare?: boolean
}

const tiltCleanups = new WeakMap<HTMLElement, () => void>()

export const tiltDirective: ObjectDirective<HTMLElement, TiltOptions> = {
  mounted(el, binding) {
    if (prefersReducedMotion()) return
    const max = binding.value?.max ?? 3.5
    const glare = binding.value?.glare ?? true
    let frame = 0

    const onMove = (e: PointerEvent) => {
      if (e.pointerType === 'touch' || frame) return
      frame = requestAnimationFrame(() => {
        frame = 0
        const rect = el.getBoundingClientRect()
        const px = (e.clientX - rect.left) / rect.width
        const py = (e.clientY - rect.top) / rect.height
        el.style.setProperty('--ry', `${((px - 0.5) * 2 * max).toFixed(2)}deg`)
        el.style.setProperty('--rx', `${((0.5 - py) * 2 * max).toFixed(2)}deg`)
        if (glare) {
          el.style.setProperty('--gx', `${(px * 100).toFixed(1)}%`)
          el.style.setProperty('--gy', `${(py * 100).toFixed(1)}%`)
          el.style.setProperty('--glow', '1')
        }
      })
    }

    const onLeave = () => {
      el.style.setProperty('--rx', '0deg')
      el.style.setProperty('--ry', '0deg')
      el.style.setProperty('--glow', '0')
    }

    el.addEventListener('pointermove', onMove)
    el.addEventListener('pointerleave', onLeave)
    tiltCleanups.set(el, () => {
      el.removeEventListener('pointermove', onMove)
      el.removeEventListener('pointerleave', onLeave)
      if (frame) cancelAnimationFrame(frame)
    })
  },
  unmounted(el) {
    tiltCleanups.get(el)?.()
    tiltCleanups.delete(el)
  },
}

/* ================= 磁吸 ================= */

interface MagneticOptions {
  /** 位移强度（0 ~ 0.5） */
  strength?: number
}

const magneticCleanups = new WeakMap<HTMLElement, () => void>()

export const magneticDirective: ObjectDirective<HTMLElement, MagneticOptions> = {
  mounted(el, binding) {
    if (prefersReducedMotion()) return
    const strength = binding.value?.strength ?? 0.2
    let frame = 0

    const onMove = (e: PointerEvent) => {
      if (e.pointerType === 'touch' || frame) return
      frame = requestAnimationFrame(() => {
        frame = 0
        const rect = el.getBoundingClientRect()
        const dx = (e.clientX - (rect.left + rect.width / 2)) * strength
        const dy = (e.clientY - (rect.top + rect.height / 2)) * strength
        el.style.setProperty('--mx', `${dx.toFixed(1)}px`)
        el.style.setProperty('--my', `${dy.toFixed(1)}px`)
      })
    }

    const onLeave = () => {
      el.style.setProperty('--mx', '0px')
      el.style.setProperty('--my', '0px')
    }

    el.addEventListener('pointermove', onMove)
    el.addEventListener('pointerleave', onLeave)
    magneticCleanups.set(el, () => {
      el.removeEventListener('pointermove', onMove)
      el.removeEventListener('pointerleave', onLeave)
      if (frame) cancelAnimationFrame(frame)
    })
  },
  unmounted(el) {
    magneticCleanups.get(el)?.()
    magneticCleanups.delete(el)
  },
}

/* ================= 滚动状态（指挥坞） ================= */

export function useDockScroll(scroller: Ref<HTMLElement | undefined>) {
  const progress = ref(0)
  const condensed = ref(false)
  let frame = 0

  const onScroll = () => {
    if (frame) return
    frame = requestAnimationFrame(() => {
      frame = 0
      const el = scroller.value
      if (!el) return
      const max = el.scrollHeight - el.clientHeight
      progress.value = max > 0 ? Math.min(1, el.scrollTop / max) : 0
      condensed.value = el.scrollTop > 8
    })
  }

  onMounted(() => {
    scroller.value?.addEventListener('scroll', onScroll, { passive: true })
    onScroll()
  })

  onBeforeUnmount(() => {
    scroller.value?.removeEventListener('scroll', onScroll)
    if (frame) cancelAnimationFrame(frame)
  })

  return { progress, condensed }
}

/* ================= 指针视差（氛围光斑） ================= */

export function usePointerParallax(): void {
  if (prefersReducedMotion()) return
  let frame = 0

  const onMove = (e: PointerEvent) => {
    if (frame) return
    frame = requestAnimationFrame(() => {
      frame = 0
      const px = (e.clientX / window.innerWidth - 0.5) * 2
      const py = (e.clientY / window.innerHeight - 0.5) * 2
      document.documentElement.style.setProperty('--px', px.toFixed(3))
      document.documentElement.style.setProperty('--py', py.toFixed(3))
    })
  }

  onMounted(() => window.addEventListener('pointermove', onMove, { passive: true }))
  onBeforeUnmount(() => {
    window.removeEventListener('pointermove', onMove)
    if (frame) cancelAnimationFrame(frame)
  })
}
