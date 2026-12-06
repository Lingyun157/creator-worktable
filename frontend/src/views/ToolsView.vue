<script setup lang="ts">
/**
 * 创作工具页（API.md 第十三章）
 *
 * - 工具卡片矩阵：GET /tools，按 group 分组，不可用工具置灰并引导去「设置」
 * - 每种工具一个表单弹窗（ToolFormDialog 调度），提交后订阅任务并跳转「下载记录」
 * - 底部展示本次会话提交过的工具任务，实时进度 + 产出路径查看
 */
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { toolApi } from '@/api'
import { useSettingStore, useTaskStore } from '@/stores'
import { TASK_TYPE_LABELS } from '@/types/common'
import { formatShortDateTime } from '@/utils/format'
import PageHeader from '@/components/PageHeader.vue'
import EmptyState from '@/components/EmptyState.vue'
import TaskProgress from '@/components/TaskProgress.vue'
import TaskControlButtons from '@/components/TaskControlButtons.vue'
import ToolCard from '@/components/tools/ToolCard.vue'
import ToolFormDialog from '@/components/tools/ToolFormDialog.vue'
import type { TaskStatus, TaskType } from '@/types/common'
import type { ToolInfo } from '@/types/tool'
import type { ToolFormSubmit } from '@/components/tools/types'

const router = useRouter()
const taskStore = useTaskStore()
const settingStore = useSettingStore()

/** group → 中文名兜底（后端若给出新分组则直接展示原值） */
const GROUP_LABELS: Record<string, string> = {
  media: '媒体处理',
  efficiency: '创作效率',
  enhance: '画质增强',
  frame: '逐帧工作台',
}

const tools = ref<ToolInfo[]>([])
const loading = ref(false)
const loadError = ref(false)
const ffmpegAvailable = ref(true)

const activeTool = ref<ToolInfo | null>(null)
const dialogVisible = ref(false)

interface RecentTool {
  id: string
  toolName: string
  at: string
}

const recent = ref<RecentTool[]>([])
const outputs = ref<Record<string, string[]>>({})
const outputLoading = ref('')

const availableCount = computed(() => tools.value.filter((t) => t.available !== false).length)

const groups = computed(() => {
  const map = new Map<string, ToolInfo[]>()
  for (const tool of tools.value) {
    const key = tool.group || 'other'
    const list = map.get(key)
    if (list) list.push(tool)
    else map.set(key, [tool])
  }
  return Array.from(map, ([key, items]) => ({
    key,
    label: GROUP_LABELS[key] ?? key,
    items,
  }))
})

async function loadTools() {
  loading.value = true
  loadError.value = false
  try {
    const data = await toolApi.list()
    tools.value = data.tools ?? []
    ffmpegAvailable.value = data.ffmpeg_available !== false
    // 回写 settingStore 缓存，供「设置」页复用（避免重复探测）
    settingStore.tools = tools.value
    settingStore.ffmpegAvailable = ffmpegAvailable.value
  } catch {
    loadError.value = true
    tools.value = []
  } finally {
    loading.value = false
  }
}

function goSettings() {
  void router.push('/settings')
}

function openTool(tool: ToolInfo) {
  if (tool.available === false) {
    const deps = (tool.missing_deps ?? []).join('、') || '依赖组件'
    ElMessageBox.confirm(
      `「${tool.name}」缺少 ${deps}，请先在「设置」中配置依赖路径后再使用。`,
      '工具暂不可用',
      { type: 'warning', confirmButtonText: '去设置', cancelButtonText: '稍后再说' },
    )
      .then(() => {
        void router.push('/settings')
      })
      .catch(() => {
        /* 用户选择稍后再说 */
      })
    return
  }
  // 帧工坊是连续会话式工作台，单独占一个页面，不套用表单弹窗
  if (tool.key === 'frame_studio') {
    void router.push('/tools/frames')
    return
  }
  // 抖音CLI 是账号授权 + 查询工作台，单独占一个页面
  if (tool.key === 'douyin_cli') {
    void router.push('/tools/douyin')
    return
  }
  activeTool.value = tool
  dialogVisible.value = true
}

