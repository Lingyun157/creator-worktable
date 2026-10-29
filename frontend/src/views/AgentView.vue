<script setup lang="ts">
/**
 * AI 智能成片（Agent）
 *
 * 一句话需求 → 剧本 → 分镜 → 配图 → Remotion 渲染成片。
 *
 * 页面把长链路拆成三个可观察的阶段：参数区、进度区、产物区。
 * 任务走任务中心异步执行，这里只负责提交与轮询展示，关掉页面任务也会继续跑。
 */
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { agentApi, taskApi } from '@/api'
import AgentChat from '@/components/agent/AgentChat.vue'
import AgentEditPanel from '@/components/agent/AgentEditPanel.vue'
import PageHeader from '@/components/PageHeader.vue'
import type { AgentAspect, AgentCapabilities, AgentRunResult, Task } from '@/types'

/** 三个栏目：一句话出片 / 用自己的素材剪 / 对话式操作 */
const tab = ref<'video' | 'edit' | 'chat'>('video')

const caps = ref<AgentCapabilities | null>(null)
const capsLoading = ref(true)

const prompt = ref('')
const duration = ref(30)
const aspect = ref<AgentAspect>('16:9')
const style = ref('')
const withImages = ref(true)

const submitting = ref(false)
const taskId = ref<string | null>(null)
const task = ref<Task | null>(null)
const run = ref<AgentRunResult | null>(null)

let timer: number | null = null

const ASPECTS: { value: AgentAspect; label: string; hint: string }[] = [
  { value: '16:9', label: '横屏 16:9', hint: 'B站 / YouTube' },
  { value: '9:16', label: '竖屏 9:16', hint: '抖音 / 小红书' },
  { value: '1:1', label: '方形 1:1', hint: '朋友圈 / 封面' },
  { value: '4:3', label: '经典 4:3', hint: '老片质感' },
]

const PRESET_PROMPTS = [
  '做一条 30 秒的赛博朋克风格短片，讲一个深夜还在加班的程序员，最后决定关掉电脑去看日出',
  '把「为什么天空是蓝色的」讲成一条科普短视频，面向中学生，节奏轻快',
  '为一个手冲咖啡品牌做 15 秒竖屏广告，冷色调，强调仪式感和专注',
]

const running = computed(() => {
  const s = task.value?.status
  return s === 'running' || s === 'queued' || s === 'pending' || s === 'paused'
})

const finished = computed(() => task.value?.status === 'success')
const failed = computed(() => task.value?.status === 'failed' || task.value?.status === 'canceled')

const stageText = computed(() => {
  if (!task.value) return '等待开始'
  if (failed.value) return task.value.error_message || '任务失败'
  if (finished.value) return '已完成'
  const p = task.value.progress ?? 0
  if (p < 5) return '正在准备创作环境'
  if (p < 18) return '正在创作剧本'
  if (p < 30) return '正在拆分镜'
  if (p < 70) return '正在生成分镜配图'
  if (p < 99) return '正在渲染成片'
  return '正在收尾'
})

const available = computed(() => caps.value?.ready === true)
const aspecRatio = computed(() => {
  const map: Record<string, number> = { '16:9': 16 / 9, '9:16': 9 / 16, '1:1': 1, '4:3': 4 / 3 }
  return map[aspect.value] ?? 16 / 9
})

const storyboardScenes = computed(() => run.value?.storyboard?.scenes ?? [])
const imagesByIndex = computed(() => {
  const map = new Map<number, string>()
  for (const img of run.value?.images ?? []) map.set(img.index, img.url)
  return map
})

async function loadCaps() {
  capsLoading.value = true
  try {
    caps.value = await agentApi.capabilities(true)
  } catch {
    caps.value = null
  } finally {
    capsLoading.value = false
  }
}

async function submit() {
  const text = prompt.value.trim()
  if (text.length < 2) {
    ElMessage.warning('请先写下你的创作需求')
    return
  }
  if (!available.value) {
    ElMessage.warning('模型或渲染环境还没配置好，请到「设置 → AI 创作」补全')
    return
  }
  submitting.value = true
  run.value = null
  task.value = null
  try {
    const res = await agentApi.generate({
      prompt: text,
      duration: duration.value,
      aspect: aspect.value,
      style: style.value.trim() || null,
      with_images: withImages.value,
    })
    taskId.value = res.task_ids[0] ?? null
    if (!taskId.value) {
      ElMessage.error('任务创建失败')
      return
    }
    if (!res.with_images) {
      ElMessage.info('图片模型未配置，本条将使用纯文字排版')
    }
    ElMessage.success('已开始创作，可以切到其他页面，任务会在后台继续')
    startPolling(taskId.value)
  } catch {
    /* 错误提示由 api 层统一处理 */
  } finally {
    submitting.value = false
  }
}

