<script setup lang="ts">
/**
 * 素材自动剪辑
 *
 * 和「成片流水线」的分工：流水线是无中生有（模型写剧本、画配图），
 * 这里是你拍好了、让模型决定怎么剪。
 *
 * 提交后走任务中心异步执行，页面只轮询进度；剪完回读剪辑决策表，
 * 让用户能看见「它到底怎么剪的」——这一步很关键，否则用户只能看结果，
 * 不满意也不知道该改文案还是改要求。
 */
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { agentApi, materialApi, taskApi } from '@/api'
import type {
  AgentAspect,
  AgentEditPlan,
  AgentRunResult,
  Material,
  Task,
} from '@/types'
import { formatDuration } from '@/utils/format'

const ASPECTS: { value: AgentAspect; label: string }[] = [
  { value: '16:9', label: '横屏 16:9' },
  { value: '9:16', label: '竖屏 9:16' },
  { value: '1:1', label: '方形 1:1' },
  { value: '4:3', label: '经典 4:3' },
]

const REQUEST_PRESETS = [
  '快节奏卡点，每段 2~3 秒',
  '电影感慢剪，长镜头',
  '全用叠化转场，克制',
  '保留现场原声',
  '竖屏口播，字幕大一点',
  '开头 3 秒必须抓人',
]

/** ---------------- 素材 ---------------- */
const library = ref<Material[]>([])
const selected = ref<Material[]>([])
const loadingLibrary = ref(false)
const pickerVisible = ref(false)
const keyword = ref('')

const filteredLibrary = computed(() => {
  const q = keyword.value.trim().toLowerCase()
  if (!q) return library.value
  return library.value.filter((m) => m.title.toLowerCase().includes(q))
})

const selectedIds = computed(() => new Set(selected.value.map((m) => m.id)))
const totalSourceSeconds = computed(() =>
  selected.value.reduce((sum, m) => sum + (m.duration || 0), 0),
)

/** ---------------- 参数 ---------------- */
const copyText = ref('')
const requestText = ref('')
const targetDuration = ref<number | null>(null)
const autoAspect = ref(true)
const aspect = ref<AgentAspect>('16:9')
const keepAudio = ref(false)
const addToLibrary = ref(true)

/** 文案按空行切段，和后端「一行一段」的约定保持一致 */
const copySegments = computed(() =>
  copyText.value
    .split('\n')
    .map((line) => line.trim())
    .filter(Boolean),
)

/** ---------------- 任务 ---------------- */
const submitting = ref(false)
const taskId = ref<string | null>(null)
const task = ref<Task | null>(null)
const plan = ref<AgentEditPlan | null>(null)
const run = ref<AgentRunResult | null>(null)
let timer: number | null = null

const running = computed(() => {
  const s = task.value?.status
  return s === 'pending' || s === 'queued' || s === 'running' || s === 'paused'
})
const failed = computed(() => task.value?.status === 'failed' || task.value?.status === 'canceled')
const done = computed(() => task.value?.status === 'success')

const canSubmit = computed(
  () => selected.value.length > 0 && copySegments.value.length >= 0 && !submitting.value && !running.value,
)

onMounted(loadLibrary)
onBeforeUnmount(stopPolling)

async function loadLibrary() {
  loadingLibrary.value = true
  try {
    const res = await materialApi.list({ media_type: ['video'], page_size: 200 })
    library.value = res.items
  } catch {
    ElMessage.error('读取素材库失败')
  } finally {
    loadingLibrary.value = false
  }
}

function openPicker() {
  pickerVisible.value = true
  if (!library.value.length) void loadLibrary()
}

function toggle(m: Material) {
  const idx = selected.value.findIndex((x) => x.id === m.id)
  if (idx >= 0) selected.value.splice(idx, 1)
  else selected.value.push(m)
}

function removeAt(i: number) {
  selected.value.splice(i, 1)
}

function move(i: number, delta: number) {
  const j = i + delta
  if (j < 0 || j >= selected.value.length) return
  const arr = selected.value
  ;[arr[i], arr[j]] = [arr[j], arr[i]]
}

function applyPreset(text: string) {
  requestText.value = requestText.value ? `${requestText.value}；${text}` : text
}

/** ---------------- 提交与轮询 ---------------- */

