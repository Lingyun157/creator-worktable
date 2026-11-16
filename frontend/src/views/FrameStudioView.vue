<script setup lang="ts">
/**
 * 帧工坊 · 逐帧工作台（创作工具入口）
 *
 * 步骤参考 Frame Studio：导入 → 拆帧设置 → 帧画廊编辑 → 导出。
 * 导入统一复用 FileDropZone（拖入 / 点击 / 文件夹），不再依赖绝对路径。
 */
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { framesApi } from '@/api'
import PageHeader from '@/components/PageHeader.vue'
import FileDropZone from '@/components/FileDropZone.vue'
import { cleanupUploads } from '@/utils/upload'
import type { UploadedFile } from '@/utils/upload'
import { formatBytes, formatShortDateTime } from '@/utils/format'
import type {
  EditPayload,
  FrameEnv,
  FrameJob,
  FrameProject,
  FrameProjectSummary,
} from '@/types/frames'

const router = useRouter()

const env = ref<FrameEnv | null>(null)
const projects = ref<FrameProjectSummary[]>([])
const project = ref<FrameProject | null>(null)
const uploaded = ref<UploadedFile[]>([])
const dropzone = ref<InstanceType<typeof FileDropZone> | null>(null)

const fpsMode = ref<'source' | 'custom'>('source')
const params = ref({
  name: '',
  fps: 24,
  start: 0,
  end: '' as string | number,
  format: 'png' as 'png' | 'jpg' | 'webp',
  scale_width: 0,
  max_frames: 0,
})
const exportType = ref<'mp4' | 'gif' | 'zip'>('mp4')
const exportFps = ref(0)

const activeJob = ref<FrameJob | null>(null)
const busy = ref(false)
const page = ref(1)
const perPage = ref(48)
const selected = ref<string[]>([])
const previewIndex = ref(0)
const previewVisible = ref(false)
const replaceVisible = ref(false)
const replaceTarget = ref('')
const replaceFiles = ref<UploadedFile[]>([])

let pollTimer: number | null = null

const probe = computed(() => uploaded.value[uploaded.value.length - 1]?.probe ?? null)
const currentUploadId = computed(() => uploaded.value[uploaded.value.length - 1]?.upload_id ?? '')
const probeReady = computed(() => Boolean(probe.value?.has_video && currentUploadId.value))

const estimatedFrames = computed(() => {
  const p = probe.value
  if (!p) return 0
  const fps = fpsMode.value === 'source' ? p.fps : Number(params.value.fps) || p.fps
  const start = Math.max(0, Number(params.value.start) || 0)
  const rawEnd = params.value.end
  const end = rawEnd !== '' && Number(rawEnd) > 0 ? Math.min(Number(rawEnd), p.duration || Number(rawEnd)) : p.duration
  const clip = Math.max(0, (end || 0) - start)
  let n = Math.round(clip * fps)
  if (fpsMode.value === 'source' && start === 0 && rawEnd === '' && !params.value.max_frames) n = p.nb_frames
  if (params.value.max_frames) n = Math.min(n, params.value.max_frames)
  return Math.max(1, n)
})

const effectiveFps = computed(() => exportFps.value || project.value?.fps || 24)
const pages = computed(() => Math.max(1, Math.ceil((project.value?.frames.length ?? 0) / perPage.value)))
const pagedFrames = computed(() => {
  const frames = project.value?.frames ?? []
  const start = (page.value - 1) * perPage.value
  return frames.slice(start, start + perPage.value)
})

const step = computed(() => {
  if (project.value) return 3
  if (probeReady.value) return 2
  return 1
})

/* ---------------- 环境与项目 ---------------- */

async function refreshEnv() {
  try {
    const data = await framesApi.env()
    env.value = data
    projects.value = data.projects ?? []
  } catch {
    /* api 层已提示 */
  }
}

async function refreshProjects() {
  try {
    const res = await framesApi.projects()
    projects.value = res.projects ?? []
  } catch {
    /* 忽略 */
  }
}