function onSubmitted(payload: ToolFormSubmit) {
  const name = activeTool.value?.name ?? '工具任务'
  if (payload.taskIds.length > 0) {
    taskStore.subscribe(payload.taskIds)
    const now = new Date().toISOString()
    recent.value = [
      ...payload.taskIds.map((id) => ({ id, toolName: name, at: now })),
      ...recent.value,
    ].slice(0, 20)
  }
  ElMessage.success(payload.message || `已创建 ${payload.taskIds.length} 个任务`)
  void router.push('/records')
}

function removeRecent(id: string) {
  recent.value = recent.value.filter((item) => item.id !== id)
}

function statusOf(id: string): TaskStatus {
  return taskStore.getTask(id)?.status ?? 'queued'
}

function labelOf(item: RecentTool): string {
  const task = taskStore.getTask(item.id)
  if (!task) return item.toolName
  return TASK_TYPE_LABELS[task.type as TaskType] ?? item.toolName
}

function canViewOutput(id: string): boolean {
  const task = taskStore.getTask(id)
  return task?.status === 'success' && Boolean(task.result?.output_paths?.length)
}

async function viewOutput(id: string) {
  outputLoading.value = id
  try {
    const res = await toolApi.output(id)
    const paths = res.output_paths ?? []
    outputs.value = { ...outputs.value, [id]: paths }
    if (paths.length === 0) ElMessage.info('该任务暂无产出文件')
  } catch {
    /* 业务错误（如 10002 不存在）已由 api 层提示 */
  } finally {
    outputLoading.value = ''
  }
}

onMounted(() => {
  if (!settingStore.loaded) void settingStore.loadSettings()
  void loadTools()
})
</script>

