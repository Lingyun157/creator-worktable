/** 通用工具函数 */

/** 防抖 */
export function debounce<T extends (...args: never[]) => void>(fn: T, wait = 300) {
  let timer: ReturnType<typeof setTimeout> | null = null
  const wrapped = (...args: Parameters<T>) => {
    if (timer) clearTimeout(timer)
    timer = setTimeout(() => fn(...args), wait)
  }
  wrapped.cancel = () => {
    if (timer) clearTimeout(timer)
    timer = null
  }
  return wrapped
}

/** 滑动窗口限流：并发上限控制 */
export async function mapLimit<T, R>(
  items: T[],
  limit: number,
  worker: (item: T, index: number) => Promise<R>,
): Promise<R[]> {
  // cursor 是所有 runner 共享的游标：每个 worker 领走一个下标再 await，
  // 因此同时最多只有 limit 个任务在飞；结果按原下标写回，顺序与入参一致。
  const results: R[] = new Array(items.length)
  let cursor = 0
  const runners = Array.from({ length: Math.min(limit, items.length) }, async () => {
    while (cursor < items.length) {
      const index = cursor++
      results[index] = await worker(items[index], index)
    }
  })
  await Promise.all(runners)
  return results
}

/** 生成幂等键，避免重复点击产生重复任务 */
export function makeIdempotencyKey(prefix = 'wt'): string {
  const rand = Math.random().toString(16).slice(2, 10)
  return `${prefix}-${Date.now().toString(36)}-${rand}`
}

/** 从多行文本中提取链接（去重、去空行） */
export function extractUrls(text: string): string[] {
  const matches = text.match(/https?:\/\/[^\s"'<>）)，,、]+/g) ?? []
  const cleaned = matches.map((u) => u.replace(/[.,;:]+$/, ''))
  return Array.from(new Set(cleaned.filter((u) => u.length >= 8)))
}

/** 解析时间文本为秒：支持 "01:23" / "1:02:03" / "83.5" / "83s" */
export function parseTimeToSeconds(input: string | number | null | undefined): number | null {
  if (input === null || input === undefined || input === '') return null
  if (typeof input === 'number') return Number.isNaN(input) ? null : input
  const text = String(input).trim().replace(/s$/i, '')
  if (/^\d+(\.\d+)?$/.test(text)) return Number(text)
  const parts = text.split(':').map((p) => p.trim())
  if (parts.length < 2 || parts.length > 3) return null
  const nums = parts.map((p) => Number(p))
  if (nums.some((n) => Number.isNaN(n) || n < 0)) return null
  return parts.length === 3
    ? nums[0] * 3600 + nums[1] * 60 + nums[2]
    : nums[0] * 60 + nums[1]
}

/** 生成唯一本地 id（用于列表 key、临时项） */
let uidSeq = 0
export function uid(prefix = 'u'): string {
  uidSeq += 1
  return `${prefix}_${Date.now().toString(36)}_${uidSeq}`
}

/**
 * 从拖拽事件中尝试解析本地绝对路径。
 * 浏览器安全限制下多数情况拿不到路径，返回空串由调用方降级处理。
 */
export function resolveDroppedPath(e: DragEvent): string {
  const uriList = e.dataTransfer?.getData('text/uri-list') || ''
  const plainText = e.dataTransfer?.getData('text') || ''

  for (const line of [uriList, plainText]) {
    for (const raw of line.split(/\r?\n/)) {
      const s = raw.trim()
      if (!s) continue
      if (s.startsWith('file:///')) {
        return decodeURIComponent(s.slice(8)).replace(/\//g, '\\')
      }
      if (s.startsWith('file://')) {
        return decodeURIComponent(s.slice(7)).replace(/\//g, '\\')
      }
      if (/^[a-zA-Z]:[\\/]/.test(s) || s.startsWith('\\\\')) {
        return s
      }
    }
  }
  return ''
}
