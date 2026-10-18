/**
 * 分类 Categories（API.md 第十一章）
 */
import { api, buildParams } from './http'
import type { Category } from '@/types/material'

export interface CategoryCreatePayload {
  name: string
  parent_id?: number | null
  color?: string
  icon?: string
  sort_order?: number
}

export type CategoryUpdatePayload = CategoryCreatePayload

export interface CategoryReorderItem {
  id: number
  parent_id: number | null
  sort_order: number
}

export const categoryApi = {
  /** GET /categories 分类树（tree=false 为扁平列表） */
  list: (tree = true, withCount = true) =>
    api.get<{ items: Category[]; total: number }>(
      '/categories',
      buildParams({ tree, with_count: withCount }),
    ),

  /** GET /categories/{id} */
  detail: (id: number) => api.get<Category>(`/categories/${id}`),

  /** POST /categories 新建分类（最深 3 级） */
  create: (payload: CategoryCreatePayload) => api.post<Category>('/categories', payload),

  /** PUT /categories/{id} 全量覆盖 */
  update: (id: number, payload: CategoryUpdatePayload) =>
    api.put<Category>(`/categories/${id}`, payload),

  /** DELETE /categories/{id} 可指定素材迁移目标 */
  remove: (id: number, moveTo?: number | null) =>
    api.delete<{ deleted: boolean; moved_count: number; deleted_children: number }>(
      `/categories/${id}`,
      buildParams({ move_to: moveTo }),
    ),

  /** POST /categories/reorder 拖拽排序 */
  reorder: (items: CategoryReorderItem[]) =>
    api.post<{ updated: number }>('/categories/reorder', { items }),
}
