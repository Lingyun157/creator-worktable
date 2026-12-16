<script setup lang="ts">
/**
 * 智能研究工作台（PRD V1.1 · FR-12）
 *
 * 把毕设新增的智能能力统一呈现：数据集构建、智能标注、MCP/Skill、
 * 工作流与发布门禁。所有操作复用后端真实接口，Mock 通道保证无授权可演示。
 */
import { computed, onMounted, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { researchApi } from '@/api'
import PageHeader from '@/components/PageHeader.vue'
import EmptyState from '@/components/EmptyState.vue'
import type {
  DatasetDetail,
  DatasetItem,
  DatasetStats,
  MCPTool,
  PublishApproval,
  PublishRecord,
  SkillMeta,
  WorkflowRun,
} from '@/types/research'

const activeTab = ref<'datasets' | 'annotate' | 'mcp' | 'workflow' | 'publish'>('datasets')
const busy = ref(false)

// ---- 数据集 ----
const datasets = ref<DatasetItem[]>([])
const stats = ref<DatasetStats | null>(null)
const current = ref<DatasetDetail | null>(null)
const newName = ref('')
const newDomain = ref('general')

async function loadDatasets() {
  busy.value = true
  try {
    const [list, s] = await Promise.all([researchApi.datasets(), researchApi.datasetStats()])
    datasets.value = list
    stats.value = s
  } finally {
    busy.value = false
  }
}

async function openDataset(id: number) {
  current.value = await researchApi.datasetDetail(id)
}

async function createDataset() {
  if (!newName.value.trim()) return ElMessage.warning('请填写数据集名称')
  await researchApi.createDataset({ name: newName.value.trim(), domain: newDomain.value })
  newName.value = ''
  ElMessage.success('数据集已创建')
  await loadDatasets()
}

async function splitDataset() {
  if (!current.value) return
  const r = await researchApi.splitDataset(current.value.id)
  ElMessage.success(`划分完成：训练 ${r.train_count} / 测试 ${r.test_count}（种子 ${r.seed}）`)
  await openDataset(current.value.id)
  await loadDatasets()
}

async function exportDataset() {
  if (!current.value) return
  const r = await researchApi.exportDataset(current.value.id)
  ElMessage.success(`已导出：训练 ${r.counts.train ?? 0} / 测试 ${r.counts.test ?? 0}`)
}

async function removeDataset(id: number) {
  await ElMessageBox.confirm('确认删除该数据集及其全部样本？', '删除数据集', { type: 'warning' })
  await researchApi.deleteDataset(id)
  if (current.value?.id === id) current.value = null
  ElMessage.success('已删除')
  await loadDatasets()
}

// ---- 智能标注 ----
const classifyPath = ref('')
const classifyHint = ref('')
const classifyMethod = ref<'model' | 'baseline'>('baseline')
const classifyResult = ref<{ labels: string[]; scores: Record<string, number>; method: string } | null>(null)
const classifierStatus = ref<{ trained: boolean } | null>(null)

async function loadClassifierStatus() {
  classifierStatus.value = await researchApi.classifyStatus()
}

async function doClassify() {
  if (!classifyPath.value.trim()) return ElMessage.warning('请填写图片或关键帧路径')
  busy.value = true
  try {
    classifyResult.value = await researchApi.classify({
      file_path: classifyPath.value.trim(),
      method: classifyMethod.value,
      hint: classifyHint.value,
      top_k: 3,
    })
  } finally {
    busy.value = false
  }
}

async function trainClassifier() {
  if (!current.value) return ElMessage.warning('请先选择一个已标注的数据集')
  busy.value = true
  try {
    const r = await researchApi.trainClassifier(current.value.id)
    ElMessage.success(`分类头训练完成：${r.classes.join(' / ')}，${r.sample_count} 条样本`)
    await loadClassifierStatus()
  } finally {
    busy.value = false
  }
}

// ---- MCP / Skill ----
const mcpTools = ref<MCPTool[]>([])
const skills = ref<SkillMeta[]>([])
const skillIntent = ref('')
const skillSelection = ref<{ selected: string; mode: string; reasons: string[] } | null>(null)
const selectedSkillBody = ref('')

async function loadMcp() {
  const [t, s] = await Promise.all([researchApi.mcpTools(true), researchApi.skills()])
  mcpTools.value = t.tools
  skills.value = s.skills
}

async function selectSkill() {
  if (!skillIntent.value.trim()) return ElMessage.warning('请描述任务意图')
  skillSelection.value = await researchApi.selectSkill(skillIntent.value.trim())
  if (skillSelection.value) {
    const full = await researchApi.skillDetail(skillSelection.value.selected)
    selectedSkillBody.value = full.body
  }
}

// ---- 工作流 ----
const workflows = ref<WorkflowRun[]>([])
const wfId = ref('')
const wfSteps = ref('[{"id":"a","type":"echo","params":{"value":"第一步"}},{"id":"b","type":"echo","params":{"value":"第二步"}}]')
const currentWf = ref<WorkflowRun | null>(null)

async function loadWorkflows() {
  workflows.value = await researchApi.workflows()
}

async function createWorkflow() {
  if (!wfId.value.trim()) return ElMessage.warning('请填写工作流标识')
  try {
    const steps = JSON.parse(wfSteps.value)
    currentWf.value = await researchApi.createWorkflow(wfId.value.trim(), steps)
    ElMessage.success('工作流已创建')
    await loadWorkflows()
  } catch {
    ElMessage.error('步骤 JSON 格式不正确')
  }
}

async function runWorkflow(run: WorkflowRun) {
  currentWf.value = await researchApi.runWorkflow(run.id)
  ElMessage.success(`执行完成：${currentWf.value.status}`)
  await loadWorkflows()
}

// ---- 发布门禁 ----
const publishTitle = ref('')
const publishPlatform = ref('mock')
const draftPreview = ref<Record<string, unknown> | null>(null)
const approval = ref<PublishApproval | null>(null)
const publishRecords = ref<PublishRecord[]>([])
const publishResult = ref<{ status: string; external_id: string | null } | null>(null)

function currentDraft() {
  return { title: publishTitle.value || '毕设演示投稿', file: '/tmp/demo.mp4' }
}

async function previewPublish() {
  draftPreview.value = await researchApi.publishPreview(publishPlatform.value, currentDraft())
  ElMessage.success('预览已生成，未产生外部副作用')
}

async function requestApproval() {
  approval.value = await researchApi.createApproval(currentDraft())
  ElMessage.success('已进入审批门禁，工作流暂停')
}

async function approve(approved: boolean) {
  if (!approval.value) return
  await researchApi.decideApproval(approval.value.approval_id, approved ? 'approved' : 'rejected')
  ElMessage.success(approved ? '审批通过' : '已拒绝发布')
}

async function confirmPublish() {
  if (!approval.value) return ElMessage.warning('请先创建并审批发布请求')
  publishResult.value = await researchApi.publishConfirm(
    publishPlatform.value,
    currentDraft(),
    approval.value.approval_id,
  )
  ElMessage.info(`发布状态：${publishResult.value.status}`)
  await loadPublishRecords()
}

async function loadPublishRecords() {
  publishRecords.value = await researchApi.publishRecords()
}

const statCards = computed(() => [
  { label: '数据集', value: stats.value?.dataset_count ?? '—', sub: `${stats.value?.sample_count ?? 0} 条样本` },
  { label: '已划分训练', value: stats.value?.by_split?.train ?? 0, sub: `测试 ${stats.value?.by_split?.test ?? 0}` },
  { label: 'MCP 工具', value: mcpTools.value.length, sub: `${skills.value.length} 个 Skill` },
  { label: '发布记录', value: publishRecords.value.length, sub: 'Mock / 抖音' },
])

onMounted(async () => {
  await Promise.all([loadDatasets(), loadClassifierStatus(), loadMcp(), loadWorkflows(), loadPublishRecords()])
})
</script>

<template>
  <div class="research-page">
    <PageHeader
      eyebrow="RESEARCH — 智能能力"
      title="智能研究工作台"
      description="数据集构建、智能标注、工具编排与发布门禁。每个能力都有基线对照与可复现记录。"
    />

    <div class="research-stats">
      <div v-for="card in statCards" :key="card.label" class="research-stat">
        <span class="research-stat__label">{{ card.label }}</span>
        <strong class="research-stat__value">{{ card.value }}</strong>
        <span class="research-stat__sub">{{ card.sub }}</span>
      </div>
    </div>

    <el-tabs v-model="activeTab" class="research-tabs">
      <!-- 数据集 -->
      <el-tab-pane label="数据集构建" name="datasets">
        <div class="dy-toolbar">
          <el-input v-model="newName" placeholder="新数据集名称" clearable style="width: 220px" />
          <el-select v-model="newDomain" style="width: 150px">
            <el-option label="通用" value="general" />
            <el-option label="游戏" value="game" />
            <el-option label="电商" value="ecommerce" />
            <el-option label="生活" value="life" />
            <el-option label="科技" value="tech" />
          </el-select>
          <el-button type="primary" :loading="busy" @click="createDataset">创建</el-button>
          <el-button :loading="busy" @click="loadDatasets">刷新</el-button>
        </div>

        <div class="research-split">
          <div class="research-list">
            <div v-if="!datasets.length"><EmptyState title="还没有数据集" description="先创建一个数据集，再从素材库导入样本。" size="small" /></div>
            <button
              v-for="d in datasets"
              :key="d.id"
              class="research-item"
              :class="{ 'is-active': current?.id === d.id }"
              @click="openDataset(d.id)"
            >
              <span class="research-item__title">{{ d.name }}</span>
              <span class="research-item__meta">{{ d.domain }} · {{ d.sample_count }} 条 · 训练 {{ d.train_count }} / 测试 {{ d.test_count }}</span>
            </button>
          </div>

          <div class="research-detail">
            <template v-if="current">
              <div class="research-detail__head">
                <h3>{{ current.name }}</h3>
                <div class="dy-toolbar">
                  <el-button size="small" type="primary" @click="splitDataset">固定种子划分</el-button>
                  <el-button size="small" @click="exportDataset">导出 JSONL</el-button>
                  <el-button size="small" type="danger" plain @click="removeDataset(current.id)">删除</el-button>
                </div>
              </div>
              <p class="research-hint">种子 {{ current.split_seed }} · 训练比例 {{ current.train_ratio }} · 来源与血缘随导出一并落盘</p>
              <el-table :data="current.samples" size="small" max-height="360">
                <el-table-column prop="file_path" label="样本文件" show-overflow-tooltip />
                <el-table-column prop="domain" label="领域" width="100" />
                <el-table-column label="标签" width="160">
                  <template #default="{ row }">{{ (row.labels || []).join('、') || '—' }}</template>
                </el-table-column>
                <el-table-column prop="label_source" label="来源" width="90" />
                <el-table-column prop="split" label="划分" width="100" />
              </el-table>
            </template>
            <EmptyState v-else title="未选择数据集" description="从左侧选择一个数据集查看样本与划分。" size="small" />
          </div>
        </div>
      </el-tab-pane>

      <!-- 智能标注 -->
      <el-tab-pane label="智能标注" name="annotate">
        <p class="research-hint">轻量视觉特征 + 线性分类头；关键词规则作为 E1 基线。分类头未训练时请先在数据集页训练。</p>
        <div class="dy-toolbar">
          <el-input v-model="classifyPath" placeholder="图片或关键帧绝对路径" clearable style="width: 340px" />
          <el-input v-model="classifyHint" placeholder="基线文本线索（可选）" clearable style="width: 180px" />
          <el-radio-group v-model="classifyMethod">
            <el-radio-button value="model">分类头</el-radio-button>
            <el-radio-button value="baseline">关键词基线</el-radio-button>
          </el-radio-group>
          <el-button type="primary" :loading="busy" @click="doClassify">标注</el-button>
          <el-button :loading="busy" @click="trainClassifier">训练分类头</el-button>
        </div>
        <p class="research-hint">分类头状态：{{ classifierStatus?.trained ? '已训练' : '未训练' }}</p>
        <div v-if="classifyResult" class="research-result">
          <div v-for="(score, label) in classifyResult.scores" :key="label" class="research-score">
            <span>{{ label }}</span>
            <div class="research-score__bar"><i :style="{ width: `${Math.round(score * 100)}%` }" /></div>
            <b>{{ Math.round(score * 100) }}%</b>
          </div>
        </div>
        <EmptyState v-else title="还没有标注结果" description="填写文件路径后点击标注。" size="small" />
      </el-tab-pane>

      <!-- MCP / Skill -->
      <el-tab-pane label="MCP 与 Skill" name="mcp">
        <div class="research-split">
          <div class="research-list">
            <h3 class="research-subtitle">MCP 工具（{{ mcpTools.length }}）</h3>
            <div v-for="t in mcpTools" :key="t.name" class="research-item is-static">
              <span class="research-item__title">{{ t.title || t.name }}</span>
              <span class="research-item__meta">{{ t.annotations.readOnlyHint ? '只读' : '可写' }} · {{ t.description.slice(0, 40) }}</span>
            </div>
          </div>
          <div class="research-detail">
            <h3 class="research-subtitle">Skill 自动选择（E2）</h3>
            <div class="dy-toolbar">
              <el-input v-model="skillIntent" placeholder="描述任务，如：帮我下载几个游戏视频素材" clearable style="width: 360px" />
              <el-button type="primary" @click="selectSkill">选择 Skill</el-button>
            </div>
            <p v-if="skillSelection" class="research-hint">
              选中：{{ skillSelection.selected }} · 模式：{{ skillSelection.mode }} · 依据：{{ skillSelection.reasons.join('、') || '无' }}
            </p>
            <pre v-if="selectedSkillBody" class="research-pre">{{ selectedSkillBody }}</pre>
            <EmptyState v-else title="尚未加载 Skill 正文" description="描述任务意图后查看渐进式披露效果。" size="small" />
          </div>
        </div>
      </el-tab-pane>

      <!-- 工作流 -->
      <el-tab-pane label="工作流" name="workflow">
        <div class="dy-toolbar">
          <el-input v-model="wfId" placeholder="工作流标识" clearable style="width: 200px" />
          <el-input v-model="wfSteps" placeholder="步骤 JSON" style="width: 460px" />
          <el-button type="primary" @click="createWorkflow">创建</el-button>
        </div>
        <div v-for="w in workflows" :key="w.id" class="research-item is-static">
          <span class="research-item__title">{{ w.workflow_id }} · {{ w.id }}</span>
          <span class="research-item__meta">状态 {{ w.status }} · 步骤 {{ w.current_step }}/{{ w.step_count }} · 重试 {{ w.retry_count }}</span>
          <el-button size="small" @click="runWorkflow(w)">执行 / 继续</el-button>
        </div>
        <pre v-if="currentWf" class="research-pre">{{ JSON.stringify(currentWf.checkpoint, null, 2) }}</pre>
        <EmptyState v-if="!workflows.length" title="还没有工作流" description="创建一个工作流查看检查点与恢复。" size="small" />
      </el-tab-pane>

      <!-- 发布门禁 -->
      <el-tab-pane label="发布门禁" name="publish">
        <p class="research-hint">发布是不可逆操作：预览无副作用 → 创建审批暂停 → 人工确认 → 携带 confirmToken 发布。无授权时用 Mock 通道演示。</p>
        <div class="dy-toolbar">
          <el-input v-model="publishTitle" placeholder="投稿标题" clearable style="width: 260px" />
          <el-select v-model="publishPlatform" style="width: 140px">
            <el-option label="Mock（演示）" value="mock" />
            <el-option label="抖音（真实）" value="douyin" />
          </el-select>
          <el-button @click="previewPublish">预览</el-button>
          <el-button type="primary" @click="requestApproval">创建审批</el-button>
        </div>
        <pre v-if="draftPreview" class="research-pre">{{ JSON.stringify(draftPreview, null, 2) }}</pre>

        <div v-if="approval" class="research-approval">
          <h3>审批门禁 · {{ approval.approval_id }}</h3>
          <p class="research-hint">{{ approval.notice }}</p>
          <div class="dy-toolbar">
            <el-button type="success" @click="approve(true)">批准</el-button>
            <el-button type="danger" plain @click="approve(false)">拒绝</el-button>
            <el-button type="primary" @click="confirmPublish">确认发布</el-button>
          </div>
        </div>

        <div v-if="publishResult" class="research-hint">发布结果：{{ publishResult.status }} · {{ publishResult.external_id ?? '无外部 ID' }}</div>
        <el-table :data="publishRecords" size="small" max-height="300" style="margin-top: 12px">
          <el-table-column prop="id" label="发布 ID" />
          <el-table-column prop="platform" label="平台" width="100" />
          <el-table-column prop="adapter" label="适配器" width="100" />
          <el-table-column prop="status" label="状态" width="100" />
          <el-table-column prop="external_id" label="外部 ID" />
        </el-table>
        <EmptyState v-if="!publishRecords.length" title="还没有发布记录" description="走一遍审批门禁后查看记录。" size="small" />
      </el-tab-pane>
    </el-tabs>
  </div>
</template>

<style scoped>
.research-page { padding-bottom: 32px; }
.research-stats { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 12px; margin-bottom: 20px; }
.research-stat { display: flex; flex-direction: column; gap: 2px; padding: 12px 16px; }
.research-stat__label { font-size: 12px; color: var(--text-muted); }
.research-stat__value { font-size: 24px; font-weight: 500; }
.research-stat__sub { font-size: 12px; color: var(--text-muted); }
.research-tabs :deep(.el-tabs__item) { color: var(--text-primary); }
.research-split { display: grid; grid-template-columns: minmax(220px, 280px) 1fr; gap: 20px; margin-top: 12px; }
.research-list, .research-detail { min-width: 0; }
.research-subtitle { margin: 0 0 12px; font-size: 14px; font-weight: 500; }
.research-item { display: flex; flex-direction: column; gap: 4px; width: 100%; text-align: left; padding: 10px 12px; margin-bottom: 6px; border: 0; border-left: 2px solid transparent; background: transparent; color: inherit; cursor: pointer; font: inherit; }
.research-item:hover { background: var(--bg-sunken); }
.research-item.is-active { border-left-color: var(--accent); background: var(--bg-sunken); }
.research-item.is-static { cursor: default; }
.research-item__title { font-size: 13px; font-weight: 500; }
.research-item__meta { font-size: 12px; color: var(--text-muted); }
.research-detail__head { display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap; }
.research-detail__head h3 { margin: 0; font-size: 15px; font-weight: 500; }
.research-hint { font-size: 12px; color: var(--text-muted); line-height: 1.7; margin: 8px 0; }
.research-result { display: flex; flex-direction: column; gap: 8px; max-width: 520px; margin-top: 16px; }
.research-score { display: grid; grid-template-columns: 80px 1fr 48px; align-items: center; gap: 10px; font-size: 13px; }
.research-score__bar { height: 8px; background: var(--bg-sunken); border-radius: 4px; overflow: hidden; }
.research-score__bar i { display: block; height: 100%; background: var(--accent); }
.research-pre { white-space: pre-wrap; word-break: break-word; font-family: inherit; line-height: 1.7; font-size: 12px; max-height: 320px; overflow: auto; margin: 12px 0 0; }
.research-approval { margin-top: 16px; padding: 12px 16px; border-left: 2px solid var(--accent); }
.research-approval h3 { margin: 0; font-size: 14px; font-weight: 500; }
@media (max-width: 900px) { .research-split { grid-template-columns: 1fr; } }
</style>
