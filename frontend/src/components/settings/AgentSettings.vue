<script setup lang="ts">
/**
 * AI 创作设置：全能模型（剧本/分镜）+ 图片模型（分镜配图）+ 渲染环境
 *
 * 两套模型各自独立配置：全能模型走 Anthropic 原生或 OpenAI 兼容协议，
 * 图片模型走 OpenAI Images 兼容协议。切换服务商会自动带出默认地址与模型名。
 */
import { computed, onMounted, ref } from 'vue'
import type { AppSettings, AgentCatalog, AgentImageProvider, AgentLLMProvider } from '@/types'
import SettingsSection from './SettingsSection.vue'
import SettingField from './SettingField.vue'

const props = defineProps<{
  model: AppSettings
  disabled?: boolean
}>()

/** 与后端 LLM_PRESETS 保持一致 */
const LLM_PRESETS: Record<AgentLLMProvider, { base: string; model: string; label: string }> = {
  anthropic: { base: 'https://api.anthropic.com/v1', model: 'claude-opus-4-1', label: 'Anthropic（Claude）' },
  openai: { base: 'https://api.openai.com/v1', model: 'gpt-4.1', label: 'OpenAI' },
  deepseek: { base: 'https://api.deepseek.com/v1', model: 'deepseek-chat', label: 'DeepSeek' },
  moonshot: { base: 'https://api.moonshot.cn/v1', model: 'kimi-k2-0905-preview', label: '月之暗面 Kimi' },
  dashscope: {
    base: 'https://dashscope.aliyuncs.com/compatible-mode/v1',
    model: 'qwen-max',
    label: '阿里通义千问',
  },
  zhipu: { base: 'https://open.bigmodel.cn/api/paas/v4', model: 'glm-4.6', label: '智谱 GLM' },
  custom: { base: '', model: '', label: '自定义（OpenAI 兼容）' },
}

const IMAGE_PRESETS: Record<AgentImageProvider, { base: string; model: string; size: string; label: string }> = {
  openai: { base: 'https://api.openai.com/v1', model: 'gpt-image-1', size: '1536x1024', label: 'OpenAI' },
  dashscope: {
    base: 'https://dashscope.aliyuncs.com/compatible-mode/v1',
    model: 'wanx2.1-t2i-turbo',
    size: '1280*720',
    label: '阿里通义万相',
  },
  siliconflow: {
    base: 'https://api.siliconflow.cn/v1',
    model: 'Kwai-Kolors/Kolors',
    size: '1024x576',
    label: '硅基流动',
  },
  custom: { base: '', model: '', size: '1024x1024', label: '自定义（OpenAI 兼容）' },
}

const llmProviders = computed(() =>
  (Object.keys(LLM_PRESETS) as AgentLLMProvider[]).map((value) => ({
    value,
    label: LLM_PRESETS[value].label,
  })),
)

const imageProviders = computed(() =>
  (Object.keys(IMAGE_PRESETS) as AgentImageProvider[]).map((value) => ({
    value,
    label: IMAGE_PRESETS[value].label,
  })),
)

const imageSizes = ['1536x1024', '1024x1024', '1024x1536', '1280*720', '1024*1024', '1024x576']

/** 可空字符串项：留空写回 null 表示走内置换算 */
function nullable(key: keyof AppSettings) {
  return computed<string>({
    get: () => (props.model[key] as string | null) ?? '',
    set: (v: string) => {
      props.model[key] = v.trim() === '' ? null : v.trim()
    },
  })
}

const llmBaseUrl = nullable('agent.llm_base_url')
const llmApiKey = nullable('agent.llm_api_key')
const imageBaseUrl = nullable('agent.image_base_url')
const imageApiKey = nullable('agent.image_api_key')
const knowledgeDirs = nullable('agent.knowledge_dirs')
const nodePath = nullable('agent.node_path')
const npmPath = nullable('agent.npm_path')
const npmRegistry = nullable('agent.npm_registry')
const remotionDir = nullable('agent.remotion_dir')

const llmProvider = computed<AgentLLMProvider>({
  get: () => (props.model['agent.llm_provider'] as AgentLLMProvider) || 'anthropic',
  set: (v) => {
    props.model['agent.llm_provider'] = v
    const preset = LLM_PRESETS[v]
    // 切换服务商时带上默认地址与模型，避免用户面对空白输入框
    props.model['agent.llm_base_url'] = preset.base || null
    props.model['agent.llm_model'] = preset.model
  },
})

