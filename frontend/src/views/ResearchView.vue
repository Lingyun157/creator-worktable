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
  InstructionDataset,
  LoraEnvironment,
  LoraEval,
  MCPTool,
  PublishApproval,
  PublishRecord,
  SkillMeta,
  WorkflowRun,
} from '@/types/research'

const activeTab = ref<'datasets' | 'instruction' | 'lora' | 'annotate' | 'mcp' | 'workflow' | 'publish'>('datasets')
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

// ---- 指令数据集（LoRA 数据源）----
const instructionSets = ref<InstructionDataset[]>([])
const instrName = ref('')
const instrDomain = ref('life')
const instrJsonl = ref('')
const instrExport = ref<{ train_count: number; eval_count: number; format: string } | null>(null)

async function loadInstructionSets() {
  instructionSets.value = await researchApi.instructionDatasets()
}

async function createInstructionSet() {
  const name = instrName.value.trim()
  if (!name) { ElMessage.warning('请填写数据集名称'); return }
  try {
    await researchApi.createInstructionDataset({ name, domain: instrDomain.value })
    ElMessage.success('指令数据集已创建')
    instrName.value = ''
    await loadInstructionSets()
  } catch { ElMessage.error('创建失败') }
}

async function importInstructionSet(ds: InstructionDataset) {
  if (!instrJsonl.value.trim()) { ElMessage.warning('请粘贴 Alpaca JSONL 内容'); return }
  try {
    const r = await researchApi.importInstructionJsonl(ds.name, instrJsonl.value)
    ElMessage.success(`导入 ${r.added} 条，共 ${r.total} 条`)
    instrJsonl.value = ''
    await loadInstructionSets()
  } catch { ElMessage.error('导入失败，请检查 JSONL 格式') }
}

async function exportInstructionSet(ds: InstructionDataset) {
  try {
    instrExport.value = await researchApi.exportInstructionDataset(ds.name)
    ElMessage.success(`已导出：训练 ${instrExport.value.train_count} / 验证 ${instrExport.value.eval_count}`)
  } catch { ElMessage.error('导出失败，请先录入样本') }
}

// ---- QLoRA 训练 ----
const loraEnv = ref<LoraEnvironment | null>(null)
const loraTarget = ref('')
const loraCfg = ref({ epochs: 3, lora_r: 16, lr: 0.0002, batch_size: 1, grad_accum: 8, max_seq_len: 512, seed: 42 })
const loraPreview = ref<{ command_text: string; can_run: boolean } | null>(null)
const loraResult = ref<{ started: boolean; reason?: string; pid?: number } | null>(null)
const loraStatus = ref<{ trained: boolean; log_steps: number } | null>(null)
const loraEvals = ref<LoraEval[]>([])
const evalForm = ref({ task: '标题改写质量（人工 5 分制）', baseline_score: 3, tuned_score: 4 })

async function loadLoraEnv() {
  loraEnv.value = await researchApi.loraEnvironment()
  loraEvals.value = await researchApi.loraEvals()
}

async function previewLora() {
  if (!loraTarget.value) { ElMessage.warning('请选择已导出的指令数据集'); return }
  try {
    loraPreview.value = await researchApi.loraPreview(loraTarget.value, loraCfg.value)
  } catch { ElMessage.error('预览失败，请确认数据集已导出') }
}

async function startLora() {
  if (!loraTarget.value) { ElMessage.warning('请选择数据集'); return }
  try {
    await ElMessageBox.confirm(
      '将调用本机 GPU 开始 QLoRA 训练，耗时较长且占用显存。确认继续？',
      '启动训练', { type: 'warning' },
    )
  } catch { return }
  try {
    loraResult.value = await researchApi.loraStart(loraTarget.value, { ...loraCfg.value, wait: false })
    if (loraResult.value.started) ElMessage.success(`训练已启动（PID ${loraResult.value.pid ?? '-'}）`)
    else ElMessage.warning(loraResult.value.reason ?? '环境未就绪')
  } catch { ElMessage.error('启动失败') }
}

