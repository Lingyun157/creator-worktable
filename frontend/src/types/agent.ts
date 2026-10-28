/**
 * AI 智能成片（Agent）类型
 *
 * 链路：自然语言 → 剧本 → 分镜 → 配图 → Remotion 渲染成 MP4
 */

/** 能力探测出参 */
export interface AgentCapabilities {
  llm: {
    provider: string
    model: string
    base_url: string | null
    configured: boolean
    provider_presets: string[]
  }
  image: {
    provider: string
    model: string
    base_url: string | null
    configured: boolean
    provider_presets: string[]
  }
  render: {
    node?: string | null
    npm?: string | null
    node_version?: string | null
    project_dir?: string
    deps_installed?: boolean
    browser?: string | null
    ready: boolean
    error?: string
  }
  aspects: string[]
  ready: boolean
}

export type AgentAspect = '16:9' | '9:16' | '1:1' | '4:3'

export interface AgentGeneratePayload {
  prompt: string
  duration: number
  aspect: AgentAspect
  style?: string | null
  with_images?: boolean
  add_to_library?: boolean
  title?: string | null
}

export interface AgentSubmitResult {
  task_ids: string[]
  total: number
  queue_position: number
  with_images: boolean
  estimated_seconds: number
  aspect: string
  duration: number
}

/** 剧本阶段产出 */
export interface AgentScriptScene {
  index: number
  heading?: string
  narration?: string
  visual?: string
}

export interface AgentScript {
  title?: string
  logline?: string
  tone?: string
  voice?: string
  scenes: AgentScriptScene[]
}

/** 分镜阶段产出 */
export interface AgentStoryboardScene {
  index: number
  duration: number
  title?: string
  caption?: string
  image_prompt?: string
  motion?: string
  transition?: string
}

export interface AgentStoryboard {
  aspect?: string
  fps?: number
  style_prefix?: string
  theme?: { background?: string; accent?: string; text?: string }
  scenes: AgentStoryboardScene[]
}

export interface AgentRunImage {
  index: number
  name: string
  url: string
}

/** 单次创作的完整中间产物 */
export interface AgentRunResult {
  task_id: string
  prompt: string
  duration: number
  aspect: string
  script: AgentScript | null
  storyboard: AgentStoryboard | null
  images: AgentRunImage[]
  video_path: string | null
  video_url: string | null
}