<template>
  <div class="tools-view">
    <PageHeader
      eyebrow="04 — STUDIO"
      title="创作工具"
      description="格式转换、片段截取、音视频分离、画质压缩、时长统计、字幕提取、封面裁剪与逐帧编辑；素材可直接拖入。"
    >
      <template #actions>
        <el-button :loading="loading" @click="loadTools">
          刷新工具清单
        </el-button>
        <el-button @click="goSettings">
          工具设置
        </el-button>
      </template>
    </PageHeader>

    <el-alert
      v-if="!ffmpegAvailable && !loadError"
      class="tools-view__alert"
      type="warning"
      :closable="false"
      title="未检测到 ffmpeg"
      description="大部分媒体处理工具（格式转换、片段截取、音视频分离、画质压缩、字幕提取、封面裁剪）需要 ffmpeg 才能使用，请在「设置 → 工具」中配置 ffmpeg 路径。"
    />

    <div v-loading="loading" class="tools-view__content">
      <EmptyState
        v-if="loadError"
        error
        size="large"
        title="工具清单加载失败"
        description="无法获取工具列表，请确认后端服务已启动后重试。"
      >
        <el-button type="primary" @click="loadTools">重新加载</el-button>
      </EmptyState>

      <EmptyState
        v-else-if="!loading && tools.length === 0"
        size="large"
        title="暂无可用工具"
        description="后端未返回任何工具卡片，请检查服务版本或稍后重试。"
      >
        <el-button @click="loadTools">重新加载</el-button>
      </EmptyState>

      <template v-else>
        <div class="tools-view__summary text-xs text-muted wt-reveal wt-reveal--soft" v-reveal>
          共 {{ tools.length }} 个工具，其中 {{ availableCount }} 个可用
        </div>

        <section v-for="(group, gi) in groups" :key="group.key" class="tools-view__group">
          <div class="wt-section-head wt-reveal wt-reveal--soft" v-reveal>
            <span class="wt-section-head__index">{{ String(gi + 1).padStart(2, '0') }}</span>
            <span class="wt-section-head__title">{{ group.label }}</span>
            <span class="wt-section-head__hint">{{ group.items.length }} 个工具</span>
          </div>
          <div class="wt-grid-auto" v-reveal-group>
            <div
              v-for="(tool, ti) in group.items"
              :key="tool.key"
              class="wt-reveal grid-cell"
              v-reveal
              :style="{ '--reveal-delay': `${Math.min(ti, 9) * 55}ms` }"
            >
              <ToolCard :tool="tool" @open="openTool" />
            </div>
          </div>
        </section>
      </template>
    </div>

    <section v-if="recent.length" class="wt-card tools-view__recent">
      <div class="wt-card__header">
        <div class="wt-card__title">
          最近提交的工具任务
        </div>
        <el-button size="small" text @click="recent = []">清空列表</el-button>
      </div>
      <div class="wt-card__body tools-view__recent-body">
        <div v-for="item in recent" :key="item.id" class="recent-item">
          <div class="recent-item__head">
            <span class="recent-item__name">{{ labelOf(item) }}</span>
            <span class="recent-item__id mono text-xs text-muted">{{ item.id }}</span>
            <span class="text-xs text-muted">{{ formatShortDateTime(item.at) }}</span>
          </div>

          <TaskProgress :task-id="item.id" size="mini" />

          <div class="recent-item__ops">
            <el-button
              v-if="canViewOutput(item.id)"
              size="small"
              text
              type="primary"
              :loading="outputLoading === item.id"
              @click="viewOutput(item.id)"
            >
              查看产出
            </el-button>
            <TaskControlButtons
              :task-id="item.id"
              :status="statusOf(item.id)"
              deletable
              @deleted="removeRecent(item.id)"
            />
          </div>

          <div v-if="outputs[item.id]?.length" class="recent-item__paths">
            <el-tag
              v-for="path in outputs[item.id]"
              :key="path"
              size="small"
              effect="plain"
              class="recent-item__path"
            >
              {{ path }}
            </el-tag>
          </div>
        </div>
      </div>
    </section>

    <ToolFormDialog v-model="dialogVisible" :tool="activeTool" @submitted="onSubmitted" />
  </div>
</template>

<style scoped>
.tools-view {
  display: flex;
  flex-direction: column;
}

.tools-view__alert {
  margin-bottom: var(--sp-5);
  border-radius: var(--r-lg);
}

.tools-view__content {
  min-height: 240px;
}

.tools-view__summary {
  margin-bottom: var(--sp-5);
}

.tools-view__group {
  margin-bottom: var(--sp-7);
}

/* 工具网格单元：揭示包装层撑满，卡片等高 */
.tools-view__group .grid-cell {
  display: flex;
}

.tools-view__group .grid-cell > .tool-card {
  flex: 1;
}

.tools-view__recent {
  margin-top: var(--sp-6);
}

.tools-view__recent-body {
  display: grid;
  gap: var(--sp-3);
  grid-template-columns: repeat(auto-fill, minmax(320px, 1fr));
}

.recent-item {
  display: flex;
  flex-direction: column;
  gap: var(--sp-2);
  padding: var(--sp-3) var(--sp-4);
  border: 1px solid var(--border-light);
  border-radius: var(--r-md);
  background: var(--bg-surface-2);
}

.recent-item__head {
  display: flex;
  align-items: center;
  gap: var(--sp-2);
  flex-wrap: wrap;
}

.recent-item__name {
  font-size: 13px;
  font-weight: 600;
  color: var(--text-primary);
}

.recent-item__id {
  padding: 1px 6px;
  border-radius: var(--r-xs);
  background: var(--bg-sunken);
}

.recent-item__ops {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--sp-2);
  flex-wrap: wrap;
}

.recent-item__paths {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.recent-item__path {
  max-width: 100%;
  justify-content: flex-start;
  overflow: hidden;
  text-overflow: ellipsis;
}
</style>