async function submit() {
  if (!selected.value.length) {
    ElMessage.warning('请先选择要剪辑的素材')
    return
  }
  submitting.value = true
  try {
    const res = await agentApi.edit({
      material_ids: selected.value.map((m) => m.id),
      copy_text: copyText.value,
      request: requestText.value,
      target_duration: targetDuration.value || null,
      aspect: autoAspect.value ? null : aspect.value,
      keep_audio: keepAudio.value,
      add_to_library: addToLibrary.value,
    })
    beginPolling(res.task_ids[0])
    ElMessage.success(
      `已提交，用时预估约 ${Math.max(1, Math.round(res.estimated_seconds / 60))} 分钟`,
    )
  } catch (err) {
    ElMessage.error(err instanceof Error ? err.message : '提交失败')
  } finally {
    submitting.value = false
  }
}

function beginPolling(id: string) {
  stopPolling()
  taskId.value = id
  task.value = null
  plan.value = null
  run.value = null
  void poll()
  timer = window.setInterval(() => void poll(), 2000)
}

function stopPolling() {
  if (timer !== null) {
    window.clearInterval(timer)
    timer = null
  }
}

async function poll() {
  if (!taskId.value) return
  try {
    const t = await taskApi.detail(taskId.value)
    task.value = t
    if (t.status === 'success') {
      stopPolling()
      await loadResult(taskId.value)
    } else if (t.status === 'failed' || t.status === 'canceled') {
      stopPolling()
    }
  } catch {
    // 轮询失败不打扰用户，下一轮继续
  }
}

async function loadResult(id: string) {
  try {
    const res = await agentApi.run(id)
    run.value = res
    plan.value = res.plan
  } catch {
    // 产物还没落盘时静默跳过
  }
}

function materialTitle(id: number): string {
  const hit =
    selected.value.find((m) => m.id === id) || library.value.find((m) => m.id === id)
  return hit?.title || `素材 ${id}`
}

function transitionLabel(value: string): string {
  return (
    { cut: '硬切', fade: '淡入', dissolve: '叠化', slide: '滑动', wipe: '擦除' }[value] || value
  )
}
</script>

