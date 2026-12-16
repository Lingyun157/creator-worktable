/** 智能研究工作台类型：数据集、标注、MCP/Skill、工作流与发布门禁。 */

export interface DatasetItem {
  id: number
  name: string
  description: string
  domain: string
  version: string
  split_seed: number
  train_ratio: number
  sample_count: number
  train_count: number
  test_count: number
  unassigned_count: number
  created_at: string | null
}

export interface DatasetSample {
  id: number
  dataset_id: number
  material_id: number | null
  file_path: string
  media_type: string
  domain: string
  labels: string[]
  confidence: number
  label_source: 'auto' | 'manual'
  source_url: string | null
  source_type: string
  split: 'train' | 'test' | 'unassigned'
  note: string
}

export interface DatasetDetail extends DatasetItem {
  samples: DatasetSample[]
}

export interface DatasetStats {
  dataset_count: number
  sample_count: number
  by_domain: Record<string, number>
  by_split: Record<string, number>
}

export interface ClassifyResult {
  labels: string[]
  scores: Record<string, number>
  method: string
  frame_count?: number
  feature_dim: number
}

export interface SkillMeta {
  file: string
  name: string
  summary: string
  domain: string
  risk: string
  triggers: string[]
  tools: string[]
}

export interface SkillFull extends SkillMeta {
  body: string
  estimated_tokens: number
}

export interface SkillSelection {
  selected: string
  mode: string
  source: string
  scores: Record<string, number>
  reasons: string[]
}

export interface MCPTool {
  name: string
  title: string
  description: string
  inputSchema: Record<string, unknown>
  annotations: { readOnlyHint: boolean; destructiveHint: boolean; idempotentHint: boolean }
}

export interface WorkflowRun {
  id: string
  workflow_id: string
  status: string
  current_step: number
  steps: Array<{ id: string; type: string; params?: Record<string, unknown> }>
  step_count: number
  checkpoint_keys: string[]
  checkpoint: Record<string, unknown>
  retry_count: number
  error_message: string | null
  created_at: string | null
}

export interface PublishApproval {
  approval_id: string
  session_id: string
  version: string
  status: string
  draft: Record<string, unknown>
  notice: string
}

export interface PublishRecord {
  id: string
  platform: string
  adapter: string
  status: string
  external_id: string | null
  log: Array<Record<string, unknown>>
  created_at: string | null
}

/** 指令数据集：LoRA 微调的 Alpaca 三元组数据源。 */
export interface InstructionDataset {
  name: string
  domain: string
  description: string
  split_seed: number
  train_ratio: number
  count: number
  domains: Record<string, number>
}

export interface LoraEnvironment {
  ready: boolean
  missing: string[]
  cuda_available: boolean
  gpu: string
  vram_gb: number
  torch_version: string
  reasons: string[]
  install_hint: string
}

export interface LoraPreview {
  environment: LoraEnvironment
  command_text: string
  output_dir: string
  can_run: boolean
}

export interface LoraEval {
  dataset: string
  baseline_model: string
  tuned_model: string
  task: string
  baseline_score: number
  tuned_score: number
  delta: number
  note: string
}
