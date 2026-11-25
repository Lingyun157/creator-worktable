/**
 * 创作工具 Tools（API.md 第十三章）
 */
import { api } from './http'
import type {
  AnimeDenoisePayload,
  CompressPayload,
  ConvertPayload,
  CropCoverPayload,
  DurationPayload,
  DurationResult,
  ExtractAudioPayload,
  InterpolatePayload,
  SubtitlePayload,
  SubtitleResult,
  ToolListResult,
  ToolOutputResult,
  ToolSubmitResult,
  TrimPayload,
  TrimResult,
  UpscalePayload,
} from '@/types/tool'

function idem(key?: string) {
  return key ? { headers: { 'Idempotency-Key': key } } : {}
}

export const toolApi = {
  /** GET /tools 工具卡片清单（含可用性探测） */
  list: (silent = false) => api.get<ToolListResult>('/tools', undefined, { silent }),

  /** POST /tools/convert 格式转换 */
  convert: (payload: ConvertPayload, key?: string) =>
    api.post<ToolSubmitResult>('/tools/convert', payload, idem(key)),

  /** POST /tools/trim 片段截取 */
  trim: (payload: TrimPayload, key?: string) =>
    api.post<TrimResult>('/tools/trim', payload, idem(key)),

  /** POST /tools/extract-audio 音视频分离 */
  extractAudio: (payload: ExtractAudioPayload, key?: string) =>
    api.post<ToolSubmitResult>('/tools/extract-audio', payload, idem(key)),

  /** POST /tools/compress 画质压缩 */
  compress: (payload: CompressPayload, key?: string) =>
    api.post<ToolSubmitResult>('/tools/compress', payload, idem(key)),

  /** POST /tools/duration 批量时长统计（同步接口） */
  duration: (payload: DurationPayload) =>
    api.post<DurationResult>('/tools/duration', payload, { timeout: 120_000 }),

  /** POST /tools/subtitle 字幕提取 */
  subtitle: (payload: SubtitlePayload, key?: string) =>
    api.post<SubtitleResult>('/tools/subtitle', payload, idem(key)),

  /** POST /tools/crop-cover 封面裁剪 */
  cropCover: (payload: CropCoverPayload, key?: string) =>
    api.post<ToolSubmitResult>('/tools/crop-cover', payload, idem(key)),

  /** POST /tools/upscale 视频超分辨率（13.10） */
  upscale: (payload: UpscalePayload, key?: string) =>
    api.post<ToolSubmitResult>('/tools/upscale', payload, idem(key)),

  /** POST /tools/interpolate 视频补帧（13.11） */
  interpolate: (payload: InterpolatePayload, key?: string) =>
    api.post<ToolSubmitResult>('/tools/interpolate', payload, idem(key)),

  /** POST /tools/anime-denoise GPT 二次元图去噪（13.12） */
  animeDenoise: (payload: AnimeDenoisePayload, key?: string) =>
    api.post<ToolSubmitResult>('/tools/anime-denoise', payload, idem(key)),

  /** GET /tools/tasks/{task_id}/output 工具产出信息 */
  output: (taskId: string) => api.get<ToolOutputResult>(`/tools/tasks/${taskId}/output`),
}