async function loadProject(pid: string) {
  try {
    const res = await framesApi.project(pid)
    project.value = res.project
    selected.value = []
    page.value = 1
    exportFps.value = res.project.fps
  } catch {
    /* api 层已提示 */
  }
}

function newProject() {
  project.value = null
  uploaded.value = []
  selected.value = []
  page.value = 1
  activeJob.value = null
  params.value.name = ''
  params.value.end = ''
  params.value.start = 0
  dropzone.value?.clear()
}

async function removeProject(pid: string) {
  try {
    await ElMessageBox.confirm('删除该项目及其全部帧图片和导出文件？此操作不可恢复。', '删除项目', {
      type: 'warning',
    })
  } catch {
    return
  }
  await framesApi.remove(pid)
  if (project.value?.id === pid) project.value = null
  await refreshProjects()
  ElMessage.success('项目已删除')
}

async function cleanStaging() {
  try {
    const res = await cleanupUploads(0)
    ElMessage.success(`已清理 ${res.removed} 个暂存文件，释放 ${res.freed}`)
  } catch (e) {
    ElMessage.error((e as Error).message || '清理失败')
  }
}

/* ---------------- 任务轮询 ---------------- */

function stopPoll() {
  if (pollTimer !== null) window.clearTimeout(pollTimer)
  pollTimer = null
}

function pollJob(jid: string, onDone: (result: Record<string, unknown>) => void) {
  stopPoll()
  const tick = async () => {
    try {
      const job = await framesApi.job(jid)
      activeJob.value = job
      if (job.status === 'running') {
        pollTimer = window.setTimeout(() => void tick(), 350)
        return
      }
      activeJob.value = null
      if (job.status === 'done') onDone(job.result ?? {})
      else ElMessage.error(job.error || '任务失败')
    } catch {
      activeJob.value = null
    }
  }
  void tick()
}

async function cancelActive() {
  if (!activeJob.value) return
  await framesApi.cancel(activeJob.value.id)
  ElMessage.info('已请求取消任务')
}

/* ---------------- 拆帧 ---------------- */

async function startExtract() {
  if (!probeReady.value || busy.value || activeJob.value) return
  busy.value = true
  try {
    const payload = {
      upload_id: currentUploadId.value,
      name: params.value.name.trim() || undefined,
      fps_mode: fpsMode.value,
      fps: Number(params.value.fps) || probe.value?.fps || 24,
      start: Number(params.value.start) || 0,
      end: params.value.end === '' ? null : Number(params.value.end),
      format: params.value.format,
      scale_width: Number(params.value.scale_width) || 0,
      max_frames: Number(params.value.max_frames) || 0,
    }
    const res = await framesApi.extract(payload)
    pollJob(res.job_id, async (result) => {
      ElMessage.success(`拆帧完成，共 ${result.frames ?? 0} 张图片`)
      await refreshProjects()
      if (result.project_id) await loadProject(String(result.project_id))
    })
  } finally {
    busy.value = false
  }
}

/* ---------------- 帧编辑 ---------------- */

function frameUrl(frame: { file: string; thumb: string; has_thumb: boolean }, large = false) {
  if (!project.value) return ''
  return large || !frame.has_thumb
    ? framesApi.mediaUrl(project.value.id, 'frames', frame.file)
    : framesApi.mediaUrl(project.value.id, 'thumbs', frame.thumb)
}

function toggleSelect(id: string) {
  const set = new Set(selected.value)
  if (set.has(id)) set.delete(id)
  else set.add(id)
  selected.value = Array.from(set)
}

function selectPage(check: boolean) {
  const set = new Set(selected.value)
  for (const f of pagedFrames.value) {
    if (check) set.add(f.id)
    else set.delete(f.id)
  }
  selected.value = Array.from(set)
}

