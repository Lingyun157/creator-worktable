<script setup lang="ts">
/**
 * 链接输入区：多行粘贴 + 平台能力 chip 行
 * GET /parse/platforms 失败时静默降级（隐藏 chip 行并给出手动重试）
 */
import { computed, onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { parseApi } from '@/api'
import { shortUrl } from './helpers'
import { extractUrls } from '@/utils'
import type { PlatformInfo } from '@/types/download'

const props = defineProps<{
  modelValue: string
  /** 已识别链接数 */
  urlsCount: number
  /** 超出单次上限的条数 */
  overflowCount: number
  maxBatch: number
  parsing: boolean
}>()

const emit = defineEmits<{
  'update:modelValue': [value: string]
  parse: []
  clear: []
}>()

const text = computed({
  get: () => props.modelValue,
  set: (value: string) => emit('update:modelValue', value),
})

const platforms = ref<PlatformInfo[]>([])
const platformsFailed = ref(false)

async function loadPlatforms() {
  platformsFailed.value = false
  try {
    const data = await parseApi.platforms()
    platforms.value = data.platforms ?? []
  } catch {
    platforms.value = []
    platformsFailed.value = true
  }
}

/** 点击示例链接填入输入框（已存在则不重复追加） */
function fillExample(url: string) {
  if (extractUrls(props.modelValue).includes(url)) {
    ElMessage.info('该示例链接已在输入框中')
    return
  }
  emit('update:modelValue', props.modelValue.trim() ? `${props.modelValue.trim()}\n${url}` : url)
}

onMounted(() => {
  void loadPlatforms()
})

defineExpose({ reloadPlatforms: loadPlatforms })
</script>

<template>
  <section class="wt-card lip lip--console">
    <header class="lip__header">
      <div class="lip__heading">
        <span class="lip__eyebrow">PASTE</span>
        <div class="wt-card__title">
          链接粘贴舱
        </div>
      </div>
      <div class="lip__count">
        <template v-if="urlsCount">
          已识别 <b>{{ urlsCount }}</b> 条链接
        </template>
        <span v-else class="text-muted">支持多行粘贴，自动去重</span>
      </div>
    </header>

    <div class="wt-card__body">
      <el-input
        v-model="text"
        class="lip__textarea"
        type="textarea"
        :rows="6"
        resize="none"
        maxlength="20000"
        placeholder="每行一条链接，例如：&#10;https://www.bilibili.com/video/BV1xx411c7mD&#10;https://v.douyin.com/xxxxx/"
      />

      <el-alert
        v-if="overflowCount > 0"
        class="mt-3"
        type="warning"
        :closable="false"
        :title="`单次最多解析 ${maxBatch} 条，已截断为前 ${maxBatch} 条（当前 ${urlsCount} 条）`"
      />

      <div class="lip__actions">
        <el-button type="primary" size="large" :loading="parsing" @click="emit('parse')">
          {{ parsing ? '正在解析…' : '开始解析' }}
        </el-button>
        <el-button size="large" :disabled="parsing" @click="emit('clear')">清空</el-button>
        <span class="text-xs text-muted lip__hint">
          单条链接走 /parse（30s 超时），多条走 /parse/batch（120s 超时，最多 {{ maxBatch }} 条）
        </span>
      </div>

      <div class="lip__platforms">
        <template v-if="platforms.length">
          <span class="lip__platforms-label">支持平台</span>
          <div
            v-for="platform in platforms"
            :key="platform.code"
            class="lip__platform"
            :class="{ 'is-off': !platform.enabled }"
          >
            <span class="lip__platform-name">{{ platform.name }}</span>
            <button
              v-for="example in platform.url_examples.slice(0, 2)"
              :key="example"
              type="button"
              class="lip__example"
              :title="`点击填入：${example}`"
              @click="fillExample(example)"
            >
              {{ shortUrl(example) }}
            </button>
            <span v-if="!platform.enabled" class="lip__platform-off">未启用</span>
          </div>
        </template>

        <div v-else-if="platformsFailed" class="lip__failed">
          <span class="text-xs text-muted">平台能力加载失败，不影响链接解析</span>
          <el-button link type="primary" size="small" @click="loadPlatforms">重试</el-button>
        </div>
      </div>
    </div>
  </section>
</template>

<style scoped>
/* ---------- 大型粘贴舱 ---------- */
.lip--console {
  border-radius: var(--r-xl);
  box-shadow: var(--shadow-md);
}

.lip__header {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: var(--sp-4);
  flex-wrap: wrap;
  padding: var(--sp-5) var(--sp-6) 0;
}

.lip__eyebrow {
  display: block;
  margin-bottom: 2px;
  font-size: 10.5px;
  font-weight: 700;
  letter-spacing: 0.18em;
  color: var(--brand-primary);
}

.lip__count {
  font-size: 12.5px;
  color: var(--text-secondary);
}

.lip__count b {
  color: var(--brand-primary);
  font-size: 15px;
  font-variant-numeric: tabular-nums;
}

.lip--console .wt-card__body {
  padding: var(--sp-4) var(--sp-6) var(--sp-5);
}

.lip__textarea :deep(.el-textarea__inner) {
  min-height: 150px;
  padding: var(--sp-4);
  border-radius: var(--r-lg);
  font-size: 14px;
  line-height: 1.8;
}

.lip__actions {
  display: flex;
  align-items: center;
  gap: var(--sp-3);
  margin-top: var(--sp-4);
  flex-wrap: wrap;
}

.lip__hint {
  margin-left: auto;
}

.lip__platforms {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--sp-2) var(--sp-4);
  margin-top: var(--sp-5);
  padding-top: var(--sp-4);
  border-top: 1px dashed var(--border-base);
}

.lip__platforms-label {
  font-size: 11.5px;
  font-weight: 600;
  letter-spacing: 0.06em;
  color: var(--text-muted);
}

.lip__platform {
  display: flex;
  align-items: center;
  gap: 6px;
}

.lip__platform-name {
  padding: 2px 10px;
  border-radius: var(--r-full);
  background: var(--brand-primary-soft);
  color: var(--brand-primary);
  font-size: 12px;
  font-weight: 500;
}

.lip__platform.is-off .lip__platform-name {
  background: var(--bg-sunken);
  color: var(--text-muted);
}

.lip__example {
  padding: 2px 9px;
  border: 1px solid var(--border-base);
  border-radius: var(--r-full);
  background: var(--bg-surface-2);
  color: var(--text-secondary);
  font-size: 11.5px;
  font-family: 'JetBrains Mono', Consolas, monospace;
  cursor: pointer;
  transition: all var(--dur-fast) var(--ease-out);
}

.lip__example:hover {
  border-color: var(--brand-primary);
  background: var(--brand-primary-soft);
  color: var(--brand-primary);
  transform: translateY(-1px);
}

.lip__platform-off {
  font-size: 11.5px;
  color: var(--text-muted);
}

.lip__failed {
  display: flex;
  align-items: center;
  gap: var(--sp-1);
}
</style>
