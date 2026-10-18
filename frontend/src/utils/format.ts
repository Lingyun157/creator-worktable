/**
 * 格式化工具（API.md 1.5：时长秒 / 体积字节 / ISO 8601 本地时间）
 */

const SIZE_UNITS = ['B', 'KB', 'MB', 'GB', 'TB', 'PB']

/** 字节格式化：1536 → "1.5 KB" */
export function formatBytes(bytes: number | null | undefined, digits = 1): string {
  if (bytes === null || bytes === undefined || Number.isNaN(bytes)) return '—'
  if (bytes === 0) return '0 B'
  const negative = bytes < 0
  let value = Math.abs(bytes)
  let unit = 0
  while (value >= 1024 && unit < SIZE_UNITS.length - 1) {
    value /= 1024
    unit += 1
  }
  const fixed = unit === 0 ? String(Math.round(value)) : value.toFixed(digits)
  return `${negative ? '-' : ''}${fixed} ${SIZE_UNITS[unit]}`
}

/** 精确到 2 位小数的体积（用于卡片副标题） */
export function formatBytesLong(bytes: number | null | undefined): string {
  return formatBytes(bytes, 2)
}

/**
 * 时长格式化：183.5 → "03:03"，3661 → "01:01:01"，非法值 → "—"
 */
export function formatDuration(seconds: number | null | undefined): string {
  if (seconds === null || seconds === undefined || Number.isNaN(seconds) || seconds < 0) {
    return '—'
  }
  const total = Math.floor(seconds)
  const h = Math.floor(total / 3600)
  const m = Math.floor((total % 3600) / 60)
  const s = total % 60
  const pad = (n: number) => String(n).padStart(2, '0')
  return h > 0 ? `${pad(h)}:${pad(m)}:${pad(s)}` : `${pad(m)}:${pad(s)}`
}

/** 长中文时长：3661 → "1 小时 1 分"，用于统计卡片 */
export function formatDurationText(seconds: number | null | undefined): string {
  if (!seconds || seconds <= 0) return '0 分钟'
  const total = Math.floor(seconds)
  const h = Math.floor(total / 3600)
  const m = Math.floor((total % 3600) / 60)
  const s = total % 60
  if (h > 0) return `${h} 小时 ${m} 分`
  if (m > 0) return `${m} 分 ${s} 秒`
  return `${s} 秒`
}

/** 剩余时间格式化：12.6 → "约 13 秒" */
export function formatEta(seconds: number | null | undefined): string {
  if (seconds === null || seconds === undefined || Number.isNaN(seconds) || seconds < 0) return '—'
  if (seconds < 60) return `约 ${Math.ceil(seconds)} 秒`
  const m = Math.floor(seconds / 60)
  const s = Math.round(seconds % 60)
  if (m < 60) return `约 ${m} 分 ${s} 秒`
  return `约 ${Math.floor(m / 60)} 小时 ${m % 60} 分`
}

/** 速度格式化：3145728 → "3.0 MB/s" */
export function formatSpeed(bytesPerSecond: number | null | undefined): string {
  if (bytesPerSecond === null || bytesPerSecond === undefined || bytesPerSecond <= 0) return '—'
  return `${formatBytes(bytesPerSecond, 1)}/s`
}

function toDate(value: string | number | Date | null | undefined): Date | null {
  if (value === null || value === undefined || value === '') return null
  if (value instanceof Date) return value
  // 后端返回 ISO 8601 本地时间（无时区后缀），直接 new Date 在部分浏览器会被当 UTC
  if (typeof value === 'string' && /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?$/.test(value)) {
    return new Date(value.replace('T', ' ').replace(/-/g, '/'))
  }
  const d = new Date(value)
  return Number.isNaN(d.getTime()) ? null : d
}

const pad2 = (n: number) => String(n).padStart(2, '0')

/** 日期：YYYY-MM-DD */
export function formatDate(value: string | number | Date | null | undefined): string {
  const d = toDate(value)
  if (!d) return '—'
  return `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())}`
}