const imageProvider = computed<AgentImageProvider>({
  get: () => (props.model['agent.image_provider'] as AgentImageProvider) || 'openai',
  set: (v) => {
    props.model['agent.image_provider'] = v
    const preset = IMAGE_PRESETS[v]
    props.model['agent.image_base_url'] = preset.base || null
    props.model['agent.image_model'] = preset.model
    props.model['agent.image_size'] = preset.size
  },
})

const llmReady = computed(
  () => Boolean(props.model['agent.llm_api_key']) && Boolean(props.model['agent.llm_model']),
)
const imageReady = computed(
  () =>
    Boolean(props.model['agent.image_model']) &&
    (Boolean(props.model['agent.image_api_key']) ||
      (Boolean(props.model['agent.image_reuse_llm_key']) && Boolean(props.model['agent.llm_api_key']))),
)

const renderStatus = ref<{
  node_version?: string | null
  deps_installed?: boolean
  browser?: string | null
  ready: boolean
} | null>(null)

/** 助手可用工具清单（用于展示它能做什么，也让用户确认写权限范围） */
const catalog = ref<AgentCatalog | null>(null)

async function loadRenderStatus() {
  const { agentApi } = await import('@/api')
  try {
    const caps = await agentApi.capabilities(true)
    renderStatus.value = caps.render
  } catch {
    renderStatus.value = null
  }
  try {
    catalog.value = await agentApi.catalog()
  } catch {
    catalog.value = null
  }
}

onMounted(() => {
  void loadRenderStatus()
})
</script>

