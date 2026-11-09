/**
 * Axios 核心封装（API.md 第一章通用约定）
 *
 * 职责：
 * 1. 注入 baseURL = /api/v1
 * 2. 拆解统一响应体 { code, message, data, request_id }，code !== 0 抛 ApiError 并提示
 * 3. 422 / 404 / 409 / 500 等 HTTP 错误的统一中文提示
 * 4. 默认 60s 超时，解析类接口 10s
 */
import axios, {
  AxiosError,
  type AxiosInstance,
  type AxiosRequestConfig,
  type AxiosResponse,
  type InternalAxiosRequestConfig,
} from 'axios'
import { ElMessage } from 'element-plus'
import type { ApiResponse } from '@/types/common'
import { ApiCode } from '@/types/common'

/** 业务错误（code !== 0 或网络/HTTP 异常） */
export class ApiError extends Error {
  /** 业务码；纯网络错误为 -1 */
  code: number
  /** HTTP 状态码，网络错误为 undefined */
  httpStatus?: number
  /** 请求追踪 ID */
  requestId?: string
  /** 后端返回的原始 data（通常为 null） */
  payload?: unknown

  constructor(
    code: number,
    message: string,
    options: { httpStatus?: number; requestId?: string; payload?: unknown } = {},
  ) {
    super(message)
    this.name = 'ApiError'
    this.code = code
    this.httpStatus = options.httpStatus
    this.requestId = options.requestId
    this.payload = options.payload
    Object.setPrototypeOf(this, ApiError.prototype)
  }
}

/** 扩展请求配置 */
export interface RequestConfig extends AxiosRequestConfig {
  /** 为 true 时不弹出全局错误提示，由调用方自行处理 */
  silent?: boolean
  /** 覆盖默认超时（毫秒） */
  timeout?: number
}

/** 解析类接口超时（API.md 6.2：P95 ≤ 2s，超时抛 20006） */
export const PARSE_TIMEOUT = 10_000
/** 默认超时 60s */
export const DEFAULT_TIMEOUT = 60_000

/** 业务码 → 兜底中文提示（后端 message 为空时使用） */
const CODE_FALLBACK: Record<number, string> = {
  [ApiCode.VALIDATION_ERROR]: '请求参数有误，请检查后重试',
  [ApiCode.NOT_FOUND]: '请求的资源不存在',
  [ApiCode.CONFLICT]: '资源已存在，操作冲突',
  [ApiCode.UNSUPPORTED_MEDIA]: '不支持的文件类型',
  [ApiCode.PARSE_TIMEOUT]: '解析超时，请稍后重试',
  [ApiCode.TASK_CANCELED]: '任务已取消',
  [ApiCode.QUEUE_FULL]: '队列已满，请等待现有任务完成',
  [ApiCode.TOOL_UNAVAILABLE]: '该工具不可用，请先在「设置」中配置依赖',
  [ApiCode.INTERNAL_ERROR]: '服务内部错误，请查看日志',
}

/** HTTP 状态码 → 兜底提示 */
const HTTP_FALLBACK: Record<number, string> = {
  400: '请求参数有误（400）',
  401: '未授权，请重新登录（401）',
  403: '没有访问权限（403）',
  404: '请求的接口或资源不存在（404）',
  409: '操作冲突，请刷新后重试（409）',
  422: '参数校验失败（422）',
  429: '操作过于频繁，请稍后再试（429）',
  500: '服务内部错误（500），请查看后端日志',
  502: '网关错误（502），后端服务可能未启动',
  503: '服务不可用（503），后端服务可能未启动',
  504: '网关超时（504）',
}

/** 同一个 message 在 1.5s 内不重复弹出，避免批量请求刷屏 */
const lastToast = new Map<string, number>()
function toastOnce(message: string, type: 'error' | 'warning' = 'error') {
  const now = Date.now()
  const prev = lastToast.get(message) ?? 0
  if (now - prev < 1500) return
  lastToast.set(message, now)
  ElMessage({ message, type, duration: 3200, showClose: true })
}

/** 对外统一报错出口（业务代码可手动调用以复用去重逻辑） */
export function notifyError(message: string) {
  toastOnce(message)
}
export function notifySuccess(message: string) {
  ElMessage({ message, type: 'success', duration: 2200 })
}
export function notifyWarning(message: string) {
  ElMessage({ message, type: 'warning', duration: 2600 })
}

/** 后端不可用时的统一友好文案（网络层错误） */
function networkMessage(error: AxiosError): string {
  if (error.code === 'ECONNABORTED' || error.code === 'ETIMEDOUT') {
    const t = error.config?.timeout ?? DEFAULT_TIMEOUT
    return `请求超时（${Math.round(t / 1000)}s），请检查后端服务或稍后重试`
  }
  if (error.code === 'ERR_CANCELED') return '请求已取消'
  // 不写死端口：后端端口可配置且会自动顺延，写死必然过时。
  // 同源部署时当前 origin 就是后端地址，直接从 location 取。
  const origin = typeof window !== 'undefined' ? window.location.origin : ''
  return origin
    ? `无法连接后端服务（${origin}），请确认服务已启动`
    : '无法连接后端服务，请确认服务已启动'
}