<template>
  <div class="edit-panel">
    <!-- ① 素材 -->
    <section class="wt-card edit-block">
      <header class="edit-block__head">
        <h3><span class="step">1</span> 选择素材</h3>
        <span class="edit-block__hint">
          按出场顺序排列；竖屏素材放进横屏会自动居中裁切
        </span>
      </header>

      <div v-if="!selected.length" class="edit-blank">
        <p>从素材库挑几个视频，模型才知道该拿什么剪。</p>
        <el-button type="primary" plain :loading="loadingLibrary" @click="openPicker">
          从素材库选择
        </el-button>
      </div>

      <div v-else class="edit-strip">
        <article v-for="(m, i) in selected" :key="m.id" class="edit-thumb">
          <span class="edit-thumb__no">{{ i + 1 }}</span>
          <img :src="materialApi.thumbnailUrl(m.id, 320, 180)" :alt="m.title" loading="lazy" />
          <div class="edit-thumb__meta">
            <b :title="m.title">{{ m.title }}</b>
            <span>{{ formatDuration(m.duration) }}</span>
          </div>
          <div class="edit-thumb__ops">
            <button type="button" :disabled="i === 0" title="前移" @click="move(i, -1)">↑</button>
            <button
              type="button"
              :disabled="i === selected.length - 1"
              title="后移"
              @click="move(i, 1)"
            >
              ↓
            </button>
            <button type="button" class="is-danger" title="移除" @click="removeAt(i)">×</button>
          </div>
        </article>

        <button type="button" class="edit-thumb edit-thumb--add" @click="openPicker">
          <span>+</span>
          <em>继续添加</em>
        </button>
      </div>

      <p v-if="selected.length" class="edit-summary">
        已选 {{ selected.length }} 段，素材总长 {{ formatDuration(totalSourceSeconds) }}
      </p>
    </section>

    <!-- ② 文案 -->
    <section class="wt-card edit-block">
      <header class="edit-block__head">
        <h3><span class="step">2</span> 文案</h3>
        <span class="edit-block__hint">
          {{ copySegments.length ? `按行切成 ${copySegments.length} 段，一段配一个画面` : '一行一段，留空则只剪画面不配字幕' }}
        </span>
      </header>

      <el-input
        v-model="copyText"
        type="textarea"
        :rows="6"
        resize="none"
        maxlength="8000"
        placeholder="每行一句，例如：&#10;凌晨四点的城市，只有便利店还亮着&#10;我在这里遇见了三年没见的人&#10;他和我说的第一句话，是问我吃过饭没有"
      />

      <p class="edit-tip">
        文案在成片里以字幕形式呈现（目前不含 AI 配音）。想要旁白，可以在剪辑要求里写「保留现场原声」以外的配音方案。
      </p>
    </section>

    <!-- ③ 剪辑要求 -->
    <section class="wt-card edit-block">
      <header class="edit-block__head">
        <h3><span class="step">3</span> 剪辑手法</h3>
        <span class="edit-block__hint">用大白话说你想要的感觉就行</span>
      </header>

      <el-input
        v-model="requestText"
        type="textarea"
        :rows="3"
        resize="none"
        maxlength="500"
        placeholder="例如：快节奏，每段 2~3 秒，段落之间用叠化；开头 3 秒必须抓人；全程静音靠字幕讲故事。"
      />

      <div class="edit-presets">
        <span class="edit-presets__label">常用</span>
        <button
          v-for="item in REQUEST_PRESETS"
          :key="item"
          type="button"
          class="chip"
          @click="applyPreset(item)"
        >
          {{ item }}
        </button>
      </div>

      <div class="edit-options">
        <label class="edit-option">
          <span>成片时长</span>
          <el-input-number
            v-model="targetDuration"
            :min="3"
            :max="900"
            :step="5"
            controls-position="right"
            placeholder="自动"
            style="width: 130px"
          />
          <em>秒（留空自动）</em>
        </label>

        <label class="edit-option">
          <span>画幅</span>
          <el-select v-model="aspect" :disabled="autoAspect" style="width: 130px">
            <el-option v-for="a in ASPECTS" :key="a.value" :label="a.label" :value="a.value" />
          </el-select>
          <el-checkbox v-model="autoAspect">跟随素材</el-checkbox>
        </label>

        <label class="edit-option">
          <span>原声</span>
          <el-switch v-model="keepAudio" />
          <em>保留素材现场声</em>
        </label>

        <label class="edit-option">
          <span>入库</span>
          <el-switch v-model="addToLibrary" />
          <em>剪完放进素材库</em>
        </label>
      </div>

      <div class="edit-submit">
        <el-button type="primary" :loading="submitting" :disabled="!canSubmit" @click="submit">
          {{ running ? '剪辑中…' : '开始自动剪辑' }}
        </el-button>
        <span v-if="running" class="edit-submit__hint">已提交，可以关掉页面，任务会继续跑</span>
      </div>
    </section>

    <!-- ④ 结果 -->
    <section v-if="task" class="wt-card edit-block">
      <header class="edit-block__head">
        <h3><span class="step">4</span> 剪辑结果</h3>
        <span class="edit-block__hint">
          {{ task.title }} · {{ task.status === 'success' ? '已完成' : failed ? '失败' : '进行中' }}
        </span>
      </header>

      <div v-if="running" class="edit-progress">
        <el-progress :percentage="Math.round(task.progress)" :stroke-width="8" />
        <p>{{ task.progress < 30 ? '模型正在排时间线…' : '正在转码合成，这一步最花时间' }}</p>
      </div>

      <el-alert
        v-else-if="failed"
        type="error"
        show-icon
        :closable="false"
        :title="task.error_message || '剪辑失败'"
      />

      <template v-else-if="done">
        <div v-if="run?.video_url" class="edit-video">
          <video :src="run.video_url" controls playsinline />
        </div>

        <div v-if="plan" class="edit-plan">
          <p class="edit-plan__logline">
            <b>{{ plan.title || '成片' }}</b>
            <span v-if="plan.logline">· {{ plan.logline }}</span>
            <span class="edit-plan__stat">
              共 {{ plan.clips.length }} 段 / {{ plan.duration.toFixed(1) }} 秒
              <template v-if="plan.pace"> · 节奏 {{ plan.pace }}</template>
            </span>
          </p>

          <table class="edit-table">
            <thead>
              <tr>
                <th>#</th>
                <th>素材</th>
                <th>入点 → 出点</th>
                <th>时长</th>
                <th>转场</th>
                <th>字幕</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="c in plan.clips" :key="c.index">
                <td>{{ c.index }}</td>
                <td class="is-title">{{ materialTitle(c.material_id) }}</td>
                <td class="is-mono">{{ c.in.toFixed(1) }}s → {{ c.out.toFixed(1) }}s</td>
                <td class="is-mono">{{ c.duration.toFixed(1) }}s</td>
                <td>{{ transitionLabel(c.transition) }}</td>
                <td class="is-caption">{{ c.caption || '—' }}</td>
              </tr>
            </tbody>
          </table>

          <p class="edit-tip">
            不满意就改文案或要求重跑——文案段数变了，时间线会跟着重排。
          </p>
        </div>
      </template>
    </section>

    <!-- 素材选择器 -->
    <el-dialog v-model="pickerVisible" title="选择素材" width="920px" append-to-body>
      <el-input v-model="keyword" placeholder="搜索素材标题" clearable style="margin-bottom: 14px" />
      <div v-loading="loadingLibrary" class="picker-grid">
        <button
          v-for="m in filteredLibrary"
          :key="m.id"
          type="button"
          class="picker-card"
          :class="{ 'is-on': selectedIds.has(m.id) }"
          @click="toggle(m)"
        >
          <img :src="materialApi.thumbnailUrl(m.id, 320, 180)" :alt="m.title" loading="lazy" />
          <span class="picker-card__check">✓</span>
          <b :title="m.title">{{ m.title }}</b>
          <em>{{ formatDuration(m.duration) }}</em>
        </button>
        <p v-if="!filteredLibrary.length && !loadingLibrary" class="picker-blank">
          素材库里还没有视频，先去「素材库」导入或下载。
        </p>
      </div>
      <template #footer>
        <span class="picker-footer">已选 {{ selected.length }} 段</span>
        <el-button type="primary" @click="pickerVisible = false">确定</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.edit-panel {
  display: flex;
  flex-direction: column;
  gap: var(--sp-4);
}