<template>
  <SettingsSection
    id="agent"
    title="AI 创作"
    description="智能成片需要两套模型：全能模型负责写剧本与拆分镜，图片模型负责把分镜画出来；渲染由本机 Node + Remotion 完成。"
  >
    <template #actions>
      <el-button size="small" :disabled="disabled" @click="loadRenderStatus">刷新环境</el-button>
    </template>

    <div class="agent-block">
      <header class="agent-block__head">
        <h4>全能模型</h4>
        <span class="agent-badge" :class="{ 'is-ok': llmReady }">{{ llmReady ? '已配置' : '待配置' }}</span>
      </header>
      <p class="agent-block__desc">
        负责「自然语言 → 剧本 → 分镜」。推荐用 Claude Opus 这类长上下文模型，分镜质量和字段稳定性最好。
      </p>

      <SettingField label="服务商" hint="切换后会自动带出该服务商的默认接口地址与模型名。">
        <el-select v-model="llmProvider" :disabled="disabled" style="width: 100%">
          <el-option v-for="p in llmProviders" :key="p.value" :label="p.label" :value="p.value" />
        </el-select>
      </SettingField>

      <SettingField label="Base URL" hint="Anthropic 填 https://api.anthropic.com/v1；OpenAI 兼容端点通常以 /v1 结尾。">
        <el-input v-model="llmBaseUrl" :disabled="disabled" placeholder="https://api.anthropic.com/v1" />
      </SettingField>

      <SettingField label="API Key">
        <el-input
          v-model="llmApiKey"
          :disabled="disabled"
          type="password"
          show-password
          placeholder="sk-..."
        />
      </SettingField>

      <SettingField label="模型 ID" hint="如 claude-opus-4-1 / deepseek-chat / qwen-max。">
        <el-input v-model="model['agent.llm_model']" :disabled="disabled" placeholder="claude-opus-4-1" />
      </SettingField>

      <SettingField label="最大输出 Token" hint="剧本与分镜都要长输出，建议不低于 4096。">
        <el-input-number
          v-model="model['agent.llm_max_tokens']"
          :disabled="disabled"
          :min="512"
          :max="32000"
          :step="512"
          controls-position="right"
          style="width: 180px"
        />
      </SettingField>

      <SettingField label="温度" hint="0 更稳定（字段不易跑偏），1 更有创意。分镜场景建议 0.6~0.8。">
        <el-slider v-model="model['agent.llm_temperature']" :min="0" :max="2" :step="0.1" show-input :disabled="disabled" />
      </SettingField>
    </div>

    <div class="agent-block">
      <header class="agent-block__head">
        <h4>图片模型</h4>
        <span class="agent-badge" :class="{ 'is-ok': imageReady }">{{ imageReady ? '已配置' : '待配置' }}</span>
      </header>
      <p class="agent-block__desc">
        负责把每个镜头的画面描述画成图。未配置时会自动降级为纯文字排版，成片仍可生成。
      </p>

      <SettingField label="服务商">
        <el-select v-model="imageProvider" :disabled="disabled" style="width: 100%">
          <el-option v-for="p in imageProviders" :key="p.value" :label="p.label" :value="p.value" />
        </el-select>
      </SettingField>

      <SettingField label="Base URL">
        <el-input v-model="imageBaseUrl" :disabled="disabled" placeholder="https://api.openai.com/v1" />
      </SettingField>

      <SettingField label="API Key">
        <el-input v-model="imageApiKey" :disabled="disabled" type="password" show-password placeholder="sk-..." />
      </SettingField>

      <SettingField label="模型 ID" hint="如 gpt-image-1 / wanx2.1-t2i-turbo / Kolors。">
        <el-input v-model="model['agent.image_model']" :disabled="disabled" />
      </SettingField>

      <SettingField label="出图尺寸" hint="竖屏成片建议 1024x1536；含 * 的写法用于通义万相。">
        <el-select v-model="model['agent.image_size']" :disabled="disabled" filterable allow-create style="width: 100%">
          <el-option v-for="s in imageSizes" :key="s" :label="s" :value="s" />
        </el-select>
      </SettingField>

      <SettingField label="复用全能模型密钥" hint="很多中转站两套模型共用一把 Key，开启后图片模型不必单独填。">
        <el-switch v-model="model['agent.image_reuse_llm_key']" :disabled="disabled" />
      </SettingField>
    </div>

    <div class="agent-block">
      <header class="agent-block__head">
        <h4>渲染环境</h4>
        <span class="agent-badge" :class="{ 'is-ok': renderStatus?.ready }">
          {{ renderStatus?.ready ? '就绪' : '未就绪' }}
        </span>
      </header>
      <p class="agent-block__desc">
        成片由 Remotion 逐帧渲染。安装包已内置 Node 运行时；首次使用会自动下载渲染依赖（约 2~5 分钟，需联网）。
      </p>

      <div class="env-grid">
        <div class="env-item">
          <span class="env-item__label">Node</span>
          <span class="env-item__value mono">{{ renderStatus?.node_version || '未检测到' }}</span>
        </div>
        <div class="env-item">
          <span class="env-item__label">渲染依赖</span>
          <span class="env-item__value">{{ renderStatus?.deps_installed ? '已安装' : '首次使用时自动安装' }}</span>
        </div>
        <div class="env-item">
          <span class="env-item__label">浏览器</span>
          <span class="env-item__value">{{ renderStatus?.browser ? '已找到本地 Chrome/Edge' : '将由 Remotion 自动下载' }}</span>
        </div>
      </div>

      <SettingField label="Node 路径" hint="留空自动从 PATH 查找，一般无需填写。">
        <el-input v-model="nodePath" :disabled="disabled" placeholder="自动探测" />
      </SettingField>

      <SettingField label="npm 路径" hint="留空自动探测；Windows 通常是 npm.cmd。">
        <el-input v-model="npmPath" :disabled="disabled" placeholder="自动探测" />
      </SettingField>

      <SettingField label="npm 源" hint="安装渲染依赖时使用，默认国内镜像以加快下载；留空则跟随系统 npm 配置。">
        <el-input v-model="npmRegistry" :disabled="disabled" placeholder="https://registry.npmmirror.com" />
      </SettingField>

      <SettingField label="渲染工程目录" hint="留空使用 数据目录/agent/remotion，依赖安装在这个目录里。">
        <el-input v-model="remotionDir" :disabled="disabled" placeholder="自动使用数据目录" />
      </SettingField>
    </div>
    <div class="agent-block">
      <header class="agent-block__head">
        <h4>助手与外部接入</h4>
        <span class="agent-badge" :class="{ 'is-ok': model['agent.allow_write_tools'] }">
          {{ model['agent.allow_write_tools'] ? '可执行操作' : '只读模式' }}
        </span>
      </header>
      <p class="agent-block__desc">
        助手通过工具直接操作工作台：查素材、建下载、跑转码补帧、看成片任务。
        关掉写权限后只剩查询类工具——适合只想让它「答」、不想让它「动手」的时候。
      </p>

      <SettingField
        label="允许执行写操作"
        hint="下载、导入、跑工具、提交成片都算写操作。删除类操作永远不会被执行。"
      >
        <el-switch v-model="model['agent.allow_write_tools']" :disabled="disabled" />
      </SettingField>

      <SettingField
        label="额外知识库目录"
        hint="可选。多个目录用分号分隔，放进 .md 文件后会和内置说明书一起被检索，比如你自己的命名规范、选题库。"
      >
        <el-input v-model="knowledgeDirs" :disabled="disabled" placeholder="D:/我的文档/工作台笔记" />
      </SettingField>

      <div v-if="catalog" class="tool-chips">
        <span
          v-for="t in catalog.tools"
          :key="t.name"
          class="tool-chip"
          :class="{ 'is-write': t.write }"
          :title="t.description"
        >
          {{ t.title }}<em>{{ t.write ? '写' : '读' }}</em>
        </span>
      </div>
      <p v-if="catalog" class="agent-block__desc">
        共 {{ catalog.tools.length }} 个工具、{{ catalog.knowledge.length }} 篇内置说明。
      </p>

      <div class="mcp-box">
        <div class="mcp-box__head">外部 MCP 客户端（Claude Desktop / Cursor / Windsurf）</div>
        <p class="mcp-box__desc">
          工作台同时是一个 MCP 服务器：把下面的配置粘到客户端里，别的 Agent 也能连上来操作同一份数据。
        </p>
        <code class="mcp-box__code">python backend/mcp_server.py --print-config</code>
      </div>
    </div>
  </SettingsSection>
