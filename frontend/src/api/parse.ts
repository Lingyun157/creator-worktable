/**
 * 链接解析 Parse（API.md 第六章）
 */
import { buildParams, PARSE_TIMEOUT, api, type RequestConfig } from './http'
import type {
  ParseBatchPayload,
  ParseBatchResult,
  ParsePayload,
  ParseResult,
  PlatformsResult,
} from '@/types/download'

const parseCfg: RequestConfig = { timeout: PARSE_TIMEOUT }

export const parseApi = {
  /** GET /parse/platforms 平台与素材类型能力清单 */
  platforms: () => api.get<PlatformsResult>('/parse/platforms'),

  /** POST /parse 解析单条链接（10s 超时） */
  parse: (payload: ParsePayload) =>
    api.post<ParseResult>('/parse', { expand_collection: true, force_refresh: false, ...payload }, parseCfg),

  /** POST /parse/batch 批量解析（最多 50 条，逐条返回结果，不因单条失败整体失败） */
  parseBatch: (payload: ParseBatchPayload) =>
    api.post<ParseBatchResult>(
      '/parse/batch',
      { expand_collection: false, ...payload },
      // 批量解析由调用方逐条展示 error.message，因此静默全局提示
      { ...parseCfg, timeout: 30_000, silent: true },
    ),

  buildParams,
}
