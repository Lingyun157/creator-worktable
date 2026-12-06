<script setup lang="ts">
/**
 * 工具与依赖设置 + 依赖检测（API.md 附录 tools.* / 5.1 GET /system/health）
 */
import { computed, onMounted, ref } from 'vue'
import { useSettingStore } from '@/stores'
import type { AppSettings } from '@/types'
import { maskPath } from '@/utils/format'
import EmptyState from '@/components/EmptyState.vue'
import PathInput from '@/components/PathInput.vue'
import SettingsSection from './SettingsSection.vue'
import SettingField from './SettingField.vue'

const props = defineProps<{
  model: AppSettings
  disabled?: boolean
}>()

const settingStore = useSettingStore()
const detecting = ref(false)

/** 可空路径项：留空写回 null 表示自动探测 PATH */
function nullable(
  key: 'tools.ffmpeg_path' | 'tools.yt_dlp_path' | 'tools.douyin_cli_path',
) {
  return computed<string>({
    get: () => (props.model[key] as string | null) ?? '',
    set: (v: string) => {
      props.model[key] = v.trim() === '' ? null : v
    },
  })
}

const ffmpegPath = nullable('tools.ffmpeg_path')
const ytDlpPath = nullable('tools.yt_dlp_path')
const douyinCliPath = nullable('tools.douyin_cli_path')

const subtitleModels = [
  { value: 'tiny', label: 'tiny（最快，精度最低）' },
  { value: 'base', label: 'base（默认）' },
  { value: 'small', label: 'small（平衡）' },
  { value: 'medium', label: 'medium（更准，更慢）' },
  { value: 'large', label: 'large（最准，显存占用高）' },
]

const dependencies = computed(() => settingStore.health?.dependencies ?? [])

async function refresh() {
  detecting.value = true
  try {
    await settingStore.loadHealth()
  } finally {
    detecting.value = false
  }
}

onMounted(() => {
  if (!settingStore.health) void refresh()
})
</script>