async function refreshLoraStatus() {
  if (!loraTarget.value) { ElMessage.warning('请选择数据集'); return }
  try {
    loraStatus.value = await researchApi.loraStatus(loraTarget.value)
  } catch { ElMessage.error('查询失败') }
}

async function saveLoraEval() {
  if (!loraTarget.value) { ElMessage.warning('请选择数据集'); return }
  try {
    await researchApi.saveLoraEval(loraTarget.value, {
      dataset: loraTarget.value,
      baseline_model: 'Qwen2.5-1.5B-Instruct',
      tuned_model: `lora-${loraTarget.value}`,
      task: evalForm.value.task,
      baseline_score: Number(evalForm.value.baseline_score),
      tuned_score: Number(evalForm.value.tuned_score),
      note: '',
    })
    ElMessage.success('评测记录已保存')
    await loadLoraEnv()
  } catch { ElMessage.error('保存失败') }
}

const statCards = computed(() => [
  { label: '数据集', value: stats.value?.dataset_count ?? '—', sub: `${stats.value?.sample_count ?? 0} 条样本` },
  { label: '指令集', value: instructionSets.value.length, sub: 'LoRA 数据源' },
  { label: 'MCP 工具', value: mcpTools.value.length, sub: `${skills.value.length} 个 Skill` },
  { label: '发布记录', value: publishRecords.value.length, sub: 'Mock / 抖音' },
])

