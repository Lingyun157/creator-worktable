<script setup lang="ts">
/**
 * 抖音CLI 工作台：扫码授权 + 作品/收藏/文案只读查询。
 * 数据来自抖音开放平台官方 CLI，当前版本不做发布、评论等写操作。
 */
import { computed, onMounted, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { douyinApi } from '@/api'
import PageHeader from '@/components/PageHeader.vue'
import EmptyState from '@/components/EmptyState.vue'
import type {
  DouyinCapabilities,
  DouyinLoginBegin,
  DouyinResult,
  DouyinStatus,
} from '@/types/douyin'

const capabilities = ref<DouyinCapabilities | null>(null)
const loadingCapabilities = ref(false)
const status = ref<DouyinStatus | null>(null)
const loadingStatus = ref(false)
const loggingIn = ref(false)
const checking = ref(false)
const beginInfo = ref<DouyinLoginBegin | null>(null)
const qrToken = ref('')

const activeTab = ref<'videos' | 'favorites' | 'text'>('videos')
const count = ref(20)
const result = ref<DouyinResult | null>(null)
const busy = ref(false)
const videoId = ref('')
const textResult = ref<DouyinResult | null>(null)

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
  if (loggedIn.value) return '已授权'
  return '未授权'
})
const statusTip = computed(() => {
  const s = status.value
  if (!s) return '本地没有可用的抖音CLI 登录态，扫码授权后即可查询。'
  if (s.logged_in) return `授权有效${s.expires_at ? `，票据有效期至 ${s.expires_at}` : ''}`
  if (s.reauthorization_required) return '登录态缺失或已过期，请扫码重新授权。'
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

onMounted(() => {
  void loadCapabilities()
  void loadStatus()
})
</script>

<template>
  <div class="dy-view">
    <PageHeader
      title="抖音CLI · 账号与作品"
      description="扫码授权后，查询自己的作品、口播文案与收藏。数据来自抖音开放平台官方接口。"
      eyebrow="创作工具"
    >
      <template #actions>
        <span class="dy-status" :class="loggedIn ? 'is-on' : 'is-off'">{{ statusLabel }}</span>
        <el-button size="small" :loading="loadingStatus" @click="loadStatus">刷新状态</el-button>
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
        本页只做查询，不发布、不评论、不发送消息；请勿把二维码分享给他人，可在抖音「设置 → 授权管理」随时撤回授权。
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
        检测到投稿与评论命令，说明官方 CLI 已更新；工作台可据此解锁发布与评论回复。
      </p>
      <p v-else class="dy-cap__hint">
        当前安装包没有投稿与评论命令，因此本页只做查询。官方 CLI 更新后点「重新检测」即可自动识别，无需改动工作台代码。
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
      </el-tabs>
    </section>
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
</style>
