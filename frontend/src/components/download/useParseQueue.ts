/**
 * 解析队列 composable：单条走 POST /parse，多条走 POST /parse/batch
 * 批量接口在 api 层为 silent，每条结果的 error.message 由列表逐条渲染
 */
import { ref } from 'vue'
import { ElMessage } from 'element-plus'
import { parseApi } from '@/api'
import { describeError, initialQuality, makeEntry } from './helpers'
import type { DownloadFormState, EntrySelection, ParseEntry } from './types'
import type { ParseResult } from '@/types/download'

export function useParseQueue(getForm: () => DownloadFormState) {
  const entries = ref<ParseEntry[]>([])
  const parsing = ref(false)
  const parseFailed = ref(false)
  const parseErrorMessage = ref('')

  function applyResult(entry: ParseEntry, result: ParseResult) {
    const ttl = Number(result.expires_in) || 0
    entry.result = result
    entry.status = 'success'
    entry.errorCode = null
    entry.errorMessage = ''
    entry.expiresAt = ttl > 0 ? Date.now() + ttl * 1000 : null
    entry.selection = {
      mediaType: getForm().mediaType,
      quality: initialQuality(result, getForm()),
      indexes: result.items.map((item) => item.index),
    }
  }

  function failEntry(entry: ParseEntry, error: unknown) {
    const detail = describeError(error)
    entry.status = 'failed'
    entry.result = null
    entry.expiresAt = null
    entry.errorCode = detail.code
    entry.errorMessage = detail.message
  }

  /** 重新解析单条链接 */
  async function parseOne(url: string) {
    if (parsing.value) return
    const entry = entries.value.find((item) => item.url === url)
    if (!entry) return
    entry.status = 'parsing'
    parsing.value = true
    try {
      applyResult(entry, await parseApi.parse({ url }))
    } catch (error) {
      failEntry(entry, error)
    } finally {
      parsing.value = false
    }
  }

  /** 开始解析：单条链接走 /parse（30s 超时），多条走 /parse/batch（单次最多 maxBatch 条） */
  async function runParse(urls: string[], overflowCount: number, maxBatch = 50) {
    if (parsing.value) return
    if (urls.length === 0) {
      ElMessage.warning('请先粘贴至少一条视频链接')
      return
    }
    if (overflowCount > 0) {
      ElMessage.warning(`单次最多解析 ${maxBatch} 条，已自动截断为前 ${maxBatch} 条`)
    }
    parsing.value = true
    parseFailed.value = false
    parseErrorMessage.value = ''

    if (urls.length === 1) {
      entries.value = [makeEntry(urls[0], getForm())]
      try {
        // 必须取 entries.value[0]（响应式代理），直接用 makeEntry 返回的原始对象
        // 修改不会触发 entries 的依赖更新，导致 readyEntries/canSubmit 等计算属性过时。
        applyResult(entries.value[0], await parseApi.parse({ url: entries.value[0].url }))
      } catch (error) {
        failEntry(entries.value[0], error)
      } finally {
        parsing.value = false
      }
      return
    }

    entries.value = urls.map((url) => makeEntry(url, getForm()))
    try {
      const batch = await parseApi.parseBatch({ urls, expand_collection: true })
      const byUrl = new Map(batch.items.map((item) => [item.url, item]))
      for (const entry of entries.value) {
        const item = byUrl.get(entry.url)
        if (!item) {
          failEntry(entry, { message: '服务端未返回该链接的解析结果' })
          continue
        }
        if (item.success && item.result) applyResult(entry, item.result)
        else failEntry(entry, item.error)
      }
    } catch (error) {
      // 整体失败（网络 / 超时 / 参数错误）：保留已粘贴的条目并逐条标记失败，
      // 用户可直接点「重新解析」重试，而不是 50 条链接瞬间全部丢失
      const detail = describeError(error)
      parseFailed.value = true
      parseErrorMessage.value = detail.message
      for (const entry of entries.value) {
        if (entry.status === 'parsing') failEntry(entry, detail)
      }
    } finally {
      parsing.value = false
    }
  }

  function setSelection(id: string, value: EntrySelection) {
    const entry = entries.value.find((item) => item.id === id)
    if (entry) entry.selection = value
  }

  function removeEntry(id: string) {
    entries.value = entries.value.filter((entry) => entry.id !== id)
  }

  function clearAll() {
    entries.value = []
    parseFailed.value = false
    parseErrorMessage.value = ''
  }

  /** 入库设置变更时同步到所有待下载项 */
  function applyDefaults(mediaType: DownloadFormState['mediaType'], quality: DownloadFormState['quality']) {
    for (const entry of entries.value) {
      entry.selection = { ...entry.selection, mediaType, quality }
    }
  }

  return {
    entries,
    parsing,
    parseFailed,
    parseErrorMessage,
    runParse,
    parseOne,
    setSelection,
    removeEntry,
    clearAll,
    applyDefaults,
  }
}
