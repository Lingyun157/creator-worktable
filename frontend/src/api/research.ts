/** 智能研究工作台 API：数据集、标注、MCP/Skill、工作流与发布门禁。 */
import { api } from './http'
import type {
  ClassifyResult,
  DatasetDetail,
  DatasetItem,
  DatasetSample,
  DatasetStats,
  InstructionDataset,
  LoraEnvironment,
  LoraEval,
  LoraPreview,
  MCPTool,
  PublishApproval,
  PublishRecord,
  SkillFull,
  SkillMeta,
  SkillSelection,
  WorkflowRun,
} from '@/types/research'

export const researchApi = {
  // ---- 数据集 ----
  datasets: () => api.get<DatasetItem[]>('/datasets'),
  datasetStats: () => api.get<DatasetStats>('/datasets/stats'),
  datasetDetail: (id: number) => api.get<DatasetDetail>(`/datasets/${id}`),
  createDataset: (payload: {
    name: string
    description?: string
    domain?: string
    splitSeed?: number
    trainRatio?: number
  }) =>
    api.post<DatasetItem>('/datasets', {
      name: payload.name,
      description: payload.description ?? '',
      domain: payload.domain ?? 'general',
      split_seed: payload.splitSeed ?? 42,
      train_ratio: payload.trainRatio ?? 0.8,
    }),
  deleteDataset: (id: number) => api.delete<{ deleted: boolean }>(`/datasets/${id}`),
  addSample: (id: number, payload: Partial<DatasetSample> & { file_path: string }) =>
    api.post<DatasetSample>(`/datasets/${id}/samples`, payload),
  fromMaterials: (id: number, materialIds: number[]) =>
    api.post<{ added: number; skipped: number[] }>(`/datasets/${id}/samples/from-materials`, {
      material_ids: materialIds,
    }),
  splitDataset: (id: number) =>
    api.post<{ seed: number; train_count: number; test_count: number }>(`/datasets/${id}/split`),
  exportDataset: (id: number) =>
    api.post<{ files: Record<string, string>; counts: Record<string, number> }>(`/datasets/${id}/export`),

  // ---- 标注 ----
  classify: (payload: {
    file_path: string
    top_k?: number
    method?: 'model' | 'baseline'
    hint?: string
  }) => api.post<ClassifyResult>('/classification/classify', payload),
  classifyStatus: () => api.get<{ trained: boolean; model_path: string }>('/classification/status'),
  trainClassifier: (datasetId: number) =>
    api.post<{ classes: string[]; sample_count: number }>('/classification/train', { dataset_id: datasetId }),

  // ---- MCP / Skill ----
  mcpInfo: () => api.get<Record<string, unknown>>('/mcp'),
  mcpTools: (allowWrite = true) =>
    api.get<{ tools: MCPTool[]; count: number }>('/mcp/tools', { allow_write: allowWrite }),
  mcpCall: (name: string, args: Record<string, unknown>) =>
    api.post<{ isError: boolean; content: Array<{ type: string; text: string }> }>('/mcp/call', {
      name,
      arguments: args,
    }),
  skills: () => api.get<{ skills: SkillMeta[]; count: number }>('/skills'),
  skillDetail: (name: string) => api.get<SkillFull>(`/skills/${encodeURIComponent(name)}`),
  selectSkill: (intent: string, manualSkill?: string) =>
    api.post<SkillSelection>('/skills/select', { intent, manual_skill: manualSkill ?? null }),

  // ---- 工作流 / 发布 ----
  createWorkflow: (workflowId: string, steps: Array<{ id: string; type: string; params?: Record<string, unknown> }>) =>
    api.post<WorkflowRun>('/workflows', { workflow_id: workflowId, steps }),
  workflows: () => api.get<WorkflowRun[]>('/workflows'),
  runWorkflow: (id: string) => api.post<WorkflowRun>(`/workflows/${id}/run`),
  pauseWorkflow: (id: string) => api.post<WorkflowRun>(`/workflows/${id}/pause`),
  resumeWorkflow: (id: string) => api.post<WorkflowRun>(`/workflows/${id}/resume`),
  publishPreview: (platform: string, draft: Record<string, unknown>) =>
    api.post<Record<string, unknown>>('/publish/preview', { platform, draft }),
  createApproval: (draft: Record<string, unknown>) =>
    api.post<PublishApproval>('/publish/approvals', { draft }),
  decideApproval: (id: string, decision: 'approved' | 'rejected') =>
    api.post<{ confirm_token: string | null }>(`/publish/approvals/${id}/decide`, { decision }),
  publishConfirm: (platform: string, draft: Record<string, unknown>, confirmToken: string) =>
    api.post<{ status: string; external_id: string | null }>('/publish/confirm', {
      platform,
      draft,
      confirm_token: confirmToken,
    }),
  publishRecords: () => api.get<PublishRecord[]>('/publish/records'),

  // ---- 指令数据集（LoRA 数据源）----
  instructionDatasets: () => api.get<InstructionDataset[]>('/instruction-datasets'),
  createInstructionDataset: (payload: {
    name: string
    domain?: string
    description?: string
    split_seed?: number
    train_ratio?: number
  }) => api.post<InstructionDataset>('/instruction-datasets', payload),
  instructionDetail: (name: string) =>
    api.get<InstructionDataset & { examples: Array<Record<string, string>> }>(
      `/instruction-datasets/${encodeURIComponent(name)}`,
    ),
  importInstructionJsonl: (name: string, content: string) =>
    api.post<{ added: number; total: number }>(
      `/instruction-datasets/${encodeURIComponent(name)}/import`,
      { content },
    ),
  exportInstructionDataset: (name: string) =>
    api.post<{
      train_path: string
      eval_path: string
      train_count: number
      eval_count: number
      seed: number
      format: string
    }>(`/instruction-datasets/${encodeURIComponent(name)}/export`),

  // ---- QLoRA 训练 ----
  loraEnvironment: () => api.get<LoraEnvironment>('/lora/environment'),
  loraPreview: (name: string, cfg: Record<string, unknown>) =>
    api.post<LoraPreview>(`/lora/${encodeURIComponent(name)}/preview`, cfg),
  loraStart: (name: string, cfg: Record<string, unknown>) =>
    api.post<{ started: boolean; pid?: number; returncode?: number; reason?: string }>(
      `/lora/${encodeURIComponent(name)}/start`,
      cfg,
    ),
  loraStatus: (name: string) =>
    api.get<{ trained: boolean; summary: Record<string, unknown> | null; log_steps: number }>(
      `/lora/${encodeURIComponent(name)}/status`,
    ),
  loraEvals: () => api.get<LoraEval[]>('/lora/evaluations'),
  saveLoraEval: (name: string, payload: Omit<LoraEval, 'delta'>) =>
    api.post<LoraEval>(`/lora/${encodeURIComponent(name)}/evaluations`, payload),
}
