/**
 * 统一文件导入工具（借鉴 Frame Studio 的二进制直传方式）
 *
 * - XHR 直接 send(File)，能拿到真实上传进度；服务端流式写盘到 D 盘暂存区
 * - 拖放支持文件与整个文件夹（webkitGetAsEntry 递归展开），不再依赖绝对路径
 * - 上传完成立即返回 ffprobe 探测元数据，界面可即时展示分辨率 / 帧率 / 时长
 */
import type { ApiResponse } from '@/types/common'

/** ffprobe 探测结果（与后端 upload_service.detail_probe 对齐） */
export interface UploadProbe {
  filename: string
  size: number
  width: number
  height: number
  fps: number
  fps_label: string
  duration: number
  nb_frames: number
  codec: string
  pix_fmt: string
  container: string
  has_video: boolean
  has_audio: boolean
  video_codec: string | null
  audio_codec: string | null
}

/** 统一上传通道返回的单文件结果 */
export interface UploadedFile {
  upload_id: string
  name: string
  size: number
  ext: string
  media_type: string | null
  supported: boolean
  probe: UploadProbe | null
  probe_error: string | null
  created_at: string
}

/** 自定义上传器（皮肤素材等不走暂存区的场景） */
export type DropUploader = (
  file: File,
  onProgress: (ratio: number) => void,
) => Promise<UploadedFile>

const API_BASE = '/api/v1'

/** 上传单个文件到统一暂存区，返回探测信息 */
export function uploadFile(
  file: File,
  onProgress?: (ratio: number) => void,
): Promise<UploadedFile> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest()
    xhr.open('POST', `${API_BASE}/uploads?name=${encodeURIComponent(file.name)}`)
    xhr.setRequestHeader('Content-Type', file.type || 'application/octet-stream')

    if (onProgress) {
      xhr.upload.onprogress = (e) => {
        if (e.lengthComputable) onProgress(Math.min(1, e.loaded / e.total))
      }
    }
    xhr.onload = () => {
      let body: ApiResponse<UploadedFile> | null = null
      try {
        body = JSON.parse(xhr.responseText)
      } catch {
        reject(new Error(`上传响应解析失败（HTTP ${xhr.status}）`))
        return
      }
      if (xhr.status < 200 || xhr.status >= 300) {
        reject(new Error(body?.message || `上传失败（HTTP ${xhr.status}）`))
        return
      }
      if (!body || body.code !== 0 || !body.data) {
        reject(new Error(body?.message || '上传失败'))
        return
      }
      resolve(body.data)
    }
    xhr.onerror = () => reject(new Error('上传失败，请检查服务是否在运行'))
    xhr.onabort = () => reject(new Error('上传已取消'))
    xhr.send(file)
  })
}

export function deleteUpload(uploadId: string): Promise<void> {
  return fetch(`${API_BASE}/uploads/${encodeURIComponent(uploadId)}`, {
    method: 'DELETE',
  }).then(() => undefined)
}

export function cleanupUploads(olderThanHours = 0): Promise<{ removed: number; freed: string }> {
  return fetch(`${API_BASE}/uploads/cleanup`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ older_than_hours: olderThanHours }),
  })
    .then((r) => r.json())
    .then((body: ApiResponse<{ removed: number; freed: string }>) => body.data)
}

/* ---------------------------------------------------------------- 拖放解析 */

interface EntryReader {
  readEntries: (
    success: (entries: FsEntry[]) => void,
    error?: (err: unknown) => void,
  ) => void
}

interface FsEntry {
  isFile: boolean
  isDirectory: boolean
  name: string
  file: (success: (file: File) => void, error?: (err: unknown) => void) => void
  createReader: () => EntryReader
}

/** 递归展开一个目录 entry，最多取 maxFiles 个文件 */
async function readEntry(entry: FsEntry, out: File[], maxFiles: number): Promise<void> {
  if (out.length >= maxFiles) return
  if (entry.isFile) {
    const file = await new Promise<File | null>((resolve) => {
      entry.file(resolve, () => resolve(null))
    })
    if (file) out.push(file)
    return
  }
  if (!entry.isDirectory) return
  const reader = entry.createReader()
  // readEntries 每次最多返回 100 条，必须循环读到空数组
  // eslint-disable-next-line no-constant-condition
  while (true) {
    const batch = await new Promise<FsEntry[]>((resolve) => {
      reader.readEntries(resolve, () => resolve([]))
    })
    if (!batch.length) break
    for (const child of batch) {
      await readEntry(child, out, maxFiles)
      if (out.length >= maxFiles) return
    }
  }
}

/** 从拖放事件里收集 File（含文件夹递归），拿不到 entry 时退回 dataTransfer.files */
export async function collectDroppedFiles(e: DragEvent, maxFiles = 200): Promise<File[]> {
  const items = Array.from(e.dataTransfer?.items ?? [])
  const entries = items
    .map((item) => {
      const getAsEntry = (item as DataTransferItem & {
        webkitGetAsEntry?: () => FsEntry | null
      }).webkitGetAsEntry
      return typeof getAsEntry === 'function' ? getAsEntry.call(item) : null
    })
    .filter((entry): entry is FsEntry => Boolean(entry))

  if (!entries.length) return Array.from(e.dataTransfer?.files ?? []).slice(0, maxFiles)

  const out: File[] = []
  for (const entry of entries) {
    await readEntry(entry, out, maxFiles)
    if (out.length >= maxFiles) break
  }
  return out
}

/** 按 input[accept] 规则过滤（支持 `image/*`、`.mp4`、完整 MIME） */
export function filterByAccept(files: File[], accept?: string): File[] {
  const rules = (accept || '')
    .split(',')
    .map((s) => s.trim().toLowerCase())
    .filter(Boolean)
  if (!rules.length) return files
  return files.filter((file) => {
    const name = file.name.toLowerCase()
    const mime = (file.type || '').toLowerCase()
    return rules.some((rule) => {
      if (rule.startsWith('.')) return name.endsWith(rule)
      if (rule.endsWith('/*')) return mime.startsWith(rule.slice(0, -1))
      return mime === rule
    })
  })
}

/** 人类可读体积（避免各处重复实现） */
export function readableSize(n: number): string {
  const units = ['B', 'KB', 'MB', 'GB']
  let value = Number(n) || 0
  let i = 0
  while (value >= 1024 && i < units.length - 1) {
    value /= 1024
    i++
  }
  return `${i ? value.toFixed(1) : Math.round(value)} ${units[i]}`
}