.edit-block {
  padding: var(--sp-5);
  display: flex;
  flex-direction: column;
  gap: var(--sp-3);
}

.edit-block__head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: var(--sp-3);
  flex-wrap: wrap;
}

.edit-block__head h3 {
  display: flex;
  align-items: center;
  gap: var(--sp-2);
  margin: 0;
  font-size: 15px;
  font-weight: 650;
  color: var(--text-primary);
}

.edit-block__head .step {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 22px;
  height: 22px;
  border-radius: var(--r-xs);
  background: var(--brand-gradient-soft);
  color: var(--brand-primary);
  font-size: 12px;
  font-weight: 700;
}

.edit-block__hint {
  font-size: 12px;
  color: var(--text-muted);
}

.edit-blank {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: var(--sp-3);
  padding: var(--sp-6) 0;
  color: var(--text-secondary);
  font-size: 13px;
}

/* ---- 已选素材横条 ---- */
.edit-strip {
  display: flex;
  gap: var(--sp-3);
  overflow-x: auto;
  padding-bottom: var(--sp-1);
}

.edit-thumb {
  position: relative;
  flex: 0 0 180px;
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 6px;
  border: 1px solid var(--border-base);
  border-radius: var(--r-md);
  background: var(--bg-surface-2);
  text-align: left;
}

.edit-thumb img {
  width: 100%;
  aspect-ratio: 16 / 9;
  object-fit: cover;
  border-radius: var(--r-sm);
  background: var(--bg-sunken);
}

.edit-thumb__no {
  position: absolute;
  top: 10px;
  left: 10px;
  z-index: 1;
  min-width: 20px;
  height: 20px;
  padding: 0 5px;
  border-radius: var(--r-full);
  background: var(--brand-primary);
  color: #fff;
  font-size: 11px;
  font-weight: 700;
  line-height: 20px;
  text-align: center;
}

.edit-thumb__meta {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.edit-thumb__meta b {
  font-size: 12px;
  font-weight: 600;
  color: var(--text-primary);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.edit-thumb__meta span {
  font-size: 11px;
  color: var(--text-muted);
}

.edit-thumb__ops {
  display: flex;
  gap: 4px;
}

.edit-thumb__ops button {
  flex: 1;
  height: 22px;
  border: 1px solid var(--border-base);
  border-radius: var(--r-xs);
  background: var(--bg-surface);
  color: var(--text-secondary);
  font-size: 12px;
  cursor: pointer;
}

.edit-thumb__ops button:hover:not(:disabled) {
  border-color: var(--brand-primary);
  color: var(--brand-primary);
}

.edit-thumb__ops button:disabled {
  opacity: 0.4;
  cursor: not-allowed;
}

.edit-thumb__ops .is-danger:hover {
  border-color: var(--accent-rose);
  color: var(--accent-rose);
}

.edit-thumb--add {
  align-items: center;
  justify-content: center;
  gap: 4px;
  border-style: dashed;
  color: var(--text-muted);
  cursor: pointer;
}

.edit-thumb--add span {
  font-size: 20px;
  line-height: 1;
}

.edit-thumb--add em {
  font-size: 11px;
  font-style: normal;
}

.edit-summary {
  margin: 0;
  font-size: 12px;
  color: var(--text-muted);
}

.edit-tip {
  margin: 0;
  font-size: 12px;
  line-height: 1.7;
  color: var(--text-muted);
}

/* ---- 快捷要求 ---- */
.edit-presets {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--sp-2);
}

.edit-presets__label {
  font-size: 12px;
  color: var(--text-muted);
}

.edit-presets .chip {
  padding: 4px 10px;
  border: 1px solid var(--border-base);
  border-radius: var(--r-full);
  background: var(--bg-surface);
  color: var(--text-secondary);
  font-size: 12px;
  cursor: pointer;
  transition: all var(--dur-fast) var(--ease-out);
}

.edit-presets .chip:hover {
  border-color: var(--brand-primary);
  color: var(--brand-primary);
  background: var(--brand-primary-fade);
}

/* ---- 选项 ---- */
.edit-options {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(260px, 1fr));
  gap: var(--sp-3);
  padding-top: var(--sp-2);
  border-top: 1px dashed var(--border-light);
}

