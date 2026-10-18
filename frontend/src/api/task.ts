/**
 * 任务中心 Tasks（API.md 第八章）
 */
import { api, buildParams } from './http'
import type { PageResult } from '@/types/common'
import type {
  ClearFinishedPayload,
  Task,
  TaskControlResult,
  TaskListQuery,
  TaskSummary,
} from '@/types/task'

export const taskApi = {
  /** GET /tasks 任务分页列表 */
  list: (query: TaskListQuery = {}) =>
    api.get<PageResult<Task>>('/tasks', buildParams(query)),

  /** GET /tasks?active_only=true 活跃任务（顶部进度面板使用） */
  active: (pageSize = 50, silent = true) =>
    api.get<PageResult<Task>>(
      '/tasks',
      { active_only: true, page: 1, page_size: pageSize },
      { silent },
    ),

  /** GET /tasks/{id} */
  detail: (id: string) => api.get<Task>(`/tasks/${id}`),

  /** POST /tasks/{id}/pause */
  pause: (id: string) => api.post<TaskControlResult>(`/tasks/${id}/pause`),

  /** POST /tasks/{id}/resume */
  resume: (id: string) => api.post<TaskControlResult>(`/tasks/${id}/resume`),

  /** POST /tasks/{id}/cancel */
  cancel: (id: string) => api.post<TaskControlResult>(`/tasks/${id}/cancel`),

  /** POST /tasks/{id}/retry */
  retry: (id: string) => api.post<TaskControlResult>(`/tasks/${id}/retry`),

  /** DELETE /tasks/{id} */
  remove: (id: string, deleteFile = false) =>
    api.delete<{ deleted: boolean }>(`/tasks/${id}`, { delete_file: deleteFile }),

  /** POST /tasks/clear-finished 清理终态任务 */
  clearFinished: (payload: ClearFinishedPayload) =>
    api.post<{ deleted_count: number }>('/tasks/clear-finished', payload),

  /** GET /tasks/summary 各状态统计 */
  summary: (silent = true) => api.get<TaskSummary>('/tasks/summary', undefined, { silent }),
}