<template>
  <SettingsSection
    id="tools"
    title="工具与依赖"
    description="ffmpeg / yt-dlp 等外部依赖的探测结果与路径配置，留空表示自动探测系统 PATH。"
  >
    <template #actions>
      <el-button size="small" :loading="detecting" @click="refresh">重新检测</el-button>
    </template>

    <el-alert
      v-if="settingStore.mockMode"
      class="mock-alert"
      type="warning"
      :closable="false"
      title="当前运行在模拟模式"
      description="未检测到可用的下载依赖，下载与解析返回的是结构化示例数据，不会真正落盘。配置 yt-dlp 后重新检测即可恢复真实下载。"
    />

    <div v-if="detecting && !dependencies.length" class="dep-loading">
      <el-skeleton :rows="3" animated />
    </div>

    <EmptyState
      v-else-if="!dependencies.length"
      size="small"
      error
      title="依赖检测不可用"
      description="无法获取后端依赖清单，请确认后端服务已启动后重试。"
    >
      <el-button type="primary" size="small" @click="refresh">重新检测</el-button>
    </EmptyState>

    <div v-else class="dep-grid">
      <div
        v-for="dep in dependencies"
        :key="dep.key"
        class="dep-card"
        :class="dep.available ? 'is-ok' : 'is-bad'"
      >
        <div class="dep-card__head">
          <span class="dep-card__name">
            {{ dep.name }}
          </span>
          <el-tag v-if="dep.required" size="small" type="danger" effect="plain">必需</el-tag>
          <el-tag v-else size="small" type="info" effect="plain">可选</el-tag>
        </div>

        <dl class="dep-card__meta">
          <div>
            <dt>版本</dt>
            <dd class="mono">{{ dep.version ?? '未检测到' }}</dd>
          </div>
          <div>
            <dt>路径</dt>
            <dd class="mono ellipsis" :title="dep.path ?? ''">
              {{ dep.path ? maskPath(dep.path) : '—' }}
            </dd>
          </div>
        </dl>

        <p v-if="dep.hint" class="dep-card__hint">{{ dep.hint }}</p>
      </div>
    </div>

    <div class="tool-fields">
      <SettingField label="ffmpeg 路径" tip="API.md 附录：tools.ffmpeg_path">
        <PathInput
          v-model="ffmpegPath"
          mode="file"
          :disabled="disabled"
          placeholder="留空自动探测 PATH，例如 D:\tools\ffmpeg.exe"
        />
      </SettingField>

      <SettingField label="yt-dlp 路径">
        <PathInput
          v-model="ytDlpPath"
          mode="file"
          :disabled="disabled"
          placeholder="留空自动探测 PATH，例如 D:\tools\yt-dlp.exe"
        />
      </SettingField>

      <SettingField label="抖音CLI 路径" hint="抖音开放平台官方 CLI；默认装在 D:\douyin-open-cli，不加入系统 PATH 也可使用。">
        <PathInput
          v-model="douyinCliPath"
          mode="file"
          :disabled="disabled"
          placeholder="D:\douyin-open-cli\bin\douyin-open-cli.exe"
        />
      </SettingField>

      <SettingField label="工具产出目录" hint="格式转换、截取、压缩、字幕等工具的默认输出目录。">
        <PathInput
          v-model="model['tools.output_dir']"
          mode="directory"
          :disabled="disabled"
          placeholder="留空则使用素材目录下的「工具产出」"
        />
      </SettingField>

      <SettingField label="硬件编解码" hint="启用 NVENC / QSV 加速可显著提升转码速度；设备不支持时请保持关闭。">
        <el-switch v-model="model['tools.hardware_accel']" :disabled="disabled" />
      </SettingField>

      <SettingField label="字幕识别模型" hint="Whisper 模型档位，越大越准但耗时更长。">
        <el-select v-model="model['tools.subtitle_model']" :disabled="disabled" class="ctrl-md">
          <el-option
            v-for="item in subtitleModels"
            :key="item.value"
            :label="item.label"
            :value="item.value"
          />
        </el-select>
      </SettingField>
    </div>
  </SettingsSection>
</template>

<style scoped>
.mock-alert {
  margin-bottom: var(--sp-4);
}

.dep-loading {
  margin-bottom: var(--sp-4);
}

.dep-grid {
  display: grid;
  gap: var(--sp-3);
  grid-template-columns: repeat(auto-fill, minmax(268px, 1fr));
  margin-bottom: var(--sp-5);
}

.dep-card {
  padding: var(--sp-3) var(--sp-4);
  border: 1px solid var(--border-base);
  border-radius: var(--r-md);
  background: var(--bg-surface-2);
}
.dep-card.is-bad {
  border-color: var(--accent-rose);
}

.dep-card__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--sp-2);
}

.dep-card__name {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 13.5px;
  font-weight: 600;
  color: var(--text-primary);
}

.dep-card__state {
  font-size: 15px;
}
.dep-card.is-ok .dep-card__state {
  color: var(--accent-emerald);
}
.dep-card.is-bad .dep-card__state {
  color: var(--accent-rose);
}

.dep-card__meta {
  display: flex;
  flex-direction: column;
  gap: 3px;
  margin: var(--sp-2) 0 0;
  font-size: 12px;
}
.dep-card__meta > div {
  display: flex;
  gap: 6px;
  min-width: 0;
}
.dep-card__meta dt {
  flex-shrink: 0;
  color: var(--text-muted);
}
.dep-card__meta dd {
  margin: 0;
  min-width: 0;
  color: var(--text-secondary);
}

.dep-card__hint {
  margin-top: var(--sp-2);
  font-size: 12px;
  line-height: 1.6;
  color: var(--accent-amber);
}

.tool-fields {
  padding-top: var(--sp-2);
  border-top: 1px solid var(--border-light);
}

.ctrl-md {
  width: 260px;
  max-width: 100%;
}
</style>
