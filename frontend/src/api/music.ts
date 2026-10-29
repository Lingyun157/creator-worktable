/** 背景音乐歌单 Music */
import { api } from './http'
import type { MusicPlaylist } from '@/types/music'

export const musicApi = {
  /** GET /music/playlist 实时扫盘返回 音乐/ 目录下的曲目 */
  playlist: () => api.get<MusicPlaylist>('/music/playlist', undefined, { silent: true }),
}