export const http: AxiosInstance = axios.create({
  baseURL: '/api/v1',
  timeout: DEFAULT_TIMEOUT,
  headers: { 'Content-Type': 'application/json' },
  // 数组参数序列化为可重复传参：?status=success&status=failed（API.md 7.3 / 8.1）
  // axios 默认会序列化成 status[]=success，FastAPI 的 list[str] 无法解析
  paramsSerializer: { indexes: null },
})

/* ---------------- 请求拦截 ---------------- */
http.interceptors.request.use(
  (config: InternalAxiosRequestConfig) => {
    if (!config.timeout) config.timeout = DEFAULT_TIMEOUT
    return config
  },
  (error) => Promise.reject(error),
)

/* ---------------- 响应拦截 ---------------- */
http.interceptors.response.use(
  (response: AxiosResponse) => {
    const cfg = response.config as InternalAxiosRequestConfig & RequestConfig
    const body = response.data as ApiResponse<unknown> | undefined

    // 非标准响应体（例如直接返回二进制 / 空体）→ 原样返回
    if (!body || typeof body !== 'object' || !('code' in body)) {
      return response
    }

    if (body.code === ApiCode.OK) {
      // 用 data 覆盖，使调用方直接拿到业务数据
      response.data = body.data
      return response
    }

    const message = body.message || CODE_FALLBACK[body.code] || `请求失败（业务码 ${body.code}）`
    const err = new ApiError(body.code, message, {
      httpStatus: response.status,
      requestId: body.request_id,
      payload: body.data,
    })
    if (!cfg.silent) toastOnce(message)
    return Promise.reject(err)
  },
  (error: AxiosError) => {
    const cfg = (error.config ?? {}) as InternalAxiosRequestConfig & RequestConfig
    const status = error.response?.status
    const body = error.response?.data as ApiResponse<unknown> | undefined

    // 后端在错误时仍可能返回统一响应体（含非 JSON 混用的流接口会返回 JSON）
    if (body && typeof body === 'object' && typeof body.code === 'number' && body.code !== 0) {
      const message = body.message || CODE_FALLBACK[body.code] || `请求失败（业务码 ${body.code}）`
      if (!cfg.silent) toastOnce(message)
      return Promise.reject(
        new ApiError(body.code, message, {
          httpStatus: status,
          requestId: body.request_id,
          payload: body.data,
        }),
      )
    }

    const message =
      (error.response ? HTTP_FALLBACK[status ?? 0] : undefined) || networkMessage(error)
    if (!cfg.silent) toastOnce(message)
    return Promise.reject(
      new ApiError(status && status >= 400 ? status : -1, message, { httpStatus: status }),
    )
  },
)

/** 统一请求入口：返回业务 data */
export async function request<T>(config: RequestConfig): Promise<T> {
  const res = await http.request<T>(config)
  return res.data as T
}

export const api = {
  get: <T>(url: string, params?: Record<string, unknown>, config?: RequestConfig) =>
    request<T>({ ...config, method: 'GET', url, params }),
  post: <T>(url: string, data?: unknown, config?: RequestConfig) =>
    request<T>({ ...config, method: 'POST', url, data }),
  put: <T>(url: string, data?: unknown, config?: RequestConfig) =>
    request<T>({ ...config, method: 'PUT', url, data }),
  patch: <T>(url: string, data?: unknown, config?: RequestConfig) =>
    request<T>({ ...config, method: 'PATCH', url, data }),
  delete: <T>(url: string, params?: Record<string, unknown>, config?: RequestConfig) =>
    request<T>({ ...config, method: 'DELETE', url, params }),
}

/**
 * 序列化查询参数：数组 -> 可重复传参（?status=a&status=b）
 */
export function buildParams(
  source: Record<string, unknown> | object,
): Record<string, unknown> {
  const out: Record<string, unknown> = {}
  for (const [key, value] of Object.entries(source as Record<string, unknown>)) {
    if (value === undefined || value === null || value === '') continue
    if (Array.isArray(value)) {
      if (value.length === 0) continue
      out[key] = value
      continue
    }
    out[key] = value
  }
  return out
}

/** 绝对接口地址（用于 <video src> 等无法走 axios 的场景） */
export function apiUrl(path: string, params?: Record<string, unknown>): string {
  const base = '/api/v1'
  const qs = params
    ? Object.entries(params)
        .filter(([, v]) => v !== undefined && v !== null && v !== '')
        .map(([k, v]) => `${encodeURIComponent(k)}=${encodeURIComponent(String(v))}`)
        .join('&')
    : ''
  return `${base}${path}${qs ? `?${qs}` : ''}`
}

/** WebSocket 地址（开发态走 Vite 代理同源，生产态由后端托管） */
export function wsUrl(path: string): string {
  const proto = window.location.protocol === 'https:' ? 'wss' : 'ws'
  return `${proto}://${window.location.host}/api/v1${path}`
}