/** 日期时间：YYYY-MM-DD HH:mm:ss */
export function formatDateTime(value: string | number | Date | null | undefined): string {
  const d = toDate(value)
  if (!d) return '—'
  return `${formatDate(d)} ${pad2(d.getHours())}:${pad2(d.getMinutes())}:${pad2(d.getSeconds())}`
}

/** 短日期时间：MM-DD HH:mm */
export function formatShortDateTime(value: string | number | Date | null | undefined): string {
  const d = toDate(value)
  if (!d) return '—'
  return `${pad2(d.getMonth() + 1)}-${pad2(d.getDate())} ${pad2(d.getHours())}:${pad2(d.getMinutes())}`
}

/** 相对时间：刚刚 / 5 分钟前 / 3 天前 */
export function formatRelativeTime(value: string | number | Date | null | undefined): string {
  const d = toDate(value)
  if (!d) return '—'
  const diff = Date.now() - d.getTime()
  if (diff < 0) return '刚刚'
  const sec = Math.floor(diff / 1000)
  if (sec < 60) return '刚刚'
  const min = Math.floor(sec / 60)
  if (min < 60) return `${min} 分钟前`
  const hour = Math.floor(min / 60)
  if (hour < 24) return `${hour} 小时前`
  const day = Math.floor(hour / 24)
  if (day < 30) return `${day} 天前`
  return formatDate(d)
}

/** 计算耗时：起止时间 → "47.2s" / "2m18s" */
export function formatCostTime(
  start: string | null | undefined,
  end: string | null | undefined,
): string {
  const s = toDate(start)
  const e = toDate(end)
  if (!s || !e) return '—'
  const seconds = (e.getTime() - s.getTime()) / 1000
  if (seconds < 0) return '—'
  if (seconds < 60) return `${seconds.toFixed(1)}s`
  const m = Math.floor(seconds / 60)
  return `${m}m${Math.round(seconds % 60)}s`
}

/**
 * 文件名脱敏：保留首尾少量字符，中间以 * 替代
 * "3分钟看懂量子纠缠-科普小王-1080P.mp4" → "3分钟看***1080P.mp4"
 */
export function maskFileName(name: string | null | undefined, head = 5, tail = 8): string {
  if (!name) return '—'
  const dot = name.lastIndexOf('.')
  const base = dot > 0 ? name.slice(0, dot) : name
  const ext = dot > 0 ? name.slice(dot) : ''
  if (base.length <= head + tail) return name
  return `${base.slice(0, head)}***${base.slice(-tail)}${ext}`
}

/** 路径脱敏：仅保留盘符与最后两级目录 */
export function maskPath(path: string | null | undefined): string {
  if (!path) return '—'
  const normalized = path.replace(/\//g, '\\')
  const parts = normalized.split('\\').filter(Boolean)
  if (parts.length <= 3) return normalized
  return `${parts[0]}\\…\\${parts.slice(-2).join('\\')}`
}

/** 百分比显示：91.83 → "91.8%" */
export function formatPercent(value: number | null | undefined, digits = 1): string {
  if (value === null || value === undefined || Number.isNaN(value)) return '—'
  return `${value.toFixed(digits)}%`
}

/** 数字千分位：1024 → "1,024" */
export function formatNumber(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) return '—'
  return value.toLocaleString('zh-CN')
}

/** 分辨率：1920 + 1080 → "1920×1080" */
export function formatResolution(
  width: number | null | undefined,
  height: number | null | undefined,
): string {
  if (!width || !height) return '—'
  return `${width}×${height}`
}

/** 依据宽高给出常用档位名 */
export function resolutionLabel(height: number | null | undefined): string {
  if (!height) return '—'
  if (height >= 2160) return '4K'
  if (height >= 1440) return '2K'
  if (height >= 1080) return '1080P'
  if (height >= 720) return '720P'
  if (height >= 480) return '480P'
  return `${height}P`
}

/** 截断长文本 */
export function truncate(text: string | null | undefined, max = 60): string {
  if (!text) return '—'
  return text.length > max ? `${text.slice(0, max)}…` : text
}
