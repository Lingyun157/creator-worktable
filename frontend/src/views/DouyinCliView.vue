<script setup lang="ts">
/**
 * 抖音CLI 工作台：扫码授权、作品/文案查询、视频投稿与评论互动。
 * 写操作必须先预览方案，用户确认后才由后端传 --yes 给官方 CLI。
 */
import { computed, onMounted, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { douyinApi, materialApi } from '@/api'
import PageHeader from '@/components/PageHeader.vue'
import EmptyState from '@/components/EmptyState.vue'
import type {
  DouyinCapabilities,
  DouyinLoginBegin,
  DouyinResult,
  DouyinStatus,
} from '@/types/douyin'
import type { Material } from '@/types/material'

const capabilities = ref<DouyinCapabilities | null>(null)
const loadingCapabilities = ref(false)
const status = ref<DouyinStatus | null>(null)
const loadingStatus = ref(false)
const loggingIn = ref(false)
const checking = ref(false)
const beginInfo = ref<DouyinLoginBegin | null>(null)
const qrToken = ref('')

const activeTab = ref<'videos' | 'favorites' | 'text' | 'publish' | 'comments'>('videos')
const count = ref(20)
const result = ref<DouyinResult | null>(null)
const busy = ref(false)
const videoId = ref('')
const textResult = ref<DouyinResult | null>(null)

// 投稿：素材从素材库选择，路径由后端校验后才交给 CLI。
const publishForm = ref({
  file: '',
  videoId: '',
  title: '',
  coverImage: '',
  coverTsp: undefined as number | undefined,
  privateStatus: 0,
  downloadType: undefined as number | undefined,
})
const publishPreview = ref<DouyinResult | null>(null)
const publishResult = ref<DouyinResult | null>(null)
const publishing = ref(false)
const pickerOpen = ref(false)
const pickerKind = ref<'video' | 'image'>('video')
const pickerItems = ref<Material[]>([])
const pickerLoading = ref(false)

// 评论：先查询真实评论再回复，不凭昵称或猜 ID。
const commentForm = ref({ videoId: '', text: '', commentId: '' })
const commentPreview = ref<DouyinResult | null>(null)
const commentResult = ref<DouyinResult | null>(null)
const commentRows = ref<DouyinResult | null>(null)
const commenting = ref(false)

const writeReady = computed(() => capabilities.value?.write && Object.values(capabilities.value.write).some(Boolean))
const missingCaps = computed(() => {
  const write = capabilities.value?.write
  if (!write) return []
  return [
    !write.video_publish && '投稿发布',
    !write.video_upload && '视频上传',
    !write.comment_create && '发表评论',
    !write.comment_reply && '回复评论',
  ].filter((item): item is string => Boolean(item))
})
const loggedIn = computed(() => Boolean(status.value?.logged_in))
const statusLabel = computed(() => {
  if (loadingStatus.value) return '正在检查…'
  if (status.value?.reauthorization_required) return '需要重新授权'
  if (loggedIn.value) return '已授权'
  return '未授权'
})
const statusTip = computed(() => {
  const s = status.value
  if (!s) return '本地没有可用的抖音CLI 登录态，扫码授权后即可查询。'
  if (s.reauthorization_required) {
    return '当前登录态缺少投稿/评论所需权限（video.create、douyin_comment_write），请重新扫码授权后再写操作。'
  }
  if (s.logged_in) return `授权有效${s.expires_at ? `，票据有效期至 ${s.expires_at}` : ''}`
  return s.credential_status ? `凭据状态：${s.credential_status}` : '尚未授权。'
})

function pick(row: Record<string, unknown>, keys: string[]): string {
  for (const key of keys) {
    const value = row[key]
    if (value !== undefined && value !== null && value !== '') return String(value)
  }
  return ''
}

function findArray(value: unknown, depth = 0): Record<string, unknown>[] {
  if (depth > 3 || !value || typeof value !== 'object') return []
  if (Array.isArray(value)) {
    return value.every((item) => item && typeof item === 'object')
      ? (value as Record<string, unknown>[])
      : []
  }
  for (const child of Object.values(value as Record<string, unknown>)) {
    const found = findArray(child, depth + 1)
    if (found.length) return found
  }
  return []
}

/** 按点路径取值，路径段大小写不敏感；CLI 返回的是 PascalCase 嵌套结构。 */
function deepPick(row: unknown, paths: string[]): string {
  for (const path of paths) {
    let current: unknown = row
    let found = true
    for (const segment of path.split('.')) {
      if (!current || typeof current !== 'object') {
        found = false
        break
      }
      const object = current as Record<string, unknown>
      const key = Object.keys(object).find((candidate) => candidate.toLowerCase() === segment.toLowerCase())
      if (!key) {
        found = false
        break
      }
      current = object[key]
    }
    if (found && current !== undefined && current !== null && current !== '') return String(current)
  }
  return ''
}

/** CLI 时间单位不统一：作品列表是 Unix 秒，收藏列表是微秒，这里自适应显示。 */
function formatTime(raw: string): string {
  if (!raw) return ''
  const value = Number(raw)
  if (!Number.isFinite(value) || value <= 0) return raw
  const ms = value < 1e11 ? value * 1000 : value < 1e14 ? value : Math.floor(value / 1000)
  const date = new Date(ms)
  if (Number.isNaN(date.getTime())) return raw
  return date.toLocaleString('zh-CN', { hour12: false })
}

/** 接口在 ok=false 时仍会把服务端内容放进 data，这里保留原因提示。 */
function resultError(data: DouyinResult | null): string {
  if (!data) return ''
  if (data.ok === false) return pick(data as Record<string, unknown>, ['message', 'error', 'reason']) || '接口返回失败'
  const err = data.error
  if (err && typeof err === 'object') {
    return pick(err as Record<string, unknown>, ['message', 'code', 'reason'])
  }
  return ''
}

const listRows = computed(() =>
  findArray(result.value).map((item, index) => {
    const id = deepPick(item, ['ItemInfo.BaseInfo.Id', 'aweme_id', 'item_id', 'id'])
    return {
      key: id || String(index),
      title: deepPick(item, [
        'ItemInfo.BaseInfo.ItemTitle',
        'ItemInfo.BaseInfo.Desc',
        'ItemInfo.BaseInfo.Caption',
        'title',
        'desc',
        'description',
        'text',
      ]) || '（无标题）',
      id,
      time: formatTime(deepPick(item, ['ItemInfo.BaseInfo.CreateTime', 'create_time', 'createTime'])),
    }
  }),
)

const extractedText = computed(() =>
  textResult.value ? pick(textResult.value as Record<string, unknown>, ['high_quality_text', 'text', 'content']) : '',
)

async function loadCapabilities(refresh = false) {
  loadingCapabilities.value = true
  try {
    capabilities.value = await douyinApi.capabilities(refresh)
  } catch {
    capabilities.value = null
  } finally {
    loadingCapabilities.value = false
  }
}

async function loadStatus() {
  loadingStatus.value = true
  try {
    status.value = await douyinApi.status()
  } catch {
    status.value = null
  } finally {
    loadingStatus.value = false
  }
}

async function startLogin() {
  loggingIn.value = true
  try {
    const res = await douyinApi.loginBegin()
    beginInfo.value = res
    if (res.ok && res.status === 'success') {
      qrToken.value = ''
      await loadStatus()
      ElMessage.success('已复用现有抖音登录态')
      return
    }
    if (res.status === 'pending' && res.qr_token) {
      qrToken.value = res.qr_token
      return
    }
    ElMessage.warning('本次未返回二维码，请稍后重试')
  } catch {
    /* 统一由 API 层提示 */
  } finally {
    loggingIn.value = false
  }
}

async function completeLogin() {
  checking.value = true
  try {
    const res = await douyinApi.loginComplete()
    if (res.ok || res.logged_in) {
      qrToken.value = ''
      beginInfo.value = null
      await loadStatus()
      ElMessage.success('抖音授权成功')
    } else {
      ElMessage.warning('尚未完成扫码，请在手机确认后再试')
    }
  } catch {
    /* 统一由 API 层提示 */
  } finally {
    checking.value = false
  }
}

/** 版本切换后原登录态 scope 不足：清除旧登录态再走完整扫码，申请新版本的全部权限。 */
async function reauthorize() {
  try {
    await ElMessageBox.confirm(
      '切换到新版 CLI 后，原授权缺少投稿/评论权限。将清除当前登录态并重新扫码，是否继续？',
      '重新授权抖音账号？',
      { type: 'warning', confirmButtonText: '重新扫码', cancelButtonText: '取消' },
    )
  } catch {
    return
  }
  try {
    await douyinApi.logout()
    qrToken.value = ''
    beginInfo.value = null
    await loadStatus()
    await startLogin()
  } catch {
    /* 统一由 API 层提示 */
  }
}

async function doLogout() {
  try {
    await ElMessageBox.confirm('退出后本地登录态会被删除，下次使用需要重新扫码。', '确认退出抖音授权？', {
      type: 'warning',
      confirmButtonText: '退出登录',
      cancelButtonText: '取消',
    })
  } catch {
    return
  }
  try {
    await douyinApi.logout()
    qrToken.value = ''
    beginInfo.value = null
    result.value = null
    textResult.value = null
    await loadStatus()
    ElMessage.success('已退出抖音授权')
  } catch {
    /* 统一由 API 层提示 */
  }
}

async function loadList(kind: 'videos' | 'favorites') {
  busy.value = true
  try {
    result.value = kind === 'videos'
      ? await douyinApi.videoList({ count: count.value })
      : await douyinApi.favorites({ count: count.value })
    const error = resultError(result.value)
    if (error) ElMessage.warning(error)
  } catch {
    result.value = null
  } finally {
    busy.value = false
  }
}

async function loadText() {
  const id = videoId.value.trim()
  if (!/^\d+$/.test(id)) {
    ElMessage.warning('请填写正确的数字作品 ID')
    return
  }
  busy.value = true
  try {
    textResult.value = await douyinApi.videoText(id)
    const error = resultError(textResult.value)
    if (error) ElMessage.warning(error)
  } catch {
    textResult.value = null
  } finally {
    busy.value = false
  }
}

function previewOf(data: DouyinResult | null): Record<string, unknown> | null {
  const value = data?._preview
  return value && typeof value === 'object' ? (value as Record<string, unknown>) : null
}

function formatBytes(raw: unknown): string {
  const size = Number(raw)
  if (!Number.isFinite(size) || size <= 0) return ''
  if (size < 1024) return `${size} B`
  if (size < 1024 ** 2) return `${(size / 1024).toFixed(1)} KB`
  return `${(size / 1024 ** 2).toFixed(1)} MB`
}

async function openPicker(kind: 'video' | 'image') {
  pickerKind.value = kind
  pickerOpen.value = true
  await loadPicker()
}

async function loadPicker() {
  pickerLoading.value = true
  try {
    const res = await materialApi.list({ page: 1, page_size: 30, media_type: [pickerKind.value] })
    pickerItems.value = res.items || []
  } catch {
    pickerItems.value = []
  } finally {
    pickerLoading.value = false
  }
}

async function chooseMaterial(item: Material) {
  try {
    const info = await materialApi.path(item.id)
    if (!info.exists) {
      ElMessage.warning('该素材文件已不存在，请重新导入')
      return
    }
    if (pickerKind.value === 'video') {
      publishForm.value.file = info.file_path
      publishForm.value.videoId = ''
    } else {
      publishForm.value.coverImage = info.file_path
    }
    publishPreview.value = null
    publishResult.value = null
    pickerOpen.value = false
    ElMessage.success('已选择素材，请先预览投稿方案')
  } catch {
    /* 统一由 API 层提示 */
  }
}

async function doPublish(confirm: boolean) {
  const form = publishForm.value
  if (!form.file && !form.videoId.trim()) {
    ElMessage.warning('请选择本地视频，或填写已上传的媒体 ID')
    return
  }
  if (!form.title.trim()) {
    ElMessage.warning('请填写投稿标题')
    return
  }
  publishing.value = true
  try {
    const data = await douyinApi.videoPublish({
      file: form.file || null,
      video_id: form.videoId.trim() || null,
      title: form.title.trim(),
      cover_image: form.coverImage || null,
      cover_tsp: form.coverImage ? null : (form.coverTsp ?? null),
      private_status: form.privateStatus,
      download_type: form.downloadType ?? null,
      confirm,
    })
    if (confirm) {
      publishResult.value = data
      publishPreview.value = null
      if (!resultError(data)) ElMessage.success('投稿已提交，请到「我的作品」核对发布状态')
    } else {
      publishPreview.value = data
      publishResult.value = null
    }
    const error = resultError(data)
    if (error) ElMessage.warning(error)
  } catch {
    if (confirm) publishResult.value = null
    else publishPreview.value = null
  } finally {
    publishing.value = false
  }
}

async function loadComments() {
  const id = commentForm.value.videoId.trim()
  if (!/^\d+$/.test(id)) {
    ElMessage.warning('请填写正确的数字作品 ID')
    return
  }
  commenting.value = true
  try {
    commentRows.value = await douyinApi.commentList({ video_id: id, page_size: 20 })
    const error = resultError(commentRows.value)
    if (error) ElMessage.warning(error)
  } catch {
    commentRows.value = null
  } finally {
    commenting.value = false
  }
}

async function doComment(confirm: boolean) {
  const form = commentForm.value
  const id = form.videoId.trim()
  if (!/^\d+$/.test(id)) {
    ElMessage.warning('请填写正确的数字作品 ID')
    return
  }
  if (!form.text.trim()) {
    ElMessage.warning('请填写评论内容')
    return
  }
  commenting.value = true
  try {
    const data = await douyinApi.commentWrite({
      video_id: id,
      text: form.text.trim(),
      comment_id: form.commentId.trim() || null,
      confirm,
    })
    if (confirm) {
      commentResult.value = data
      commentPreview.value = null
      if (!resultError(data)) ElMessage.success('已提交，是否可见以抖音审核结果为准')
    } else {
      commentPreview.value = data
      commentResult.value = null
    }
    const error = resultError(data)
    if (error) ElMessage.warning(error)
  } catch {
    if (confirm) commentResult.value = null
    else commentPreview.value = null
  } finally {
    commenting.value = false
  }
}

const visibleComments = computed(() =>
  findArray(commentRows.value).map((item, index) => ({
    key: deepPick(item, ['CommentId', 'comment_id', 'Id', 'id']) || String(index),
    text: deepPick(item, ['Text', 'text', 'Content', 'content']) || '（无内容）',
    user: deepPick(item, ['User.Nickname', 'user.nickname', 'Nickname']),
  })),
)

function fillReply(commentId: string) {
  commentForm.value.commentId = commentId
  commentPreview.value = null
  commentResult.value = null
  ElMessage.info('已填入评论 ID，请填写回复内容后再预览')
}

onMounted(() => {
  void loadCapabilities()
  void loadStatus()
})
</script>

<template>
  <div class="dy-view">
    <PageHeader
      title="抖音CLI · 账号与作品"
      description="扫码授权后，查询作品与口播文案、投稿发布视频、发表与回复评论。写操作需先预览再确认。"
      eyebrow="创作工具"
    >
      <template #actions>
        <span class="dy-status" :class="status?.reauthorization_required ? 'is-warn' : loggedIn ? 'is-on' : 'is-off'">{{ statusLabel }}</span>
        <el-button size="small" :loading="loadingStatus" @click="loadStatus">刷新状态</el-button>
        <el-button v-if="status?.reauthorization_required" size="small" type="warning" @click="reauthorize">重新授权（投稿/评论）</el-button>
        <el-button v-if="loggedIn" size="small" type="danger" plain @click="doLogout">退出授权</el-button>
      </template>
    </PageHeader>

    <el-alert
      class="dy-notice"
      type="warning"
      :closable="false"
      show-icon
      title="使用说明与安全提示"
    >
      <span>
        授权前请阅读<a href="https://lf3-cdn-tos.draftstatic.com/obj/ies-hotsoon-draft/microapp/86028a46-aa98-44d8-96eb-7b6add11cbe9.html" target="_blank" rel="noopener noreferrer">《抖音CLI开放接口使用说明》</a>。
        投稿与评论属于写操作：本页先展示方案，你确认后才执行，不会自动发布；请勿把二维码分享给他人，可在抖音「设置 → 授权管理」随时撤回授权。
      </span>
    </el-alert>

    <section class="dy-card wt-card dy-cap">
      <div class="dy-cap__head">
        <div class="dy-cap__title">
          <h2>CLI 能力检测</h2>
          <p class="text-muted">
            本机版本 {{ capabilities?.version || '检测中…' }}
            <span v-if="capabilities?.detected_at"> · 检测于 {{ capabilities.detected_at }}</span>
          </p>
        </div>
        <span class="dy-cap__tag" :class="writeReady ? 'is-ready' : 'is-readonly'">
          {{ loadingCapabilities ? '检测中…' : writeReady ? '已开放写能力' : '当前只读' }}
        </span>
        <el-button size="small" :loading="loadingCapabilities" @click="loadCapabilities(true)">重新检测</el-button>
      </div>
      <p v-if="writeReady" class="dy-cap__hint is-ready">
        本机 CLI 已包含投稿与评论命令，写操作统一走「预览方案 → 你确认 → 执行」三步，不会自动发布。
      </p>
      <p v-else class="dy-cap__hint">
        当前安装包没有投稿与评论命令，投稿/评论界面已隐藏。切换到含这些命令的官方版本后点「重新检测」即可解锁。
        <span v-if="missingCaps.length">当前缺失：{{ missingCaps.join('、') }}。</span>
      </p>
    </section>

    <section v-if="!loggedIn" class="dy-card wt-card dy-login">
      <div class="dy-login__text">
        <h2>扫码登录抖音</h2>
        <p class="text-muted">{{ statusTip }}</p>
        <p v-if="beginInfo?.expires_at" class="text-xs text-muted">二维码有效期至 {{ beginInfo.expires_at }}</p>
        <div class="dy-actions">
          <el-button type="primary" :loading="loggingIn" @click="startLogin">
            {{ qrToken ? '重新发起登录' : '发起扫码登录' }}
          </el-button>
          <el-button v-if="qrToken" :loading="checking" @click="completeLogin">我已完成扫码，检查登录</el-button>
        </div>
        <p class="text-xs text-muted">
          发起后请用抖音「扫一扫」扫描二维码并在手机上确认，再点击检查按钮。
        </p>
      </div>
      <div v-if="qrToken" class="dy-qr">
        <img :src="douyinApi.qrUrl(qrToken)" alt="抖音登录二维码" />
        <span class="text-xs text-muted">仅限本人扫描</span>
      </div>
    </section>

    <section v-else class="dy-content">
      <p class="dy-ok wt-card">{{ statusTip }}</p>
      <el-tabs v-model="activeTab" class="dy-tabs">
        <el-tab-pane label="我的作品" name="videos">
          <div class="dy-toolbar">
            <el-input-number v-model="count" :min="1" :max="30" controls-position="right" />
            <el-button type="primary" :loading="busy" @click="loadList('videos')">查询作品</el-button>
            <span class="text-xs text-muted">最多 30 条，按发布时间倒序由接口返回</span>
          </div>
          <div v-if="listRows.length" class="dy-list">
            <article v-for="row in listRows" :key="row.key" class="dy-item wt-card">
              <div class="dy-item__head">
                <strong>{{ row.title }}</strong>
                <code v-if="row.id">{{ row.id }}</code>
              </div>
              <p v-if="row.time" class="text-xs text-muted">作品时间：{{ row.time }}</p>
            </article>
          </div>
          <EmptyState v-else title="还没有查询结果" description="点击「查询作品」拉取最近的作品列表。" size="small" />
        </el-tab-pane>

        <el-tab-pane label="收藏作品" name="favorites">
          <div class="dy-toolbar">
            <el-input-number v-model="count" :min="1" :max="30" controls-position="right" />
            <el-button type="primary" :loading="busy" @click="loadList('favorites')">查询收藏</el-button>
            <span class="text-xs text-muted">时间参数为微秒，此处使用接口默认范围</span>
          </div>
          <div v-if="listRows.length" class="dy-list">
            <article v-for="row in listRows" :key="row.key" class="dy-item wt-card">
              <div class="dy-item__head">
                <strong>{{ row.title }}</strong>
                <code v-if="row.id">{{ row.id }}</code>
              </div>
              <p v-if="row.time" class="text-xs text-muted">作品时间：{{ row.time }}</p>
            </article>
          </div>
          <EmptyState v-else title="还没有查询结果" description="点击「查询收藏」拉取最近的收藏列表。" size="small" />
        </el-tab-pane>

        <el-tab-pane label="作品文案" name="text">
          <div class="dy-toolbar">
            <el-input v-model="videoId" placeholder="作品 ID" clearable style="width: 240px" />
            <el-button type="primary" :loading="busy" @click="loadText">提取文案</el-button>
            <span class="text-xs text-muted">作品 ID 为 19 位数字，可从上方列表复制</span>
          </div>
          <div v-if="extractedText" class="dy-text wt-card">
            <pre>{{ extractedText }}</pre>
          </div>
          <EmptyState v-else title="还没有文案" description="填写作品 ID 后提取口播文本。" size="small" />
        </el-tab-pane>

        <el-tab-pane v-if="writeReady" label="投稿发布" name="publish">
          <div class="dy-form wt-card">
            <div class="dy-field">
              <label>视频素材</label>
              <div class="dy-field-row">
                <el-input v-model="publishForm.file" placeholder="从素材库选择视频" readonly style="flex: 1" />
                <el-button @click="openPicker('video')">选择素材</el-button>
              </div>
            </div>
            <div class="dy-field">
              <label>已上传媒体 ID（可选）</label>
              <el-input v-model="publishForm.videoId" placeholder="留空则从上面的视频素材重新上传" clearable />
              <span class="text-xs text-muted">填写后优先用该媒体 ID 投稿，不再上传视频</span>
            </div>
            <div class="dy-field">
              <label>投稿标题</label>
              <el-input v-model="publishForm.title" type="textarea" :rows="3" maxlength="1000" show-word-limit placeholder="最终标题，可带话题" />
            </div>
            <div class="dy-field">
              <label>自定义封面图片（可选）</label>
              <div class="dy-field-row">
                <el-input v-model="publishForm.coverImage" placeholder="从素材库选择图片，留空则用视频帧" readonly style="flex: 1" />
                <el-button @click="openPicker('image')">选择图片</el-button>
              </div>
            </div>
            <div class="dy-field-row">
              <div class="dy-field">
                <label>封面时间点（秒）</label>
                <el-input-number v-model="publishForm.coverTsp" :min="0" :precision="1" :disabled="Boolean(publishForm.coverImage)" controls-position="right" />
              </div>
              <div class="dy-field">
                <label>可见范围</label>
                <el-select v-model="publishForm.privateStatus" style="width: 160px">
                  <el-option :value="0" label="全部可见" />
                  <el-option :value="1" label="仅自己可见" />
                  <el-option :value="2" label="好友可见" />
                </el-select>
              </div>
              <div class="dy-field">
                <label>下载权限</label>
                <el-select v-model="publishForm.downloadType" clearable placeholder="默认" style="width: 150px">
                  <el-option :value="0" label="允许下载" />
                  <el-option :value="1" label="禁止下载" />
                </el-select>
              </div>
            </div>
            <el-alert type="info" :closable="false" show-icon title="写操作需要你确认">
              点击「预览方案」不会上传或发布；核对预览中的文件、标题和可见范围后，再点「确认投稿」。已上传但发布失败时请核对，不要重复投稿。
            </el-alert>
            <div class="dy-actions">
              <el-button :loading="publishing" @click="doPublish(false)">预览投稿方案</el-button>
              <el-button v-if="publishPreview" type="primary" :loading="publishing" @click="doPublish(true)">确认按此方案投稿</el-button>
            </div>
          </div>

          <div v-if="previewOf(publishPreview)" class="dy-preview wt-card">
            <strong>投稿方案预览（尚未发布）</strong>
            <ul>
              <li>视频文件：{{ previewOf(publishPreview)?.file || previewOf(publishPreview)?.video_id || '—' }}</li>
              <li v-if="previewOf(publishPreview)?.size_bytes">文件大小：{{ formatBytes(previewOf(publishPreview)?.size_bytes) }}</li>
              <li>标题：{{ previewOf(publishPreview)?.title }}</li>
              <li v-if="previewOf(publishPreview)?.cover_image">封面图片：{{ previewOf(publishPreview)?.cover_image }}</li>
              <li v-else-if="previewOf(publishPreview)?.cover_tsp">封面时间点：{{ previewOf(publishPreview)?.cover_tsp }} 秒</li>
              <li>可见范围：{{ ['全部可见', '仅自己可见', '好友可见'][Number(previewOf(publishPreview)?.private_status) ] }}</li>
            </ul>
            <p class="text-xs text-muted">预览只在本地检查文件与参数，不代表服务端已接受；确认后才会上传并投稿。</p>
          </div>
          <div v-if="publishResult" class="dy-preview wt-card">
            <strong>投稿已提交</strong>
            <p class="text-xs text-muted">请到「我的作品」核对发布状态；提交不代表已通过审核或公开可见。</p>
            <pre>{{ publishResult }}</pre>
          </div>
        </el-tab-pane>

        <el-tab-pane v-if="writeReady" label="评论互动" name="comments">
          <div class="dy-form wt-card">
            <div class="dy-field">
              <label>作品 ID</label>
              <div class="dy-field-row">
                <el-input v-model="commentForm.videoId" placeholder="19 位数字作品 ID" clearable style="width: 260px" />
                <el-button :loading="commenting" @click="loadComments">查询评论</el-button>
              </div>
            </div>
            <div class="dy-field">
              <label>回复的评论 ID（可选）</label>
              <el-input v-model="commentForm.commentId" placeholder="留空则发表一级评论；可从下方评论点「回复」填入" clearable />
            </div>
            <div class="dy-field">
              <label>评论内容</label>
              <el-input v-model="commentForm.text" type="textarea" :rows="3" maxlength="1000" show-word-limit placeholder="用户确认后才会发送" />
            </div>
            <div class="dy-actions">
              <el-button :loading="commenting" @click="doComment(false)">预览评论</el-button>
              <el-button v-if="commentPreview" type="primary" :loading="commenting" @click="doComment(true)">确认发送</el-button>
            </div>
          </div>

          <div v-if="previewOf(commentPreview)" class="dy-preview wt-card">
            <strong>评论预览（尚未发送）</strong>
            <p>作品：{{ previewOf(commentPreview)?.video_id }}</p>
            <p>类型：{{ previewOf(commentPreview)?.comment_id ? '回复评论' : '一级评论' }}</p>
            <p>内容：{{ previewOf(commentPreview)?.text }}</p>
          </div>
          <div v-if="commentResult" class="dy-preview wt-card">
            <strong>评论已提交</strong>
            <pre>{{ commentResult }}</pre>
          </div>

          <div v-if="visibleComments.length" class="dy-list">
            <article v-for="row in visibleComments" :key="row.key" class="dy-item wt-card">
              <div class="dy-item__head">
                <strong>{{ row.text }}</strong>
                <code>{{ row.key }}</code>
              </div>
              <p v-if="row.user" class="text-xs text-muted">{{ row.user }}</p>
              <el-button size="small" @click="fillReply(row.key)">回复此评论</el-button>
            </article>
          </div>
          <EmptyState v-else-if="commentRows" title="没有查询到评论" description="可换个作品 ID 再试。" size="small" />
        </el-tab-pane>
      </el-tabs>
    </section>

    <el-dialog v-model="pickerOpen" :title="pickerKind === 'video' ? '选择视频素材' : '选择封面图片'" width="720px">
      <div class="dy-picker-bar">
        <el-button size="small" :loading="pickerLoading" @click="loadPicker">刷新素材列表</el-button>
        <span class="text-xs text-muted">选择后会把素材绝对路径填入投稿表单</span>
      </div>
      <div v-if="pickerItems.length" class="dy-picker">
        <article v-for="item in pickerItems" :key="item.id" class="dy-picker__item wt-card" @click="chooseMaterial(item)">
          <strong>{{ item.title }}</strong>
          <span class="text-xs text-muted">{{ item.file_name }} · {{ formatBytes(item.file_size) }}</span>
        </article>
      </div>
      <EmptyState v-else title="没有可选素材" description="先在素材库导入视频或图片。" size="small" />
    </el-dialog>
  </div>
</template>

<style scoped>
.dy-view {
  display: flex;
  flex-direction: column;
  gap: var(--sp-4);
}

.dy-notice a {
  color: var(--brand-primary);
}

.dy-status {
  padding: 2px 10px;
  border-radius: var(--r-full, 999px);
  font-size: var(--fs-xs, 12px);
}

.dy-status.is-on {
  color: var(--success, #2e7d32);
  background: var(--success-fade, rgba(46, 125, 50, 0.12));
}

.dy-status.is-off {
  color: var(--text-muted);
  background: var(--bg-sunken);
}

.dy-status.is-warn {
  color: var(--warning, #b26a00);
  background: var(--warning-fade, rgba(178, 106, 0, 0.12));
}

.dy-card {
  padding: var(--sp-5);
}

.dy-cap__head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--sp-3);
}

.dy-cap__title {
  flex: 1;
  min-width: 0;
}

.dy-cap__title h2 {
  margin: 0 0 var(--sp-1);
  font-size: var(--fs-lg, 18px);
}

.dy-cap__tag {
  padding: 2px 10px;
  border-radius: var(--r-full, 999px);
  font-size: var(--fs-xs, 12px);
  color: var(--text-muted);
  background: var(--bg-sunken);
}

.dy-cap__tag.is-ready {
  color: var(--success, #2e7d32);
  background: var(--success-fade, rgba(46, 125, 50, 0.12));
}

.dy-cap__hint {
  margin: var(--sp-3) 0 0;
  font-size: var(--fs-sm, 13px);
  line-height: 1.7;
  color: var(--text-muted);
}

.dy-cap__hint.is-ready {
  color: var(--success, #2e7d32);
}

.dy-login {
  display: flex;
  gap: var(--sp-6);
  align-items: flex-start;
  justify-content: space-between;
}

.dy-login__text {
  flex: 1;
  min-width: 0;
}

.dy-login h2 {
  margin: 0 0 var(--sp-2);
  font-size: var(--fs-lg, 18px);
}

.dy-actions {
  display: flex;
  flex-wrap: wrap;
  gap: var(--sp-2);
  margin: var(--sp-4) 0 var(--sp-2);
}

.dy-qr {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: var(--sp-2);
}

.dy-qr img {
  width: 220px;
  height: 220px;
  object-fit: contain;
  background: #fff;
  border-radius: var(--r-md);
}

.dy-ok {
  padding: var(--sp-3) var(--sp-4);
}

.dy-toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--sp-3);
  margin-bottom: var(--sp-4);
}

.dy-list {
  display: grid;
  gap: var(--sp-3);
}

.dy-item {
  padding: var(--sp-4);
}

.dy-item__head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: var(--sp-3);
}