async function applyEdit(action: EditPayload['action'], ids: string[] = [], uploadId?: string) {
  if (!project.value) return
  busy.value = true
  try {
    const res = await framesApi.edit(project.value.id, { action, ids, upload_id: uploadId })
    project.value = res.project
    selected.value = []
    exportFps.value = res.project.fps
    const last = Math.max(1, Math.ceil(res.project.frames.length / perPage.value))
    page.value = Math.min(page.value, last)
    ElMessage.success('帧序列已更新')
  } finally {
    busy.value = false
  }
}

async function removeSelected() {
  if (!selected.value.length) return
  try {
    await ElMessageBox.confirm(`确定删除选中的 ${selected.value.length} 帧？可用「撤销」恢复。`, '删除帧')
  } catch {
    return
  }
  await applyEdit('delete', [...selected.value])
}

async function doubleFrames() {
  try {
    await ElMessageBox.confirm('将在每一帧后插入一张占位帧，帧数翻倍并把合成帧率加倍。', '整段插帧 ×2')
  } catch {
    return
  }
  await applyEdit('double')
}

async function restoreFrames() {
  try {
    await ElMessageBox.confirm('还原为最初拆帧的帧序列？所有替换与补帧都会被丢弃（可撤销）。', '还原')
  } catch {
    return
  }
  await applyEdit('restore')
}

async function purgeUnused() {
  if (!project.value) return
  const res = await framesApi.purge(project.value.id)
  ElMessage.success(`已清理 ${res.removed} 个无用文件，释放 ${res.freed}`)
}

function openReplace(id: string) {
  replaceTarget.value = id
  replaceFiles.value = []
  replaceVisible.value = true
}

async function onReplaceUploaded(item: UploadedFile) {
  replaceVisible.value = false
  if (!replaceTarget.value || !item.upload_id) return
  await applyEdit('replace', [replaceTarget.value], item.upload_id)
  replaceTarget.value = ''
}

function onSourceUploaded(item: UploadedFile) {
  params.value.name = item.name.replace(/\.[^.]+$/, '')
  params.value.fps = Number(item.probe?.fps?.toFixed(3) ?? 24)
  params.value.end = ''
  params.value.start = 0
}

function openPreview(index: number) {
  previewIndex.value = index
  previewVisible.value = true
}

function replacePreviewFrame() {
  const frame = project.value?.frames[previewIndex.value]
  previewVisible.value = false
  if (frame) openReplace(frame.id)
}

function stepPreview(delta: number) {
  const total = project.value?.frames.length ?? 0
  if (!total) return
  previewIndex.value = (previewIndex.value + delta + total) % total
}

/* ---------------- 导出 ---------------- */

async function startExport() {
  if (!project.value || activeJob.value) return
  busy.value = true
  try {
    const pid = project.value.id
    const res = await framesApi.export(pid, { type: exportType.value, fps: effectiveFps.value })
    pollJob(res.job_id, async () => {
      ElMessage.success('导出完成')
      await loadProject(pid)
      await refreshProjects()
    })
  } finally {
    busy.value = false
  }
}

async function registerOutput(path: string) {
  try {
    await framesApi.registerOutput(path)
    ElMessage.success('已加入素材库')
  } catch {
    /* api 层已提示 */
  }
}

onMounted(() => {
  void refreshEnv()
})

onBeforeUnmount(() => {
  stopPoll()
})
</script>