function startPolling(id: string) {
  stopPolling()
  void poll()
  timer = window.setInterval(() => void poll(), 2500)
}

function stopPolling() {
  if (timer !== null) {
    window.clearInterval(timer)
    timer = null
  }
}

async function poll() {
  const id = taskId.value
  if (!id) return
  try {
    const detail = await taskApi.detail(id)
    task.value = detail
    if (detail.progress >= 30) await refreshRun(id)
    if (['success', 'failed', 'canceled'].includes(detail.status)) {
      stopPolling()
      await refreshRun(id)
      if (detail.status === 'success') ElMessage.success('成片已生成')
    }
  } catch {
    stopPolling()
  }
}

async function refreshRun(id: string) {
  try {
    run.value = await agentApi.run(id, true)
  } catch {
    /* 产物还没落盘时会 404，静默忽略 */
  }
}

function usePreset(text: string) {
  prompt.value = text
}

function cancel() {
  const id = taskId.value
  if (!id) return
  void taskApi.cancel(id).catch(() => undefined)
}

onMounted(() => {
  void loadCaps()
})

onBeforeUnmount(() => {
  stopPolling()
})
</script>

<template>
  <div class="agent-page" :class="{ 'is-chat': tab === 'chat' }">
    <PageHeader
      eyebrow="05 — CREATE"
      title="AI 智能成片"
      description="两种出片方式：写一句话让模型自己编剧本、画分镜再渲染成片；或者导入你拍好的视频，配上文案和剪辑要求让它自动剪。想让 AI 直接操作工作台，切到「助手」。"
    />

    <div class="agent-tabs">
      <button
        type="button"
        class="agent-tab"
        :class="{ 'is-active': tab === 'video' }"
        @click="tab = 'video'"
      >
        <span class="agent-tab__label">成片流水线</span>
        <span class="agent-tab__hint">一句话出片</span>
      </button>
      <button
        type="button"
        class="agent-tab"
        :class="{ 'is-active': tab === 'edit' }"
        @click="tab = 'edit'"
      >
        <span class="agent-tab__label">素材剪辑</span>
        <span class="agent-tab__hint">导入视频自动剪</span>
      </button>
      <button
        type="button"
        class="agent-tab"
        :class="{ 'is-active': tab === 'chat' }"
        @click="tab = 'chat'"
      >
        <span class="agent-tab__label">助手</span>
        <span class="agent-tab__hint">对话操作工作台</span>
      </button>
    </div>

    <el-alert
      v-if="!capsLoading && !available && tab === 'video'"
      class="agent-alert"
      type="warning"
      show-icon
      :closable="false"
      title="创作环境还没就绪"
    >
      <template #default>
        <span>
          请在「设置 → AI 创作」中填写全能模型与图片模型的 Base URL / API Key；
          渲染需要本机已安装 Node.js。
        </span>
        <router-link class="agent-alert__link" to="/settings">去设置 →</router-link>
      </template>
    </el-alert>

    <div v-show="tab === 'video'" class="agent-grid">
      <!-- 左：创作参数 -->
      <section class="wt-card composer">
        <header class="composer__head">
          <h3>创作需求</h3>
          <span class="composer__counter">{{ prompt.length }} / 2000</span>
        </header>

        <el-input
          v-model="prompt"
          type="textarea"
          :rows="6"
          maxlength="2000"
          resize="none"
          placeholder="例如：做一条 30 秒的悬疑短片，讲一个每天收到自己未来信件的人，最后发现寄信人是明天的自己。冷色调，克制的旁白。"
        />

        <div class="composer__presets">
          <span class="composer__presets-label">灵感</span>
          <button
            v-for="(item, i) in PRESET_PROMPTS"
            :key="i"
            type="button"
            class="chip"
            @click="usePreset(item)"
          >
            {{ ['赛博朋克程序员', '天空为什么是蓝的', '手冲咖啡广告'][i] }}
          </button>
        </div>

        <div class="composer__row">
          <label class="field">
            <span class="field__label">成片时长</span>
            <el-slider v-model="duration" :min="5" :max="120" :step="5" show-stops :marks="{ 15: '15s', 30: '30s', 60: '60s', 120: '2min' }" />
          </label>
        </div>

        <div class="composer__row">
          <span class="field__label">画幅</span>
          <div class="aspect-row">
            <button
              v-for="item in ASPECTS"
              :key="item.value"
              type="button"
              class="aspect-chip"
              :class="{ 'is-active': aspect === item.value }"
              @click="aspect = item.value"
            >
              <span class="aspect-chip__label">{{ item.label }}</span>
              <span class="aspect-chip__hint">{{ item.hint }}</span>
            </button>
          </div>
        </div>

        <div class="composer__row">
          <label class="field">
            <span class="field__label">风格倾向（可留空）</span>
            <el-input v-model="style" placeholder="冷色调 / 赛博朋克 / 手绘动画感…" maxlength="200" />
          </label>
        </div>

        <div class="composer__switch">
          <el-switch v-model="withImages" />
          <div class="composer__switch-text">
            <strong>为分镜生成配图</strong>
            <span>关闭后只做文字排版，速度快很多，但画面是纯色底</span>
          </div>
        </div>

        <div class="composer__actions">
          <el-button
            type="primary"
            size="large"
            :loading="submitting"
            :disabled="running"
            @click="submit"
          >
            {{ running ? '正在创作…' : '开始创作' }}
          </el-button>
          <el-button v-if="running" size="large" @click="cancel">取消</el-button>
        </div>
      </section>

      <!-- 右：进度与产物 -->
      <section class="wt-card output">
        <header class="output__head">
          <h3>创作过程</h3>
          <span v-if="task" class="output__status" :class="{ 'is-done': finished, 'is-fail': failed }">
            {{ task.status }}
          </span>
        </header>

        <div v-if="!task" class="empty">
          <div class="empty__icon">◍</div>
          <p class="empty__title">还没有开始创作</p>
          <p class="empty__desc">左侧写下需求，模型会先给你剧本，再拆成镜头，最后渲染成片。</p>
        </div>

        <template v-else>
          <!-- 进度 -->
          <div class="progress">
            <el-progress
              :percentage="Math.round(task.progress)"
              :status="failed ? 'exception' : finished ? 'success' : undefined"
              :stroke-width="8"
            />
            <p class="progress__stage">{{ stageText }}</p>
          </div>

          <!-- 剧本 -->
          <el-collapse v-if="run?.script" class="block">
            <el-collapse-item name="script">
              <template #title>
                <span class="block__title">
                  剧本
                  <em v-if="run.script.title">《{{ run.script.title }}》</em>
                </span>
              </template>
              <p v-if="run.script.logline" class="script__logline">{{ run.script.logline }}</p>
              <ul class="script__scenes">
                <li v-for="s in run.script.scenes" :key="s.index">
                  <span class="script__no">{{ String(s.index).padStart(2, '0') }}</span>
                  <div>
                    <strong>{{ s.heading }}</strong>
                    <p>{{ s.narration }}</p>
                    <small v-if="s.visual">{{ s.visual }}</small>
                  </div>
                </li>
              </ul>
            </el-collapse-item>
          </el-collapse>

          <!-- 分镜 -->
          <div v-if="storyboardScenes.length" class="block">
            <div class="block__head">
              <span class="block__title">分镜</span>
              <span class="block__meta">{{ storyboardScenes.length }} 镜</span>
            </div>
            <div class="shots">
              <article v-for="s in storyboardScenes" :key="s.index" class="shot">
                <div class="shot__thumb" :style="{ aspectRatio: String(aspecRatio) }">
                  <img v-if="imagesByIndex.get(s.index)" :src="imagesByIndex.get(s.index)" :alt="`镜头 ${s.index}`" />
                  <span v-else class="shot__noimg">无配图</span>
                </div>
                <div class="shot__meta">
                  <span class="shot__no">#{{ String(s.index).padStart(2, '0') }}</span>
                  <span>{{ s.duration }}s</span>
                  <span class="shot__tag">{{ s.motion }}</span>
                  <span class="shot__tag">{{ s.transition }}</span>
                </div>
                <p class="shot__caption">{{ s.caption || '（无字幕）' }}</p>
              </article>
            </div>
          </div>

          <!-- 成片 -->
          <div v-if="finished && run?.video_url" class="block">
            <div class="block__head">
              <span class="block__title">成片</span>
              <a class="block__link" :href="run.video_url" target="_blank" rel="noreferrer">新窗口播放 ↗</a>
            </div>
            <video class="player" :src="run.video_url" controls playsinline />
            <p class="player__hint">成片已自动入库到「素材库 → 工具产出」，可直接进入剪辑流程。</p>
          </div>

          <el-alert
            v-if="failed"
            class="block"
            type="error"
            :closable="false"
            show-icon
            :title="task.error_message || '创作失败'"
          />
        </template>
      </section>
    </div>

    <div v-show="tab === 'edit'" class="agent-edit">
      <AgentEditPanel />
    </div>

    <AgentChat v-show="tab === 'chat'" :ready="available" />
  </div>