</template>

<style scoped>
.agent-block {
  padding: var(--sp-2) 0 var(--sp-4);
}

.agent-block + .agent-block {
  border-top: 1px solid var(--border-light);
  padding-top: var(--sp-4);
}

.agent-block__head {
  display: flex;
  align-items: center;
  gap: 10px;
}

.agent-block__head h4 {
  margin: 0;
  font-size: 13.5px;
  font-weight: 700;
}

.agent-block__desc {
  margin: 4px 0 var(--sp-2);
  font-size: 12.5px;
  line-height: 1.6;
  color: var(--text-muted);
}

.agent-badge {
  padding: 1px 8px;
  border-radius: var(--r-full);
  background: var(--bg-surface-2, #f3f4f6);
  color: var(--text-muted);
  font-size: 11px;
}

.agent-badge.is-ok {
  background: rgba(34, 197, 94, 0.12);
  color: #16a34a;
}

.env-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
  gap: 10px;
  margin: var(--sp-3) 0;
}

.env-item {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 10px 12px;
  border: 1px solid var(--border-light);
  border-radius: var(--r-md, 10px);
}

.env-item__label {
  font-size: 11.5px;
  color: var(--text-muted);
}

.env-item__value {
  font-size: 13px;
  font-weight: 600;
}

.mono {
  font-family: var(--font-mono, ui-monospace, monospace);
  font-size: 12px;
}
.tool-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin: var(--sp-3) 0 6px;
}

.tool-chip {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 3px 9px;
  border: 1px solid var(--border-light);
  border-radius: var(--r-full);
  background: var(--bg-surface-2, #f6f7f9);
  color: var(--text-secondary);
  font-size: 11.5px;
  cursor: help;
}

.tool-chip em {
  font-style: normal;
  padding: 0 4px;
  border-radius: 4px;
  background: rgba(99, 102, 241, 0.1);
  color: var(--brand-primary, #6366f1);
  font-size: 10px;
}

.tool-chip.is-write em {
  background: rgba(245, 158, 11, 0.16);
  color: #b45309;
}

.mcp-box {
  margin-top: var(--sp-3);
  padding: 12px 14px;
  border: 1px dashed var(--border-light);
  border-radius: var(--r-md, 10px);
}

.mcp-box__head {
  font-size: 12.5px;
  font-weight: 600;
}

.mcp-box__desc {
  margin: 4px 0 8px;
  font-size: 12px;
  line-height: 1.6;
  color: var(--text-muted);
}

.mcp-box__code {
  display: block;
  padding: 8px 10px;
  border-radius: 8px;
  background: var(--bg-surface-2, #f3f4f6);
  font-family: var(--font-mono, ui-monospace, monospace);
  font-size: 11.5px;
  color: var(--text-secondary);
  user-select: all;
  word-break: break-all;
}
</style>