<template>
  <div class="fs-view">
    <PageHeader
      eyebrow="04 — FRAME STUDIO"
      title="帧工坊 · 逐帧编辑"
      description="拖入视频即拆成帧序列，可替换、插入、整段 ×2 补帧，再重新合成 MP4 / GIF 或打包帧序列。"
    >
      <template #actions>
        <el-button @click="router.push('/tools')">返回创作工具</el-button>
        <el-button :loading="!env" @click="refreshEnv">刷新</el-button>
        <el-button @click="newProject">＋ 新拆帧</el-button>
      </template>
    </PageHeader>

    <el-alert
      v-if="env && !env.ffmpeg_available"
      class="fs-alert"
      type="warning"
      :closable="false"
      title="未检测到 ffmpeg"
      description="拆帧与导出需要 ffmpeg，请在「设置 → 工具」中配置路径。"
    />

    <div class="fs-steps">
      <div v-for="(label, i) in ['导入素材', '设置并拆帧', '补帧 / 替换', '导出']" :key="label" class="fs-steps__item" :class="{ 'is-active': step === i + 1, 'is-done': step > i + 1 }">
        <b>{{ i + 1 }}</b><span>{{ label }}</span>
      </div>
    </div>

    <div class="fs-layout">
      <aside class="fs-side">
        <div class="fs-side__head">
          <h3>项目</h3>
          <span class="text-xs text-muted">{{ projects.length }} 个</span>
        </div>
        <div class="fs-side__list wt-scroll">
          <button
            v-for="p in projects"
            :key="p.id"
            type="button"
            class="fs-side__item"
            :class="{ 'is-active': project?.id === p.id }"
            @click="loadProject(p.id)"
          >
            <span class="fs-side__name ellipsis">{{ p.name }}</span>
            <span class="text-xs text-muted">{{ p.frames }} 帧 · {{ p.width }}×{{ p.height }}</span>
            <span class="fs-side__del" title="删除项目" @click.stop="removeProject(p.id)">×</span>
          </button>
          <div v-if="!projects.length" class="fs-side__empty text-xs text-muted">暂无项目，先导入素材</div>
        </div>
        <div class="fs-side__foot">
          <p class="text-xs text-muted">
            所有帧与导出文件都保存在本机 D 盘工作区，不上传云端。
          </p>
          <div class="mono fs-side__path ellipsis" :title="env?.workspace">{{ env?.workspace || '—' }}</div>
          <button type="button" class="fs-link" @click="cleanStaging">清理暂存区</button>
        </div>
      </aside>

      <main class="fs-main">
        <!-- 1. 导入 -->
        <section class="fs-section">
          <div class="fs-section__head">
            <h2>导入素材</h2>
            <span class="text-xs text-muted">支持 mp4 / mov / mkv / webm / gif / apng / webp</span>
          </div>
          <FileDropZone
            ref="dropzone"
            v-model="uploaded"
            title="拖拽视频或动图到这里，或点击选择文件"
            subtitle="上传后即时解析分辨率、帧率、总帧数与时长，素材不出本机"
            accept="video/*,image/*,.gif,.apng,.webp,.mkv,.mov"
            :multiple="false"
            :directory="false"
            :max-files="1"
            :show-list="false"
            @uploaded="onSourceUploaded"
          />
        </section>

        <!-- 2. 拆帧设置 -->
        <section class="fs-section">
          <div class="fs-section__head">
            <h2>拆帧设置</h2>
            <span class="text-xs text-muted">
              {{ probe ? `${probe.width}×${probe.height} · ${probe.duration.toFixed(2)}s · ${probe.codec}` : '导入素材后自动计算预计帧数' }}
            </span>
          </div>

          <div class="fs-form">
            <label class="fs-field">
              <span>帧率模式</span>
              <el-radio-group v-model="fpsMode" size="small">
                <el-radio-button value="source">沿用原始帧率</el-radio-button>
                <el-radio-button value="custom">自定义帧率</el-radio-button>
              </el-radio-group>
            </label>
            <label class="fs-field">
              <span>目标帧率（fps）</span>
              <el-input-number v-model="params.fps" :min="1" :max="240" :step="1" :disabled="fpsMode === 'source'" size="small" controls-position="right" />
            </label>
            <label class="fs-field">
              <span>输出格式</span>
              <el-select v-model="params.format" size="small">
                <el-option value="png" label="PNG · 无损（推荐补帧）" />
                <el-option value="jpg" label="JPG · 体积小" />
                <el-option value="webp" label="WebP · 平衡" />
              </el-select>
            </label>
            <label class="fs-field">
              <span>缩放宽度（0 = 原尺寸）</span>
              <el-input-number v-model="params.scale_width" :min="0" :max="7680" :step="2" size="small" controls-position="right" />
            </label>
            <label class="fs-field">
              <span>起始时间（秒）</span>
              <el-input-number v-model="params.start" :min="0" :step="0.1" :precision="2" size="small" controls-position="right" />
            </label>
            <label class="fs-field">
              <span>结束时间（留空到结尾）</span>
              <el-input v-model="params.end" size="small" placeholder="自动" />
            </label>
            <label class="fs-field">
              <span>最大帧数（0 = 不限制）</span>
              <el-input-number v-model="params.max_frames" :min="0" :step="10" size="small" controls-position="right" />
            </label>
            <label class="fs-field">
              <span>项目名称</span>
              <el-input v-model="params.name" size="small" placeholder="默认使用素材文件名" />
            </label>
          </div>

          <div class="fs-estimate">
            <div>
              <span class="text-xs text-muted">预计输出</span>
              <strong>{{ probe ? estimatedFrames.toLocaleString('zh-CN') : '—' }}</strong>
              <span class="text-xs text-muted">张图片</span>
            </div>
            <span v-if="probe" class="text-xs text-muted">
              {{ Number((fpsMode === 'source' ? probe?.fps ?? 0 : params.fps).toFixed(2)) }} fps × 有效时长
              <template v-if="params.max_frames"> · 已限制 {{ params.max_frames }} 帧</template>
            </span>
            <span v-else class="text-xs text-muted">帧率 × 时长 = 帧数</span>
          </div>

          <div v-if="activeJob" class="fs-progress">
            <div class="fs-progress__head">
              <span>{{ activeJob.message }}</span>
              <span class="text-xs text-muted">{{ activeJob.progress.toFixed(0) }}%</span>
            </div>
            <div class="fs-progress__bar"><i :style="{ width: `${activeJob.progress}%` }" /></div>
          </div>

          <div class="fs-actions">
            <el-button type="primary" :disabled="!probeReady || Boolean(activeJob)" :loading="busy" @click="startExtract">开始拆帧</el-button>
            <el-button v-if="activeJob" @click="cancelActive">取消任务</el-button>
            <span class="text-xs text-muted">{{ probeReady ? '参数确认后即可开始' : '先导入素材' }}</span>
          </div>
        </section>

        <!-- 3. 帧工作台 -->
        <section v-if="project" class="fs-section">
          <div class="fs-section__head">
            <h2>帧工作台</h2>
            <span class="text-xs text-muted">
              {{ project.name }} · {{ project.frames.length }} 帧 · {{ project.fps }} fps · {{ project.width }}×{{ project.height }}
            </span>
          </div>

          <div class="fs-toolbar">
            <el-button size="small" @click="selectPage(true)">全选本页</el-button>
            <el-button size="small" @click="selectPage(false)">取消本页</el-button>
            <span class="text-xs text-muted">已选 {{ selected.length }} 帧</span>
            <div class="fs-toolbar__ops">
              <el-button size="small" :disabled="selected.length !== 1" :loading="busy" @click="openReplace(selected[0])">替换选中帧</el-button>
              <el-button size="small" :disabled="!selected.length" :loading="busy" @click="applyEdit('insert', [...selected])">后方插入补帧</el-button>
              <el-button size="small" :loading="busy" @click="doubleFrames">整段插帧 ×2</el-button>
              <el-button size="small" :disabled="!selected.length" :loading="busy" @click="removeSelected">删除</el-button>
              <el-button size="small" :disabled="!project.can_undo" :loading="busy" @click="applyEdit('undo')">撤销</el-button>
              <el-button size="small" :loading="busy" @click="restoreFrames">还原</el-button>
              <el-button size="small" text @click="purgeUnused">清理无用帧</el-button>
            </div>
          </div>

          <div class="fs-grid">
            <button
              v-for="(frame, i) in pagedFrames"
              :key="frame.id"
              type="button"
              class="fs-frame"
              :class="{ 'is-selected': selected.includes(frame.id) }"
              @click="toggleSelect(frame.id)"
              @dblclick="openPreview((page - 1) * perPage + i)"
            >
              <img :src="frameUrl(frame)" :alt="`第 ${(page - 1) * perPage + i + 1} 帧`" loading="lazy" />
              <span class="fs-frame__index">{{ (page - 1) * perPage + i + 1 }}</span>
              <span v-if="frame.type !== 'original'" class="fs-frame__badge">{{ frame.type === 'replaced' ? '替换' : '插入' }}</span>
            </button>
          </div>

          <div class="fs-pager">
            <el-button size="small" :disabled="page <= 1" @click="page--">上一页</el-button>
            <span class="text-xs text-muted">{{ page }} / {{ pages }}</span>
            <el-button size="small" :disabled="page >= pages" @click="page++">下一页</el-button>
            <el-select v-model="perPage" size="small" style="width: 108px" @change="page = 1">
              <el-option :value="24" label="24 / 页" />
              <el-option :value="48" label="48 / 页" />
              <el-option :value="96" label="96 / 页" />
            </el-select>
          </div>
        </section>

        <!-- 4. 导出 -->
        <section v-if="project" class="fs-section">
          <div class="fs-section__head">
            <h2>导出</h2>
            <span class="text-xs text-muted">按当前帧顺序合成，帧率随 ×2 插帧自动加倍</span>
          </div>
          <div class="fs-export">
            <el-radio-group v-model="exportType" size="small">
              <el-radio-button value="mp4">MP4 视频</el-radio-button>
              <el-radio-button value="gif">循环 GIF</el-radio-button>
              <el-radio-button value="zip">ZIP 帧序列</el-radio-button>
            </el-radio-group>
            <label class="fs-export__fps">
              <span class="text-xs text-muted">合成帧率</span>
              <el-input-number v-model="exportFps" :min="1" :max="240" size="small" controls-position="right" />
            </label>
            <el-button type="primary" size="small" :disabled="Boolean(activeJob)" :loading="busy" @click="startExport">开始导出</el-button>
          </div>

          <div v-if="project.exports?.length" class="fs-exports">
            <div v-for="item in project.exports" :key="item.path" class="fs-exports__item">
              <span class="ellipsis fs-exports__name" :title="item.name">{{ item.name }}</span>
              <span class="text-xs text-muted">{{ formatBytes(item.size) }} · {{ item.frames }} 帧 · {{ formatShortDateTime(item.created_at) }}</span>
              <a class="fs-link" :href="framesApi.downloadUrl(item.path)" :download="item.name">下载</a>
              <button v-if="item.type !== 'zip'" type="button" class="fs-link" @click="registerOutput(item.path)">加入素材库</button>
            </div>
          </div>
        </section>
      </main>
    </div>

    <!-- 大图预览 -->
    <el-dialog v-model="previewVisible" title="帧预览" width="860px" destroy-on-close>
      <div v-if="project?.frames[previewIndex]" class="fs-preview">
        <img :src="frameUrl(project.frames[previewIndex], true)" alt="帧预览" />
      </div>
      <template #footer>
        <div class="fs-preview__foot">
          <el-button size="small" @click="stepPreview(-1)">上一帧</el-button>
          <span class="text-xs text-muted">{{ previewIndex + 1 }} / {{ project?.frames.length ?? 0 }}</span>
          <el-button size="small" @click="stepPreview(1)">下一帧</el-button>
          <el-button
            v-if="project?.frames[previewIndex]"
            size="small"
            type="primary"
            @click="replacePreviewFrame"
          >
            替换当前帧
          </el-button>
        </div>
      </template>
    </el-dialog>

    <!-- 替换帧图片上传（同一套拖入 / 点击） -->
    <el-dialog v-model="replaceVisible" title="上传替换图片" width="520px" destroy-on-close>
      <p class="text-xs text-muted">图片会统一缩放到 {{ project?.width }}×{{ project?.height }} 并转成项目格式，保证可重新合成。</p>
      <FileDropZone
        v-model="replaceFiles"
        title="拖拽图片到这里，或点击选择"
        subtitle="PNG / JPG / WebP，单张即可"
        accept="image/*"
        :multiple="false"
        :directory="false"
        :max-files="1"
        :show-probe="false"
        :show-list="false"
        compact
        hide-storage-hint
        @uploaded="onReplaceUploaded"
      />
    </el-dialog>
  </div>
