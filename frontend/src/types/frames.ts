/** 帧工坊（创作工具 · 逐帧工作台）类型定义 */

export interface FrameItem {
  id: string
  file: string
  thumb: string
  has_thumb: boolean
  type: 'original' | 'replaced' | 'inserted'
  size: number
}

export interface FrameExport {
  name: string
  path: string
  type: 'mp4' | 'gif' | 'zip'
  size: number
  created_at: string
  fps: number
  frames: number
}

export interface FrameProject {
  id: string
  name: string
  source: Record<string, unknown>
  options: Record<string, unknown>
  format: 'png' | 'jpg' | 'webp'
  fps: number
  width: number
  height: number
  frame_count_original: number
  frames: FrameItem[]
  exports: FrameExport[]
  created_at?: string
  updated_at?: string
  can_undo: boolean
}

export interface FrameProjectSummary {
  id: string
  name: string
  frames: number
  fps: number
  width: number
  height: number
  format: string
  source?: string
  created_at?: string
  updated_at?: string
}

export interface FrameJob {
  id: string
  kind: 'extract' | 'export'
  status: 'running' | 'done' | 'error' | 'canceled'
  progress: number
  message: string
  result: Record<string, unknown> | null
  error: string | null
  created_at: string
}

export interface FrameEnv {
  ffmpeg: string | null
  ffmpeg_available: boolean
  ffprobe: string | null
  workspace: string
  projects: FrameProjectSummary[]
  max_upload_gb: number
}

export interface ExtractPayload {
  upload_id: string
  name?: string
  fps_mode: 'source' | 'custom'
  fps?: number
  start: number
  end?: number | null
  format: 'png' | 'jpg' | 'webp'
  scale_width: number
  max_frames: number
}

export interface EditPayload {
  action: 'replace' | 'insert' | 'delete' | 'double' | 'undo' | 'restore'
  ids?: string[]
  upload_id?: string
}

export interface ExportPayload {
  type: 'mp4' | 'gif' | 'zip'
  fps?: number
}
