<script setup lang="ts">
/**
 * 对话式助手
 *
 * 和「成片」栏目的区别：那边是固定流水线，这边模型自己决定调哪个工具。
 * 每次回复都会带上「用了哪些工具」的轨迹，让用户能核对它到底做了什么，
 * 而不是只看一句「已完成」。
 */
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { agentApi } from '@/api'
import type { AgentCatalog, AgentChatMessage, AgentToolTrace } from '@/types'

const props = defineProps<{ ready: boolean }>()

const messages = ref<AgentChatMessage[]>([])
const input = ref('')
const sending = ref(false)
const catalog = ref<AgentCatalog | null>(null)
const scroller = ref<HTMLElement | null>(null)

const SUGGESTIONS = [
  '我素材库里有多少东西？',
  '最近失败的下载有哪些？为什么失败？',
  '把最新导入的视频补帧到 60fps',
  'B站下载只有 480P 是怎么回事',
]

const allowWrite = computed(() => catalog.value?.allow_write !== false)
const canSend = computed(() => input.value.trim().length > 0 && !sending.value)

/** 只把最近 10 条文本带回后端；工具轨迹不回传，避免上下文膨胀 */
function historyPayload() {
  return messages.value
    .filter((m) => !m.failed)
    .slice(-10)
    .map((m) => ({ role: m.role, content: m.content }))
}

async function send() {
  const text = input.value.trim()
  if (!text || sending.value) return
  if (!props.ready) {
    ElMessage.warning('先到「设置 → AI 创作」配置全能模型')
    return
  }

  const history = historyPayload()
  messages.value.push({ role: 'user', content: text })
  input.value = ''
  sending.value = true
  await scrollToBottom()

  try {
    const res = await agentApi.chat({ message: text, history })
    messages.value.push({
      role: 'assistant',
      content: res.reply,
      tools: res.tool_calls,
      knowledge: res.knowledge,
    })
  } catch (err) {
    const detail = err instanceof Error ? err.message : '请求失败'
    messages.value.push({
      role: 'assistant',
      content: `这次没能完成：${detail}`,
      failed: true,
    })
  } finally {
    sending.value = false
    await scrollToBottom()
  }
}

function onKeydown(event: KeyboardEvent) {
  // Enter 发送，Shift+Enter 换行
  if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) {
    event.preventDefault()
    void send()
  }
}

function useSuggestion(text: string) {
  input.value = text
  void send()
}

function clearAll() {
  messages.value = []
}

async function scrollToBottom() {
  await nextTick()
  const el = scroller.value
  if (el) el.scrollTop = el.scrollHeight
}

watch(() => messages.value.length, scrollToBottom)

onMounted(async () => {
  try {
    catalog.value = await agentApi.catalog()
  } catch {
    catalog.value = null
  }
})

// ---------- 轻量 Markdown ----------

const ESCAPES: Record<string, string> = {
  '&': '&amp;',
  '<': '&lt;',
  '>': '&gt;',
  '"': '&quot;',
  "'": '&#39;',
}

