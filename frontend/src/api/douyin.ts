/** 抖音开放 CLI 接口（授权状态、扫码登录、作品与收藏查询） */
import { api, apiUrl } from './http'
import type {
  DouyinCapabilities,
  DouyinListParams,
  DouyinLoginBegin,
  DouyinLoginComplete,
  DouyinResult,
  DouyinStatus,
} from '@/types/douyin'

export const douyinApi = {
  capabilities: (refresh = false) =>
    api.get<DouyinCapabilities>('/douyin/capabilities', { refresh }, { silent: true }),
  status: () => api.get<DouyinStatus>('/douyin/status', undefined, { silent: true }),
  loginBegin: () => api.post<DouyinLoginBegin>('/douyin/login/begin'),
  loginComplete: () => api.post<DouyinLoginComplete>('/douyin/login/complete'),
  logout: () => api.post<{ ok: boolean }>('/douyin/logout'),
  qrUrl: (token: string) => apiUrl(`/douyin/login/qr/${encodeURIComponent(token)}`),
  videoList: (params: DouyinListParams) => api.post<DouyinResult>('/douyin/videos/list', params),
  videoText: (video_id: string) => api.post<DouyinResult>('/douyin/videos/text', { video_id }),
  favorites: (params: DouyinListParams) => api.post<DouyinResult>('/douyin/favorites', params),
}