onMounted(async () => {
  await Promise.all([
    loadDatasets(), loadClassifierStatus(), loadMcp(), loadWorkflows(),
    loadPublishRecords(), loadInstructionSets(), loadLoraEnv(),
  ])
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

      <!-- 指令数据集（LoRA 数据源） -->
      <el-tab-pane label="指令数据集" name="instruction">
        <p class="research-hint">LoRA 微调真正消费的是 instruction / input / output 三元组（Alpaca JSONL），与左侧的视觉分类集不是同一套数据。本页只录入与导出，不编造答案。</p>
        <div class="dy-toolbar">
          <el-input v-model="instrName" placeholder="数据集名称，如 lora-life-v1" clearable style="width: 240px" />
          <el-select v-model="instrDomain" style="width: 130px">
            <el-option label="生活 life" value="life" />
            <el-option label="游戏 game" value="game" />
            <el-option label="电商 ecommerce" value="ecommerce" />
            <el-option label="科技 tech" value="tech" />
            <el-option label="通用 general" value="general" />
          </el-select>
          <el-button type="primary" @click="createInstructionSet">新建</el-button>
        </div>
        <div class="research-split">
          <div class="research-list">
            <div v-if="!instructionSets.length"><EmptyState title="还没有指令集" description="先新建，再粘贴 Alpaca JSONL 导入样本。" size="small" /></div>
            <button
              v-for="ds in instructionSets"
              :key="ds.name"
              class="research-item"
              :class="{ 'is-active': loraTarget === ds.name }"
              @click="loraTarget = ds.name"
            >
              <span class="research-item__title">{{ ds.name }}</span>
              <span class="research-item__meta">{{ ds.domain }} · {{ ds.count }} 条 · 种子 {{ ds.split_seed }}</span>
            </button>
          </div>
          <div class="research-detail">
            <template v-if="loraTarget">
              <div class="research-detail__head"><h3>{{ loraTarget }}</h3></div>
              <p class="research-hint">粘贴 Alpaca JSONL（每行一个对象，含 instruction / input / output）：</p>
              <el-input v-model="instrJsonl" type="textarea" :rows="5" placeholder='{"instruction":"改成悬念开头","input":"原文…","output":"改写结果…"}' />
              <div class="dy-toolbar" style="margin-top: 10px">
                <el-button type="primary" @click="importInstructionSet(instructionSets.find(d => d.name === loraTarget)!)">导入样本</el-button>
                <el-button @click="exportInstructionSet(instructionSets.find(d => d.name === loraTarget)!)">导出 train/eval</el-button>
              </div>
              <p v-if="instrExport" class="research-hint">已导出 {{ instrExport.format }}：训练 {{ instrExport.train_count }} / 验证 {{ instrExport.eval_count }} 条。</p>
            </template>
            <EmptyState v-else title="未选择指令集" description="从左侧选择一个数据集，导入样本并导出。" size="small" />
          </div>
        </div>
      </el-tab-pane>

      <!-- QLoRA 训练 -->
      <el-tab-pane label="LoRA 训练" name="lora">
        <div class="research-detail__head">
          <h3>环境探测</h3>
          <el-button size="small" @click="loadLoraEnv">刷新</el-button>
        </div>
        <p v-if="loraEnv" class="research-hint">
          <span :style="{ color: loraEnv.ready ? 'var(--accent)' : 'var(--text-muted)' }">
            {{ loraEnv.ready ? '就绪' : '未就绪' }}
          </span>
          · GPU：{{ loraEnv.gpu || '未检测到' }}
          <template v-if="loraEnv.vram_gb">（{{ loraEnv.vram_gb }} GB）</template>
          · torch {{ loraEnv.torch_version || '—' }}
        </p>
        <p v-if="loraEnv && !loraEnv.ready" class="research-hint">{{ loraEnv.reasons.join('；') }}。<code>{{ loraEnv.install_hint }}</code></p>
        <div class="dy-toolbar" style="margin-top: 12px">
          <el-select v-model="loraTarget" placeholder="选择已导出的指令集" style="width: 220px">
            <el-option v-for="ds in instructionSets" :key="ds.name" :label="ds.name" :value="ds.name" />
          </el-select>
          <span class="text-xs text-muted">epochs</span>
          <el-input-number v-model="loraCfg.epochs" :min="1" :max="20" size="small" controls-position="right" />
          <span class="text-xs text-muted">r</span>
          <el-input-number v-model="loraCfg.lora_r" :min="1" :max="64" size="small" controls-position="right" />
          <el-button @click="previewLora">预览命令</el-button>
          <el-button type="primary" :disabled="!loraEnv?.ready" @click="startLora">启动训练</el-button>
          <el-button @click="refreshLoraStatus">刷新状态</el-button>
        </div>
        <pre v-if="loraPreview" class="research-pre">{{ loraPreview.command_text }}</pre>
        <p v-if="loraResult" class="research-hint">{{ loraResult.started ? '训练已提交到本机 GPU。' : loraResult.reason }}</p>
        <p v-if="loraStatus" class="research-hint">产物状态：{{ loraStatus.trained ? '已训练完成' : '未训练' }} · loss 记录 {{ loraStatus.log_steps }} 步</p>
        <div class="research-approval" style="margin-top: 16px">
          <h3>评测对照（E4：基座 vs 微调）</h3>
          <p class="research-hint">分数由你人工评测后填写，系统只记录与计算差值，不生成结果。</p>
          <div class="dy-toolbar">
            <el-input v-model="evalForm.task" style="width: 240px" />
            <span class="text-xs text-muted">基座</span>
            <el-input-number v-model="evalForm.baseline_score" :min="0" :max="100" :step="0.1" size="small" />
            <span class="text-xs text-muted">微调</span>
            <el-input-number v-model="evalForm.tuned_score" :min="0" :max="100" :step="0.1" size="small" />
            <el-button type="primary" @click="saveLoraEval">保存</el-button>
          </div>
          <el-table :data="loraEvals" size="small" max-height="220" style="margin-top: 10px">
            <el-table-column prop="dataset" label="数据集" width="140" />
            <el-table-column prop="task" label="评测任务" show-overflow-tooltip />
            <el-table-column prop="baseline_score" label="基座" width="80" />
            <el-table-column prop="tuned_score" label="微调" width="80" />
            <el-table-column prop="delta" label="差值" width="80" />
          </el-table>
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
