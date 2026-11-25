/**
 * 创作工具 类型（API.md 第十三章）
 */
import type { CompressMode, CropMode, SubtitleFormat, TrimMode } from './common'
import type { DurationStatItem } from './task'

/** 工具卡片 */
export interface ToolInfo {
  key: string
  name: string
  description: string
  icon: string
  group: string
  available: boolean
  requires: string[]
  missing_deps: string[]
  endpoint: string
}

export interface ToolListResult {
  ffmpeg_available: boolean
  tools: ToolInfo[]
  /** 画质增强引擎可用性：外部 AI 程序是否已配置（false 表示走 ffmpeg 通道） */
  enhance_engines?: EnhanceEngines
}

/** 画质增强引擎探测结果 */
export interface EnhanceEngines {
  ffmpeg: boolean
  upscale_ai: boolean
  interpolate_ai: boolean
}

/** 画质增强执行引擎 */
export type EnhanceEngine = 'auto' | 'ffmpeg' | 'ai'

/** 工具提交统一返回 */
export interface ToolSubmitResult {
  task_ids: string[]
  total: number
  queue_position?: number
  /** 实际使用的引擎（超分/补帧返回） */
  engine?: string
  model?: string | null
  estimated_seconds?: number
  expected_duration?: string | null
}

/* ---------------- 格式转换 ---------------- */
export interface ConvertPayload {
  material_ids: number[]
  container: string
  video_codec?: string
  audio_codec?: string
  crf?: number
  preset?: string
  resolution?: string | null
  audio_bitrate?: string
  output_dir?: string
  add_to_library?: boolean
}

/* ---------------- 片段截取 ---------------- */
export interface TrimPayload {
  material_id: number
  start: number
  end: number
  mode?: TrimMode
  output_format?: string
  reencode?: boolean
  output_dir?: string
  add_to_library?: boolean
}

export interface TrimResult {
  task_id: string
  status: string
  expected_duration?: number
}

/* ---------------- 音视频分离 ---------------- */
export interface ExtractAudioPayload {
  material_ids: number[]
  format?: string
  bitrate?: string
  sample_rate?: number
  channels?: number
  output_dir?: string
  add_to_library?: boolean
}

/* ---------------- 画质压缩 ---------------- */
export interface CompressPayload {
  material_ids: number[]
  mode?: CompressMode
  crf?: number
  target_size_mb?: number | null
  resolution?: string | null
  preset?: string
  max_bitrate?: string | null
  output_dir?: string
  add_to_library?: boolean
}

/* ---------------- 时长统计（同步） ---------------- */
export interface DurationPayload {
  material_ids: number[]
  refresh?: boolean
}

export interface DurationResult {
  total_duration: number
  total_size: number
  items: DurationStatItem[]
}

/* ---------------- 字幕提取 ---------------- */
export interface SubtitlePayload {
  material_id: number
  language?: string
  model?: string
  format?: SubtitleFormat
  translate_to?: string | null
  output_dir?: string
}

export interface SubtitleResult {
  task_id: string
  status: string
  model: string
  estimated_seconds: number
}

/* ---------------- 封面裁剪 ---------------- */
export interface CropCoverPayload {
  material_id?: number | null
  image_path?: string | null
  ratio?: string
  width?: number | null
  height?: number | null
  mode?: CropMode
  anchor?: string
  timestamp?: number
  format?: string
  output_dir?: string
  add_to_library?: boolean
}

/** 工具产出信息 */
export interface ToolOutputResult {
  task_id: string
  output_paths: string[]
  material_ids: number[]
  file_size: number
}

/* ---------------- 视频超分辨率（13.10） ---------------- */
export interface UpscalePayload {
  material_ids: number[]
  /** 放大倍数 1~4，默认 2；填了 target_resolution 时忽略 */
  scale?: number
  /** 目标分辨率预设：480p/720p/1080p/2k/1440p/4k/2160p */
  target_resolution?: string | null
  engine?: EnhanceEngine
  model?: string | null
  /** 放大后锐化，减轻插值发虚 */
  sharpen?: boolean
  crf?: number
  preset?: string
  output_dir?: string
  add_to_library?: boolean
}

/* ---------------- GPT 二次元图去噪（13.12） ---------------- */
export type AnimeDenoiseMethod =
  | 'esrgan60_l0'
  | 'esrgan60'
  | 'cugan60_l0'
  | 'cugan60'
  | 'apisr'
  | 'l0_0.001'
  | 'l0_0.0005'
  | 'all'

export interface AnimeDenoisePayload {
  material_ids: number[]
  method?: AnimeDenoiseMethod
  /** L0 强度，仅对 *_l0 方案生效；纹理残留调大，淡阴影被抹平调小 */
  l0?: number
  device?: 'auto' | 'cuda' | 'cpu' | 'mps'
  output_dir?: string
  add_to_library?: boolean
}

/* ---------------- 视频补帧（13.11） ---------------- */
export type InterpolateMode = 'multiplier' | 'target_fps'
export type InterpolateMiMode = 'mci' | 'blend' | 'dup'
export type InterpolateMeMode = 'bidir' | 'bilat'

export interface InterpolatePayload {
  material_ids: number[]
  mode?: InterpolateMode
  /** mode=multiplier 时的倍数 1~8，默认 2 */
  multiplier?: number
  /** mode=target_fps 时的目标帧率（>0 且 ≤480） */
  target_fps?: number | null
  engine?: EnhanceEngine
  model?: string | null
  mi_mode?: InterpolateMiMode
  /** 运动估计块模式：obmc（默认，快）/ aobmc（更准但慢一倍） */
  mc_mode?: 'obmc' | 'aobmc'
  me_mode?: InterpolateMeMode
  vsbmc?: boolean
  /** 运动估计搜索精度，4~64；越小越快、越大越准（默认 16） */
  search_param?: number
  crf?: number
  preset?: string
  output_dir?: string
  add_to_library?: boolean
}