.edit-option {
  display: flex;
  align-items: center;
  gap: var(--sp-2);
  font-size: 12px;
  color: var(--text-secondary);
}

.edit-option > span {
  min-width: 52px;
  color: var(--text-muted);
}

.edit-option em {
  font-style: normal;
  font-size: 11px;
  color: var(--text-muted);
}

.edit-submit {
  display: flex;
  align-items: center;
  gap: var(--sp-3);
}

.edit-submit__hint {
  font-size: 12px;
  color: var(--text-muted);
}

/* ---- 结果 ---- */
.edit-progress p {
  margin: var(--sp-2) 0 0;
  font-size: 12px;
  color: var(--text-muted);
}

.edit-video video {
  width: 100%;
  max-height: 420px;
  border-radius: var(--r-md);
  background: #000;
}

.edit-plan {
  display: flex;
  flex-direction: column;
  gap: var(--sp-3);
}

.edit-plan__logline {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 6px;
  margin: 0;
  font-size: 13px;
  color: var(--text-secondary);
}

.edit-plan__stat {
  margin-left: auto;
  font-size: 12px;
  color: var(--text-muted);
}

.edit-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 12px;
}

.edit-table th,
.edit-table td {
  padding: 7px 10px;
  text-align: left;
  border-bottom: 1px solid var(--border-light);
  color: var(--text-secondary);
}

.edit-table th {
  font-weight: 600;
  color: var(--text-muted);
  white-space: nowrap;
}

.edit-table .is-title {
  max-width: 220px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: var(--text-primary);
}

.edit-table .is-mono {
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}

.edit-table .is-caption {
  max-width: 260px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

/* ---- 选择器 ---- */
.picker-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(160px, 1fr));
  gap: var(--sp-3);
  max-height: 56vh;
  overflow-y: auto;
  min-height: 120px;
}

.picker-card {
  position: relative;
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 6px;
  border: 1px solid var(--border-base);
  border-radius: var(--r-md);
  background: var(--bg-surface-2);
  cursor: pointer;
  text-align: left;
  transition: all var(--dur-fast) var(--ease-out);
}

.picker-card img {
  width: 100%;
  aspect-ratio: 16 / 9;
  object-fit: cover;
  border-radius: var(--r-sm);
  background: var(--bg-sunken);
}

.picker-card b {
  font-size: 12px;
  font-weight: 600;
  color: var(--text-primary);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.picker-card em {
  font-size: 11px;
  font-style: normal;
  color: var(--text-muted);
}

.picker-card__check {
  position: absolute;
  top: 10px;
  right: 10px;
  width: 20px;
  height: 20px;
  border-radius: 50%;
  background: var(--brand-primary);
  color: #fff;
  font-size: 12px;
  line-height: 20px;
  text-align: center;
  opacity: 0;
  transform: scale(0.6);
  transition: all var(--dur-fast) var(--ease-spring);
}

.picker-card.is-on {
  border-color: var(--brand-primary);
  box-shadow: 0 0 0 2px var(--brand-primary-soft);
}

.picker-card.is-on .picker-card__check {
  opacity: 1;
  transform: scale(1);
}

.picker-blank {
  grid-column: 1 / -1;
  padding: var(--sp-6) 0;
  text-align: center;
  font-size: 13px;
  color: var(--text-muted);
}

.picker-footer {
  float: left;
  font-size: 12px;
  line-height: 32px;
  color: var(--text-muted);
}
</style>