</template>

<style scoped>
.fs-view {
  display: flex;
  flex-direction: column;
}

.fs-alert {
  margin-bottom: var(--sp-4);
  border-radius: var(--r-lg);
}

.fs-steps {
  display: flex;
  align-items: center;
  gap: var(--sp-2);
  margin-bottom: var(--sp-5);
  font-size: 11.5px;
  color: var(--text-secondary);
}

.fs-steps__item {
  display: flex;
  align-items: center;
  gap: 7px;
  white-space: nowrap;
}

.fs-steps__item b {
  display: grid;
  place-items: center;
  width: 22px;
  height: 22px;
  border: 1px solid var(--border-base);
  border-radius: 50%;
  font-size: 10px;
  font-weight: 700;
}

.fs-steps__item.is-active {
  color: var(--brand-primary);
}

.fs-steps__item.is-active b {
  border-color: var(--brand-primary);
  background: var(--brand-primary-soft);
}

.fs-steps__item.is-done b {
  border-color: var(--brand-primary);
  color: var(--brand-primary);
}

.fs-layout {
  display: grid;
  grid-template-columns: 220px minmax(0, 1fr);
  gap: var(--sp-5);
  align-items: start;
}

.fs-side {
  display: flex;
  flex-direction: column;
  gap: var(--sp-2);
  position: sticky;
  top: var(--sp-4);
}

