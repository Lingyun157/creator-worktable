/** 抖音开放 CLI 类型（官方 CLI v1.0.12，仅只读查询） */

export interface DouyinStatus {
  logged_in: boolean
  credential_status?: string
  open_id?: string
  expires_at?: string | null
  token_expired?: boolean
  missing_scopes?: string[]
  reauthorization_required?: boolean
  required_scopes?: string[]
  [key: string]: unknown
}

export interface DouyinLoginBegin {
  ok: boolean
  status: string
  qr_token?: string
  expires_at?: string | null
  retry_after_seconds?: number
}

export interface DouyinLoginComplete {
  ok: boolean
  status?: string
  logged_in: boolean
}

/** 本机 CLI 命令树检测结果：以实际 help 为准，判断投稿/评论是否已开放。 */
export interface DouyinCapabilities {
  version: string
  groups: string[]
  commands: Record<string, string[]>
  write: {
    video_publish: boolean
    video_upload: boolean
    comment_create: boolean
    comment_reply: boolean
  }
  readonly_only: boolean
  available_extra_groups: string[]
  detected_at: string
}

/** CLI 的 data 原样透传；字段随接口版本变化，页面按常见键做展示。 */
export type DouyinResult = Record<string, unknown>

export interface DouyinListParams {
  count: number
  min_time?: number
  max_time?: number
}
