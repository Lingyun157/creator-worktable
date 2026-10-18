/**
 * 标签 Tags（API.md 第十二章）
 */
import { api, buildParams } from './http'
import type { PageResult } from '@/types/common'
import type { Tag } from '@/types/material'

export interface TagListQuery {
  keyword?: string
  sort?: 'usage' | 'name' | 'created_at'
  page?: number
  page_size?: number
}

export const tagApi = {
  /** GET /tags 标签分页列表 */
  list: (query: TagListQuery = {}) =>
    api.get<PageResult<Tag>>('/tags', buildParams({ sort: 'usage', ...query }), { silent: true }),

  /** GET /tags/hot 热门标签 */
  hot: (limit = 20) =>
    api.get<{ items: Tag[] }>('/tags/hot', buildParams({ limit }), { silent: true }),

  /** POST /tags 新建标签（名称唯一，1~20 字符） */
  create: (name: string, color?: string) => api.post<Tag>('/tags', { name, color }),

  /** PUT /tags/{id} */
  update: (id: number, payload: { name?: string; color?: string }) =>
    api.put<Tag>(`/tags/${id}`, payload),

  /** DELETE /tags/{id} */
  remove: (id: number) =>
    api.delete<{ deleted: boolean; unbound_count: number }>(`/tags/${id}`),

  /** POST /tags/merge 标签合并 */
  merge: (sourceIds: number[], targetId: number) =>
    api.post<{ merged: number; moved_bindings: number; target_id: number }>('/tags/merge', {
      source_ids: sourceIds,
      target_id: targetId,
    }),

  /**
   * 把标签名解析为标签 ID（`POST /materials/batch` 只接受 tag_ids）
   * @param names 标签名数组
   * @param createMissing 是否自动创建不存在的标签（add_tags 场景为 true，remove_tags 为 false）
   */
  async resolveIds(names: string[], createMissing = true): Promise<number[]> {
    const wanted = Array.from(new Set(names.map((n) => n.trim()).filter(Boolean)))
    if (wanted.length === 0) return []

    const map = new Map<string, number>()
    try {
      const res = await tagApi.list({ page: 1, page_size: 200, sort: 'name' })
      for (const t of res.items ?? []) map.set(t.name.toLowerCase(), t.id)
    } catch {
      // 标签列表不可用时，只尝试创建
    }

    const ids: number[] = []
    for (const name of wanted) {
      const key = name.toLowerCase()
      const hit = map.get(key)
      if (hit !== undefined) {
        ids.push(hit)
        continue
      }
      if (!createMissing) continue
      try {
        const created = await tagApi.create(name)
        if (created?.id) {
          map.set(key, created.id)
          ids.push(created.id)
        }
      } catch {
        // 并发创建冲突（40004）时忽略，该标签已存在
      }
    }
    return ids
  },
}