.fs-side__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.fs-side__head h3 {
  font-size: 13px;
  font-weight: 650;
  color: var(--text-primary);
}

.fs-side__list {
  display: flex;
  flex-direction: column;
  gap: 4px;
  max-height: 460px;
  overflow-y: auto;
}

.fs-side__item {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: var(--sp-2) var(--sp-3);
  border: 1px solid var(--border-light);
  border-radius: var(--r-md);
  background: transparent;
  text-align: left;
  font-family: inherit;
  cursor: pointer;
  color: var(--text-secondary);
}

.fs-side__item.is-active {
  border-color: var(--brand-primary);
  background: var(--brand-primary-soft);
}

.fs-side__name {
  font-size: 12px;
  font-weight: 600;
  color: var(--text-primary);
}

.fs-side__del {
  align-self: flex-end;
  font-size: 14px;
  color: var(--text-muted);
}

.fs-side__del:hover {
  color: var(--accent-red, #e05a5a);
}

.fs-side__empty {
  padding: var(--sp-4) 0;
}

.fs-side__foot {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding-top: var(--sp-3);
  border-top: 1px dashed var(--border-light);
}

.fs-side__path {
  font-size: 10px;
  color: var(--text-muted);
}

.fs-link {
  align-self: flex-start;
  border: 0;
  background: none;
  padding: 0;
  color: var(--brand-primary);
  font-size: 11.5px;
  font-family: inherit;
  text-decoration: none;
  cursor: pointer;
}

.fs-main {
  display: flex;
  flex-direction: column;
  gap: var(--sp-5);
  min-width: 0;
}

.fs-section {
  display: flex;
  flex-direction: column;
  gap: var(--sp-3);
  padding: var(--sp-5);
  border: 1px solid var(--border-light);
  border-radius: var(--r-lg);
  /* 工作台原生卡片底色：给表单文字稳定的衬底，避免直接压在壁纸上不可读 */
  background: var(--bg-surface-2);
}

/* 壁纸背景下弱化色对比不足，页面内辅助文字统一提到次级文字色 */
.fs-view .text-muted {
  color: var(--text-secondary);
}

.fs-section__head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: var(--sp-3);
  flex-wrap: wrap;
}

