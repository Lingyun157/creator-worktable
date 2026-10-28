/**
 * AI 智能成片 Agent
 *
 * 链路：自然语言需求 → 剧本 → 分镜 → 配图 → Remotion 渲染成片
 */
import { api } from './http'
import type {
  AgentCapabilities,
  AgentGeneratePayload,
  AgentRunResult,
  AgentSubmitResult,
} from '@/types/agent'

export const agentApi = {
  /** GET /agent/capabilities 模型与渲染环境探测 */
  capabilities: (silent = false) =>
    api.get<AgentCapabilities>('/agent/capabilities', undefined, { silent }),

  /** POST /agent/generate 提交创作任务 */
  generate: (payload: AgentGeneratePayload) =>
    api.post<AgentSubmitResult>('/agent/generate', payload),

  /** GET /agent/runs/{id} 读取剧本、分镜、配图与成片 */
  run: (taskId: string, silent = false) =>
    api.get<AgentRunResult>(`/agent/runs/${taskId}`, undefined, { silent }),

  /** 成片播放地址（交给 <video src> 直接使用） */
  videoUrl: (taskId: string) => `/api/v1/agent/runs/${taskId}/video`,
}