.dy-item__head code {
  color: var(--text-muted);
  font-size: var(--fs-xs, 12px);
}

.dy-text {
  padding: var(--sp-4);
}

.dy-text pre {
  margin: 0;
  white-space: pre-wrap;
  word-break: break-word;
  font-family: inherit;
  line-height: 1.7;
}

.dy-form {
  display: flex;
  flex-direction: column;
  gap: var(--sp-4);
}

.dy-field {
  display: flex;
  flex-direction: column;
  gap: var(--sp-2);
  min-width: 0;
}

.dy-field label {
  font-size: var(--fs-sm, 13px);
  color: var(--text-muted);
}

.dy-field-row {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  gap: var(--sp-3);
}

.dy-preview {
  padding: var(--sp-4);
}

.dy-preview ul {
  margin: var(--sp-2) 0;
  padding-left: 1.4em;
  line-height: 1.8;
}

.dy-preview pre {
  margin: 0;
  white-space: pre-wrap;
  word-break: break-word;
  font-family: inherit;
  line-height: 1.6;
}

.dy-picker-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--sp-3);
  margin-bottom: var(--sp-3);
}

.dy-picker {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(220px, 1fr));
  gap: var(--sp-3);
  max-height: 420px;
  overflow: auto;
}

.dy-picker__item {
  display: flex;
  flex-direction: column;
  gap: var(--sp-1);
  padding: var(--sp-3);
  cursor: pointer;
}

.dy-picker__item:hover {
  opacity: 0.8;
}
</style>
