/** 背景音乐歌单（backend/app/api/v1/music.py） */

/** 单首曲目 */
export interface MusicTrack {
  /** 相对 ``音乐/`` 目录的路径，同时作为列表 key */
  id: string
  title: string
  artist: string
  /** 专辑名（子目录名），未分目录时为空串 */
  album: string
  /** 直接可用的静态地址，如 /music/夜航.mp3 */
  url: string
  size: number
  mtime: number
}

/** GET /music/playlist */
export interface MusicPlaylist {
  /** 歌单目录的绝对路径，用于空态提示 */
  dir: string
  count: number
  tracks: MusicTrack[]
}
