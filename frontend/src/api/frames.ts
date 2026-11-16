/** 帧工坊接口（创作工具 · 逐帧工作台） */
import { api, apiUrl } from './http'
import type {
  EditPayload,
  ExportPayload,
  ExtractPayload,
  FrameEnv,
  FrameJob,
  FrameProject,
  FrameProjectSummary,
} from '@/types/frames'

export const framesApi = {
  env: () => api.get<FrameEnv>('/frames/env'),

  projects: () => api.get<{ projects: FrameProjectSummary[] }>('/frames/projects'),

  project: (pid: string) => api.get<{ project: FrameProject }>(`/frames/projects/${pid}`),

  extract: (payload: ExtractPayload) =>
    api.post<{ job_id: string }>('/frames/extract', payload),

  export: (pid: string, payload: ExportPayload) =>
    api.post<{ job_id: string }>(`/frames/projects/${pid}/export`, payload),

  edit: (pid: string, payload: EditPayload) =>
    api.post<{ project: FrameProject }>(`/frames/projects/${pid}/edit`, payload),

  purge: (pid: string) =>
    api.post<{ removed: number; freed: string }>(`/frames/projects/${pid}/purge`, {}),

  remove: (pid: string) =>
    api.delete<{ deleted: boolean }>(`/frames/projects/${pid}`),

  job: (jid: string) => api.get<FrameJob>(`/frames/jobs/${jid}`),

  cancel: (jid: string) =>
    api.post<{ canceled: boolean }>(`/frames/jobs/${jid}/cancel`, {}),

  registerOutput: (path: string) =>
    api.post<{ material_id: number | null; file_path: string | null }>(
      '/frames/register-output',
      { path },
    ),

  /** 帧原图 / 缩略图地址，供 <img src> 直接使用 */
  mediaUrl: (pid: string, folder: 'frames' | 'thumbs', file: string) =>
    apiUrl(`/frames/media/${pid}/${folder}/${encodeURIComponent(file)}`),

  /** 导出成品下载地址 */
  downloadUrl: (path: string) => apiUrl('/frames/download', { path }),
}
