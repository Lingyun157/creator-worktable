<script setup lang="ts">
/**
 * 结构化 Cookie 输入：每个 cookie 字段一个输入框，直接填值即可，
 * 不必再手动拼 `SESSDATA=…; bili_jct=…` 整段字符串。
 *
 * - 支持 Header / Netscape / JSON 三种整段格式的「粘贴自动拆分」；
 * - 未在字段清单里出现的额外 cookie 会原样保留，序列化时一并写回，
 *   避免丢字段导致登录态失效；
 * - 值默认以密码框显示，可点眼睛切换明文。
 */
import { onMounted, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import type { CookieField } from './cookie-types'

const props = defineProps<{
  modelValue: string | null
  fields: CookieField[]
  disabled?: boolean
  /** 获取指引文案 */
  guide?: string
}>()

const emit = defineEmits<{ 'update:modelValue': [value: string] }>()

const values = ref<Record<string, string>>({})
const extras = ref<Record<string, string>>({})
const advanced = ref(false)
const rawPaste = ref('')

/** 上一次由本组件序列化出去的值，用于避免外部回写触发重复解析 */
let lastEmitted = ''

const knownKeys = () => new Set(props.fields.map((f) => f.key))

/** 合法 cookie 名（字母数字与 _ - .），用于剔除粘贴时带进来的引号/大括号等脏字符 */
const KEY_RE = /^[A-Za-z0-9_\-.]+$/

function cleanKey(raw: string): string {
  const k = raw.trim().replace(/^["'{}[\]]+|["'{}[\]]+$/g, '').trim()
  return KEY_RE.test(k) ? k : ''
}

function cleanValue(raw: string): string {
  return raw.trim().replace(/^["']+|["']+$/g, '').trim()
}

/** 只去掉 `Cookie:` 前缀与整段成对引号（不动 []/{}，那是 JSON 语法） */
function stripQuotes(text: string): string {
  let t = text.trim().replace(/^(?:set-cookie|cookie)\s*:\s*/i, '').trim()
  for (const q of ['"', "'"]) {
    if (t.length >= 2 && t.startsWith(q) && t.endsWith(q)) t = t.slice(1, -1).trim()
  }
  return t
}

/** 去掉外层包装：`Cookie:` 前缀、成对引号，以及误粘进来的花括号/方括号（仅用于非 JSON） */
function unwrap(text: string): string {
  let t = stripQuotes(text)
  let changed = true
  while (changed && t.length >= 2) {
    changed = false
    for (const [open, close] of [
      ['{', '}'],
      ['[', ']'],
    ]) {
      if (t.startsWith(open) && t.endsWith(close)) {
        t = t.slice(1, -1).trim()
        changed = true
      }
    }
  }
  return t
}

/** 把任意受支持的 cookie 文本解析成 { 已知字段, 额外字段 } */
function parseRaw(raw: string | null): { known: Record<string, string>; extra: Record<string, string> } {
  const known: Record<string, string> = {}
  const extra: Record<string, string> = {}
  const source = (raw ?? '').trim()
  if (!source) return { known, extra }

  let pairs: Record<string, string> = {}

  // JSON 数组 / JSON 对象：必须在解包装之前尝试，否则 []/{} 会被当成脏字符剥掉
  for (const candidate of [source, stripQuotes(source)]) {
    if (!candidate.startsWith('[') && !candidate.startsWith('{')) continue
    try {
      const parsed = JSON.parse(candidate)
      if (Array.isArray(parsed)) {
        for (const it of parsed) {
          if (!it || typeof it !== 'object') continue
          const name = it.name ?? it.Name
          const value = it.value ?? it.Value
          if (name != null && value != null) {
            const k = cleanKey(String(name))
            if (k) pairs[k] = cleanValue(String(value))
          }
        }
      } else if (parsed && typeof parsed === 'object') {
        for (const [k, v] of Object.entries(parsed as Record<string, unknown>)) {
          if (v == null || typeof v === 'object') continue
          const ck = cleanKey(k)
          if (ck) pairs[ck] = cleanValue(String(v))
        }
      }
    } catch {
      /* 非法 JSON 忽略，继续按其它格式尝试 */
    }
    if (Object.keys(pairs).length) break
  }

  const text = unwrap(source)
  if (!text) return { known, extra }

  // Netscape 文本
  if (!Object.keys(pairs).length && (text.includes('# Netscape') || text.includes('\t'))) {
    for (const line of text.split(/\r?\n/)) {
      const t = line.trim()
      if (!t || t.startsWith('#')) continue
      const parts = t.split('\t')
      if (parts.length >= 7) {
        const k = cleanKey(parts[5] ?? '')
        if (k) pairs[k] = cleanValue(parts[6] ?? '')
      }
    }
  }

  // Header 字符串（兼容中文分号与换行分隔）
  if (!Object.keys(pairs).length) {
    for (const seg of text.replace(/；/g, ';').split(/[;\r\n]+/)) {
      const s = seg.trim()
      const i = s.indexOf('=')
      if (i <= 0) continue
      const k = cleanKey(s.slice(0, i))
      if (k) pairs[k] = cleanValue(s.slice(i + 1))
    }
  }

  const ks = knownKeys()
  for (const [k, v] of Object.entries(pairs)) {
    if (!v) continue
    if (ks.has(k)) known[k] = v
    else extra[k] = v
  }
  return { known, extra }
}

/** 应用外部值（首次挂载 / 设置被外部更新时） */
function applyExternal(raw: string | null) {
  const { known, extra } = parseRaw(raw)
  const next: Record<string, string> = {}
  for (const f of props.fields) next[f.key] = known[f.key] ?? ''
  values.value = next
  extras.value = extra
}

/** 把当前各字段拼回 `k=v; k=v` 字符串 */
function serialize() {
  const parts: string[] = []
  for (const f of props.fields) {
    const v = (values.value[f.key] ?? '').trim()
    if (v) parts.push(`${f.key}=${v}`)
  }
  for (const [k, v] of Object.entries(extras.value)) {
    if (v) parts.push(`${k}=${v}`)
  }
  const out = parts.join('; ')
  lastEmitted = out
  emit('update:modelValue', out)
}

/** 高级：粘贴整段后解析填入 */
function applyPaste() {
  const raw = rawPaste.value.trim()
  if (!raw) {
    ElMessage.warning('请先粘贴整段 Cookie')
    return
  }
  const { known, extra } = parseRaw(raw)
  const filled = Object.keys(known).length + Object.keys(extra).length
  if (!filled) {
    ElMessage.warning('未能识别出有效的 Cookie 字段')
    return
  }
  for (const f of props.fields) {
    if (known[f.key]) values.value[f.key] = known[f.key]
  }
  extras.value = { ...extras.value, ...extra }
  rawPaste.value = ''
  advanced.value = false
  serialize()
  ElMessage.success(`已识别并填入 ${filled} 项`)
}

watch(
  () => props.modelValue,
  (v) => {
    const s = v ?? ''
    if (s === lastEmitted) return
    applyExternal(v)
  },
)

onMounted(() => applyExternal(props.modelValue))
</script>

<template>
  <div class="ck">
    <div class="ck-grid">
      <label v-for="f in fields" :key="f.key" class="ck-item">
        <span class="ck-label">
          {{ f.label }}<em v-if="f.required" class="ck-req">*</em>
        </span>
        <el-input
          v-model="values[f.key]"
          type="password"
          show-password
          :disabled="disabled"
          :placeholder="f.placeholder || '粘贴该字段的值'"
          @input="serialize"
        />
        <span v-if="f.hint" class="ck-hint">{{ f.hint }}</span>
      </label>
    </div>

    <button class="ck-toggle" type="button" :disabled="disabled" @click="advanced = !advanced">
      {{ advanced ? '收起整段粘贴' : '直接粘贴整段 Cookie（自动拆分）' }}
    </button>

    <div v-if="advanced" class="ck-advanced">
      <el-input
        v-model="rawPaste"
        type="textarea"
        :rows="3"
        :disabled="disabled"
        placeholder="例：SESSDATA=…; bili_jct=…（也兼容浏览器导出的 Netscape / JSON 格式）"
      />
      <el-button size="small" type="primary" :disabled="disabled" @click="applyPaste">
        解析并填入
      </el-button>
    </div>

    <p v-if="guide" class="ck-guide">{{ guide }}</p>
  </div>
</template>

<style scoped>
.ck {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.ck-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(220px, 1fr));
  gap: 10px 14px;
}

.ck-item {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.ck-label {
  font-size: 12px;
  font-weight: 600;
  letter-spacing: 0.01em;
  color: var(--text-secondary);
}

.ck-req {
  margin-left: 2px;
  font-style: normal;
  color: var(--brand-primary, #ff7a45);
}

.ck-hint {
  font-size: 11px;
  color: var(--text-muted);
}

.ck-toggle {
  align-self: flex-start;
  padding: 0;
  border: none;
  background: none;
  color: var(--brand-primary, #ff7a45);
  font-family: inherit;
  font-size: 12px;
  cursor: pointer;
  transition: opacity var(--dur-fast, 0.15s) ease;
}

.ck-toggle:hover {
  opacity: 0.75;
}

.ck-toggle:disabled {
  cursor: not-allowed;
  opacity: 0.5;
}

.ck-advanced {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 8px;
}

.ck-guide {
  margin: 0;
  font-size: 12px;
  line-height: 1.6;
  color: var(--text-muted);
}
</style>
