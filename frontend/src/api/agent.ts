/**
 * AI 智能成片 Agent
 *
 * 两条能力：
 * 1. 成片流水线：自然语言 → 剧本 → 分镜 → 配图 → Remotion 渲染
 * 2. 对话式助手：模型通过工具直接操作工作台（查素材、建下载、跑工具）
 */
import { api } from './http'
import type {
  AgentCapabilities,
  AgentCatalog,
  AgentChatPayload,
  AgentChatResult,
  AgentEditPayload,
  AgentEditSubmitResult,
  AgentGeneratePayload,
  AgentRunResult,
  AgentSubmitResult,
} from '@/types/agent'

/** 对话可能包含多轮工具调用，超时给到 3 分钟 */
const CHAT_TIMEOUT = 180_000

export const agentApi = {
  /** GET /agent/capabilities 模型与渲染环境探测 */
  capabilities: (silent = false) =>
    api.get<AgentCapabilities>('/agent/capabilities', undefined, { silent }),

  /** POST /agent/generate 提交创作任务 */
  generate: (payload: AgentGeneratePayload) =>
    api.post<AgentSubmitResult>('/agent/generate', payload),

  /** POST /agent/edit 素材自动剪辑：自己的视频 + 文案 + 剪辑要求 */
  edit: (payload: AgentEditPayload) =>
    api.post<AgentEditSubmitResult>('/agent/edit', payload),

  /** GET /agent/runs/{id} 读取剧本、分镜、配图与成片 */
  run: (taskId: string, silent = false) =>
    api.get<AgentRunResult>(`/agent/runs/${taskId}`, undefined, { silent }),

  /** POST /agent/chat 对话式助手（同步，内部可能多轮工具调用） */
  chat: (payload: AgentChatPayload) =>
    api.post<AgentChatResult>('/agent/chat', payload, { timeout: CHAT_TIMEOUT }),

  /** GET /agent/tools 可用工具与知识库清单 */
  catalog: (silent = true) => api.get<AgentCatalog>('/agent/tools', undefined, { silent }),

  /** 成片播放地址（交给 <video src> 直接使用） */
  videoUrl: (taskId: string) => `/api/v1/agent/runs/${taskId}/video`,
}