</template>

<style scoped>
.agent-page {
  padding-bottom: var(--sp-8);
}

/* 助手栏目撑满可视区：高度 = 视口 - 顶栏 - 舞台上下留白，内部再 flex 分配，
   这样无论标题换行还是窗口变矮，输入框都不会被挤出屏幕 */
.agent-page.is-chat {
  display: flex;
  flex-direction: column;
  height: calc(100vh - 64px - var(--sp-7) - var(--sp-8));
  min-height: 420px;
  padding-bottom: 0;
}

.agent-page.is-chat .agent-tabs {
  align-self: flex-start;
  margin-bottom: var(--sp-4);
}

.agent-page.is-chat :deep(.chat) {
  flex: 1;
  min-height: 0;
  height: auto;
}

.agent-alert {
  margin-bottom: var(--sp-5);
}

/* ---------- 栏目标签 ---------- */
.agent-tabs {
  display: inline-flex;
  gap: 4px;
  padding: 4px;
  margin-bottom: var(--sp-5);
  border: 1px solid var(--border-light);
  border-radius: var(--r-full);
  background: var(--bg-surface-2, #f6f7f9);
}

.agent-tab {
  display: flex;
  flex-direction: column;
  gap: 1px;
  padding: 6px 16px;
  border: none;
  border-radius: var(--r-full);
  background: transparent;
  cursor: pointer;
  transition: all 0.18s ease;
}

.agent-tab__label {
  font-size: 13px;
  font-weight: 600;
  color: var(--text-secondary);
}

.agent-tab__hint {
  font-size: 10.5px;
  color: var(--text-muted);
}

.agent-tab.is-active {
  background: var(--bg-surface, #fff);
  box-shadow: 0 1px 3px rgba(15, 23, 42, 0.08);
}

.agent-tab.is-active .agent-tab__label {
  color: var(--text-primary);
}

.agent-tab.is-active .agent-tab__hint {
  color: var(--brand-primary, #6366f1);
}

.agent-alert__link {
  margin-left: 6px;
  color: var(--accent-amber);
  font-weight: 600;
}

.agent-grid {
  display: grid;
  grid-template-columns: minmax(340px, 420px) minmax(0, 1fr);
  gap: var(--sp-5);
  align-items: start;
}

/* 素材剪辑：单列纵向流程，分步阅读比并排更好懂 */
.agent-edit {
  max-width: 1080px;
}

@media (max-width: 1080px) {
  .agent-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}

/* ---------- 左：参数 ---------- */
.composer {
  display: flex;
  flex-direction: column;
  gap: var(--sp-4);
  padding: var(--sp-5);
}

.composer__head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
}

.composer__head h3 {
  margin: 0;
  font-size: 15px;
  font-weight: 700;
}

.composer__counter {
  font-size: 12px;
  color: var(--text-muted);
  font-variant-numeric: tabular-nums;
}

.composer__presets {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}

.composer__presets-label {
  font-size: 12px;
  color: var(--text-muted);
  margin-right: 2px;
}

.chip {
  padding: 5px 10px;
  border: 1px solid var(--border-light);
  border-radius: var(--r-full);
  background: var(--bg-surface-2, transparent);
  color: var(--text-secondary);
  font-size: 12px;
  cursor: pointer;
  transition: all 0.16s ease;
}

.chip:hover {
  border-color: var(--brand-primary, #6366f1);
  color: var(--brand-primary, #6366f1);
}

.composer__row {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.field {
  display: block;
}

.field__label {
  display: block;
  margin-bottom: 6px;
  font-size: 12.5px;
  font-weight: 600;
  color: var(--text-secondary);
}

.aspect-row {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
}

.aspect-chip {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 9px 10px;
  border: 1px solid var(--border-light);
  border-radius: var(--r-md, 10px);
  background: transparent;
  text-align: left;
  cursor: pointer;
  transition: all 0.16s ease;
}

.aspect-chip.is-active {
  border-color: var(--brand-primary, #6366f1);
  background: var(--brand-primary-soft, rgba(99, 102, 241, 0.08));
}

.aspect-chip__label {
  font-size: 13px;
  font-weight: 600;
  color: var(--text-primary);
}

.aspect-chip__hint {
  font-size: 11px;
  color: var(--text-muted);
}

.composer__switch {
  display: flex;
  gap: 10px;
  align-items: flex-start;
  padding: 10px 12px;
  border: 1px solid var(--border-light);
  border-radius: var(--r-md, 10px);
}

.composer__switch-text {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.composer__switch-text strong {
  font-size: 13px;
}

.composer__switch-text span {
  font-size: 11.5px;
  color: var(--text-muted);
  line-height: 1.5;
}

.composer__actions {
  display: flex;
  gap: 10px;
  margin-top: 4px;
}

.composer__actions :deep(.el-button) {
  flex: 1;
}

/* ---------- 右：产物 ---------- */
.output {
  display: flex;
  flex-direction: column;
  gap: var(--sp-4);
  padding: var(--sp-5);
  min-height: 420px;
}

.output__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.output__head h3 {
  margin: 0;
  font-size: 15px;
  font-weight: 700;
}

.output__status {
  padding: 2px 9px;
  border-radius: var(--r-full);
  background: var(--bg-surface-2, #f3f4f6);
  color: var(--text-muted);
  font-size: 11px;
  letter-spacing: 0.04em;
  text-transform: uppercase;
}

.output__status.is-done {
  background: rgba(34, 197, 94, 0.12);
  color: #16a34a;
}

.output__status.is-fail {
  background: rgba(239, 68, 68, 0.12);
  color: #dc2626;
}

.empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 6px;
  flex: 1;
  padding: var(--sp-8) var(--sp-4);
  text-align: center;
}

.empty__icon {
  font-size: 30px;
  color: var(--text-muted);
  opacity: 0.5;
}

.empty__title {
  margin: 0;
  font-size: 14px;
  font-weight: 600;
}

.empty__desc {
  margin: 0;
  max-width: 320px;
  font-size: 12.5px;
  line-height: 1.6;
  color: var(--text-muted);
}

.progress__stage {
  margin: 8px 0 0;
  font-size: 12.5px;
  color: var(--text-secondary);
}

.block {
  border-top: 1px solid var(--border-light);
  padding-top: var(--sp-3);
}

.block__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 10px;
}

.block__title {
  font-size: 13.5px;
  font-weight: 700;
}

.block__title em {
  font-style: normal;
  font-weight: 500;
  color: var(--text-muted);
  margin-left: 6px;
}

.block__meta,
.block__link {
  font-size: 12px;
  color: var(--text-muted);
}

.block__link:hover {
  color: var(--brand-primary, #6366f1);
}

.script__logline {
  margin: 0 0 10px;
  font-size: 12.5px;
  color: var(--text-secondary);
  line-height: 1.6;
}

.script__scenes {
  margin: 0;
  padding: 0;
  list-style: none;
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.script__scenes li {
  display: flex;
  gap: 10px;
}

.script__no {
  flex: none;
  font-size: 11px;
  font-weight: 700;
  color: var(--brand-primary, #6366f1);
  font-variant-numeric: tabular-nums;
  padding-top: 2px;
}

.script__scenes strong {
  font-size: 13px;
}

.script__scenes p {
  margin: 2px 0 0;
  font-size: 12.5px;
  line-height: 1.6;
  color: var(--text-secondary);
}

.script__scenes small {
  display: block;
  margin-top: 3px;
  font-size: 11.5px;
  color: var(--text-muted);
  line-height: 1.5;
}

.shots {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(160px, 1fr));
  gap: 12px;
}

.shot {
  border: 1px solid var(--border-light);
  border-radius: var(--r-md, 10px);
  overflow: hidden;
  background: var(--bg-surface);
}

.shot__thumb {
  width: 100%;
  background: var(--bg-surface-2, #f3f4f6);
  display: flex;
  align-items: center;
  justify-content: center;
  overflow: hidden;
}

.shot__thumb img {
  width: 100%;
  height: 100%;
  object-fit: cover;
}

.shot__noimg {
  font-size: 11px;
  color: var(--text-muted);
}

.shot__meta {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  padding: 7px 9px 0;
  font-size: 11px;
  color: var(--text-muted);
}

.shot__no {
  font-weight: 700;
  color: var(--brand-primary, #6366f1);
}

.shot__tag {
  padding: 1px 6px;
  border-radius: var(--r-full);
  background: var(--bg-surface-2, #f3f4f6);
}

.shot__caption {
  margin: 5px 0 9px;
  padding: 0 9px;
  font-size: 12px;
  line-height: 1.5;
  color: var(--text-secondary);
}

.player {
  width: 100%;
  border-radius: var(--r-md, 10px);
  background: #000;
}

.player__hint {
  margin: 8px 0 0;
  font-size: 11.5px;
  color: var(--text-muted);
}
</style>
