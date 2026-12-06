/** 抖音开放 CLI 类型（查询、投稿与评论互动；写能力按本机命令树检测） */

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

/** 上传视频换取投稿媒体 ID；confirm=false 时只做本地预览。 */
export interface DouyinUploadParams {
  file: string
  confirm?: boolean
}

/** 投稿发布：file 与 video_id 二选一；confirm=false 时只返回方案预览。 */
export interface DouyinPublishParams {
  file?: string | null
  video_id?: string | null
  title: string
  cover_image?: string | null
  cover_tsp?: number | null
  private_status?: number
  download_type?: number | null
  confirm?: boolean
}

export interface DouyinCommentListParams {
  video_id: string
  comment_id?: string | null
  page_size?: number
  page_token?: string
}

/** 发表评论或回复；带 comment_id 时走回复命令。 */
export interface DouyinCommentWriteParams {
  video_id: string
  text: string
  comment_id?: string | null
  confirm?: boolean
}