.fs-section__head h2 {
  font-size: 14px;
  font-weight: 650;
  color: var(--text-primary);
}

.fs-form {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(210px, 1fr));
  gap: var(--sp-3);
}

.fs-field {
  display: flex;
  flex-direction: column;
  gap: 5px;
  font-size: 11.5px;
  font-weight: 600;
  color: var(--text-secondary);
}

.fs-estimate {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--sp-3);
  flex-wrap: wrap;
  padding: var(--sp-3) var(--sp-4);
  border: 1px dashed var(--border-base);
  border-radius: var(--r-md);
  background: var(--bg-surface-2);
}

.fs-estimate > div {
  display: flex;
  align-items: baseline;
  gap: var(--sp-2);
}

.fs-estimate strong {
  font-size: 22px;
  font-weight: 700;
  color: var(--brand-primary);
}

.fs-progress {
  display: flex;
  flex-direction: column;
  gap: 5px;
  font-size: 11.5px;
  color: var(--text-secondary);
}

.fs-progress__head {
  display: flex;
  justify-content: space-between;
}

.fs-progress__bar {
  height: 6px;
  overflow: hidden;
  border-radius: var(--r-full);
  background: var(--bg-fill);
}

.fs-progress__bar i {
  display: block;
  height: 100%;
  background: var(--brand-primary);
  transition: width 0.25s ease-out;
}