function escapeHtml(text: string) {
  return text.replace(/[&<>"']/g, (ch) => ESCAPES[ch] ?? ch)
}

function inline(text: string) {
  return escapeHtml(text)
    .replace(/`([^`]+)`/g, '<code>$1</code>')
    .replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
}

/** 只支持标题、无序/有序列表、粗体、行内代码——够用且不必引第三方库 */
function renderMarkdown(text: string) {
  const out: string[] = []
  let list: 'ul' | 'ol' | null = null
  const close = () => {
    if (list) {
      out.push(`</${list}>`)
      list = null
    }
  }

  for (const raw of (text || '').split('\n')) {
    const line = raw.trimEnd()
    const ul = /^\s*[-*]\s+(.*)$/.exec(line)
    const ol = /^\s*\d+[.)]\s+(.*)$/.exec(line)
    const heading = /^#{1,4}\s+(.*)$/.exec(line)

    if (ul) {
      if (list !== 'ul') {
        close()
        out.push('<ul>')
        list = 'ul'
      }
      out.push(`<li>${inline(ul[1])}</li>`)
      continue
    }
    if (ol) {
      if (list !== 'ol') {
        close()
        out.push('<ol>')
        list = 'ol'
      }
      out.push(`<li>${inline(ol[1])}</li>`)
      continue
    }
    close()
    if (heading) {
      out.push(`<p class="md-head">${inline(heading[1])}</p>`)
    } else if (!line.trim()) {
      out.push('<div class="md-gap"></div>')
    } else {
      out.push(`<p>${inline(line)}</p>`)
    }
  }
  close()
  return out.join('')
}

function toolTitle(tool: AgentToolTrace) {
  const args = tool.arguments || {}
  const hint = (args.tool as string) || (args.task_id as string) || (args.keyword as string) || ''
  return hint ? `${tool.name} · ${hint}` : tool.name
}
</script>

<template>
  <section class="wt-card chat">
    <header class="chat__head">
      <div class="chat__title">
        <h3>助手</h3>
        <span class="chat__badge" :class="{ 'is-readonly': !allowWrite }">
          {{ allowWrite ? '可执行操作' : '只读模式' }}
        </span>
        <span v-if="catalog" class="chat__meta">
          {{ catalog.tools.length }} 个工具 · {{ catalog.knowledge.length }} 篇说明
        </span>
      </div>
      <el-button v-if="messages.length" text size="small" @click="clearAll">清空对话</el-button>
    </header>

    <div ref="scroller" class="chat__body">
      <div v-if="!messages.length" class="chat__empty">
        <div class="chat__empty-icon">◍</div>
        <p class="chat__empty-title">直接说要做什么，我来操作</p>
        <p class="chat__empty-desc">
          查素材、建下载、跑补帧、看任务进度——都是真实执行，不是演示。
          涉及删除的操作我不会做，需要你手动确认。
        </p>
        <div class="chat__suggestions">
          <button
            v-for="item in SUGGESTIONS"
            :key="item"
            type="button"
            class="chat__suggestion"
            :disabled="sending"
            @click="useSuggestion(item)"
          >
            {{ item }}
          </button>
        </div>
      </div>

      <div v-for="(msg, i) in messages" :key="i" class="msg" :class="`msg--${msg.role}`">
        <div class="msg__avatar">{{ msg.role === 'user' ? '你' : 'AI' }}</div>
        <div class="msg__main">
          <div
            v-if="msg.role === 'assistant'"
            class="msg__bubble msg__bubble--md"
            :class="{ 'is-failed': msg.failed }"
            v-html="renderMarkdown(msg.content)"
          />
          <div v-else class="msg__bubble">{{ msg.content }}</div>

          <details v-if="msg.tools?.length" class="trace">
            <summary class="trace__summary">
              <span class="trace__dot" :class="{ 'is-bad': msg.tools.some((t) => !t.ok) }" />
              调用了 {{ msg.tools.length }} 次工具
              <span class="trace__names">
                {{ [...new Set(msg.tools.map((t) => t.name))].join('、') }}
              </span>
            </summary>
            <ul class="trace__list">
              <li v-for="(tool, k) in msg.tools" :key="k" :class="{ 'is-bad': !tool.ok }">
                <span class="trace__step">{{ tool.step }}</span>
                <span class="trace__name">{{ toolTitle(tool) }}</span>
                <span class="trace__result">{{ tool.ok ? tool.summary : `失败：${tool.summary}` }}</span>
                <span class="trace__time">{{ tool.elapsed_ms }}ms</span>
              </li>
            </ul>
          </details>

          <div v-if="msg.knowledge?.length" class="hits">
            <span class="hits__label">参考</span>
            <span v-for="(hit, k) in msg.knowledge" :key="k" class="hits__item" :title="hit.path">
              {{ hit.path.split(' / ').pop() }}
            </span>
          </div>
        </div>
      </div>

      <div v-if="sending" class="msg msg--assistant">
        <div class="msg__avatar">AI</div>
        <div class="msg__main">
          <div class="msg__bubble typing">
            <span /><span /><span />
          </div>
        </div>
      </div>
    </div>

    <footer class="chat__foot">
      <el-input
        v-model="input"
        type="textarea"
        :autosize="{ minRows: 1, maxRows: 5 }"
        resize="none"
        maxlength="4000"
        placeholder="例如：把素材库里最新的视频裁一个 9:16 封面"
        :disabled="sending"
        @keydown="onKeydown"
      />
      <el-button type="primary" :loading="sending" :disabled="!canSend" @click="send">发送</el-button>
    </footer>
  </section>
</template>

<style scoped>
.chat {
  display: flex;
  flex-direction: column;
  /* 高度由父容器 flex 分配（AgentView 的 .is-chat），这里只兜底 */
  height: 100%;
  min-height: 380px;
  padding: 0;
  overflow: hidden;
}

.chat__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 14px 18px;
  border-bottom: 1px solid var(--border-light);
}

.chat__title {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}

.chat__title h3 {
  margin: 0;
  font-size: 15px;
  font-weight: 700;
}

.chat__badge {
  padding: 2px 8px;
  border-radius: var(--r-full);
  background: rgba(34, 197, 94, 0.12);
  color: #15803d;
  font-size: 11px;
  font-weight: 600;
}

.chat__badge.is-readonly {
  background: rgba(245, 158, 11, 0.14);
  color: #b45309;
}

.chat__meta {
  font-size: 11.5px;
  color: var(--text-muted);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

/* ---------- 消息区 ---------- */
.chat__body {
  flex: 1;
  overflow-y: auto;
  padding: 18px;
  display: flex;
  flex-direction: column;
  gap: 18px;
  scroll-behavior: smooth;
}

.chat__empty {
  margin: auto;
  max-width: 460px;
  text-align: center;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
}

.chat__empty-icon {
  font-size: 30px;
  opacity: 0.45;
  color: var(--text-muted);
}

.chat__empty-title {
  margin: 0;
  font-size: 14px;
  font-weight: 600;
}

.chat__empty-desc {
  margin: 0;
  font-size: 12.5px;
  line-height: 1.7;
  color: var(--text-muted);
}

.chat__suggestions {
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  gap: 8px;
  margin-top: 10px;
}

.chat__suggestion {
  padding: 6px 12px;
  border: 1px dashed var(--border-light);
  border-radius: var(--r-full);
  background: transparent;
  color: var(--text-secondary);
  font-size: 12px;
  cursor: pointer;
  transition: all 0.16s ease;
}

.chat__suggestion:hover:not(:disabled) {
  border-style: solid;
  border-color: var(--brand-primary, #6366f1);
  color: var(--brand-primary, #6366f1);
}

.msg {
  display: flex;
  gap: 10px;
  align-items: flex-start;
}

.msg--user {
  flex-direction: row-reverse;
}

.msg__avatar {
  flex: none;
  width: 26px;
  height: 26px;
  margin-top: 2px;
  border-radius: 8px;
  display: grid;
  place-items: center;
  font-size: 11px;
  font-weight: 700;
  background: var(--bg-surface-2, #f3f4f6);
  color: var(--text-secondary);
}

.msg--assistant .msg__avatar {
  background: linear-gradient(135deg, #6366f1, #a855f7);
  color: #fff;
}

.msg__main {
  min-width: 0;
  max-width: min(760px, 88%);
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.msg--user .msg__main {
  align-items: flex-end;
}

.msg__bubble {
  padding: 10px 14px;
  border-radius: 12px;
  background: var(--bg-surface-2, #f6f7f9);
  font-size: 13px;
  line-height: 1.72;
  color: var(--text-primary);
  white-space: pre-wrap;
  word-break: break-word;
}

.msg--user .msg__bubble {
  background: var(--brand-primary, #6366f1);
  color: #fff;
}

.msg__bubble--md {
  white-space: normal;
}

.msg__bubble--md :deep(p) {
  margin: 0;
}

.msg__bubble--md :deep(.md-gap) {
  height: 6px;
}

.msg__bubble--md :deep(ul),
.msg__bubble--md :deep(ol) {
  margin: 4px 0;
  padding-left: 20px;
}

.msg__bubble--md :deep(li) {
  margin: 2px 0;
}

.msg__bubble--md :deep(.md-head) {
  font-weight: 700;
  margin-top: 4px;
}

.msg__bubble--md :deep(code) {
  padding: 1px 5px;
  border-radius: 4px;
  background: rgba(99, 102, 241, 0.12);
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  font-size: 12px;
  word-break: break-all;
}

.msg__bubble.is-failed {
  background: rgba(239, 68, 68, 0.08);
  color: #b91c1c;
}

/* ---------- 工具轨迹 ---------- */
.trace {
  border: 1px solid var(--border-light);
  border-radius: 10px;
  font-size: 12px;
  overflow: hidden;
}

.trace__summary {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 7px 10px;
  cursor: pointer;
  color: var(--text-secondary);
  list-style: none;
  user-select: none;
}

.trace__summary::-webkit-details-marker {
  display: none;
}

.trace__dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: #22c55e;
  flex: none;
}

.trace__dot.is-bad {
  background: #ef4444;
}

.trace__names {
  color: var(--text-muted);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.trace__list {
  margin: 0;
  padding: 4px 10px 8px;
  list-style: none;
  border-top: 1px dashed var(--border-light);
  display: flex;
  flex-direction: column;
  gap: 5px;
}

.trace__list li {
  display: flex;
  align-items: baseline;
  gap: 6px;
  color: var(--text-secondary);
}

.trace__list li.is-bad {
  color: #b91c1c;
}

.trace__step {
  flex: none;
  width: 16px;
  height: 16px;
  border-radius: 50%;
  background: var(--bg-surface-2, #f3f4f6);
  color: var(--text-muted);
  font-size: 10px;
  display: grid;
  place-items: center;
}

.trace__name {
  flex: none;
  font-weight: 600;
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  font-size: 11.5px;
}

.trace__result {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: var(--text-muted);
}

.trace__time {
  flex: none;
  color: var(--text-muted);
  font-variant-numeric: tabular-nums;
}

/* ---------- 知识命中 ---------- */
.hits {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}

.hits__label {
  font-size: 11px;
  color: var(--text-muted);
}

.hits__item {
  padding: 1px 8px;
  border-radius: var(--r-full);
  background: var(--bg-surface-2, #f3f4f6);
  color: var(--text-muted);
  font-size: 11px;
  cursor: help;
}

/* ---------- 输入区 ---------- */
.chat__foot {
  display: flex;
  align-items: flex-end;
  gap: 10px;
  padding: 12px 18px 16px;
  border-top: 1px solid var(--border-light);
}

.chat__foot :deep(.el-textarea__inner) {
  border-radius: 10px;
  font-size: 13px;
  line-height: 1.6;
}

.chat__foot :deep(.el-button) {
  height: 38px;
  padding: 0 20px;
}

/* 打字动画 */
.typing {
  display: inline-flex;
  gap: 4px;
  align-items: center;
  padding: 14px;
}

.typing span {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--text-muted);
  animation: typing 1.2s infinite ease-in-out;
}

.typing span:nth-child(2) {
  animation-delay: 0.15s;
}

.typing span:nth-child(3) {
  animation-delay: 0.3s;
}

@keyframes typing {
  0%,
  60%,
  100% {
    opacity: 0.25;
    transform: translateY(0);
  }
  30% {
    opacity: 1;
    transform: translateY(-3px);
  }
}
</style>