.fs-actions,
.fs-export,
.fs-toolbar {
  display: flex;
  align-items: center;
  gap: var(--sp-2);
  flex-wrap: wrap;
}

.fs-toolbar__ops {
  display: flex;
  gap: var(--sp-2);
  flex-wrap: wrap;
  margin-left: auto;
}

.fs-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(124px, 1fr));
  gap: var(--sp-2);
}

.fs-frame {
  position: relative;
  display: block;
  padding: 0;
  overflow: hidden;
  aspect-ratio: 16 / 9;
  border: 1px solid var(--border-light);
  border-radius: var(--r-sm);
  background: var(--bg-sunken);
  cursor: pointer;
}

.fs-frame.is-selected {
  border-color: var(--brand-primary);
  box-shadow: 0 0 0 2px var(--brand-primary-soft);
}

.fs-frame img {
  width: 100%;
  height: 100%;
  object-fit: cover;
}

.fs-frame__index {
  position: absolute;
  left: 4px;
  bottom: 4px;
  padding: 1px 5px;
  border-radius: var(--r-xs);
  background: color-mix(in srgb, var(--bg-sunken) 80%, transparent);
  font-size: 10px;
  color: var(--text-primary);
}

.fs-frame__badge {
  position: absolute;
  right: 4px;
  top: 4px;
  padding: 1px 5px;
  border-radius: var(--r-xs);
  background: var(--brand-primary);
  color: #fff;
  font-size: 9px;
}

.fs-pager {
  display: flex;
  align-items: center;
  gap: var(--sp-2);
}

.fs-export__fps {
  display: flex;
  align-items: center;
  gap: var(--sp-2);
}

.fs-exports {
  display: flex;
  flex-direction: column;
  gap: var(--sp-2);
}

.fs-exports__item {
  display: flex;
  align-items: center;
  gap: var(--sp-3);
  padding: var(--sp-2) 0;
  border-bottom: 1px dashed var(--border-light);
  font-size: 11.5px;
}

.fs-exports__name {
  flex: 1;
  min-width: 0;
  color: var(--text-primary);
}

.fs-preview img {
  display: block;
  width: 100%;
  max-height: 62vh;
  object-fit: contain;
}

.fs-preview__foot {
  display: flex;
  align-items: center;
  gap: var(--sp-3);
  flex-wrap: wrap;
}

@media (max-width: 900px) {
  .fs-layout {
    grid-template-columns: 1fr;
  }
  .fs-side {
    position: static;
  }
  .fs-side__list {
    max-height: 180px;
  }
}
</style>
