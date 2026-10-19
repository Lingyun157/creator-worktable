<script setup lang="ts">
/**
 * 右侧素材详情面板（复刻工作台右栏）：
 * 海报 + 标题 + 元信息 + 「关于该素材」+ 底部主 CTA，
 * 由 useDetailPanel 全局状态驱动，素材库等页面唤起。
 */
import { computed, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { ArrowLeft, FolderOpened, VideoPlay, CopyDocument } from '@element-plus/icons-vue'
import { materialApi } from '@/api'
import { notifySuccess } from '@/api/http'
import { MEDIA_TYPE_LABELS, PLATFORM_LABELS } from '@/types/common'
import type { EditorTarget } from '@/types'
import { formatBytes, formatDuration, formatDate } from '@/utils/format'
import MaterialPreviewDialog from './MaterialPreviewDialog.vue'
import MaterialEditDialog from './MaterialEditDialog.vue'
import { useDetailPanel, closeDetail } from '@/composables/useDetailPanel'

const detail = useDetailPanel()
const previewVisible = ref(false)
const editVisible = ref(false)
const thumbError = ref(false)

const material = computed(() => detail.material)

const thumbUrl = computed(() =>
  material.value ? materialApi.thumbnailUrl(material.value.id, 720, 480) : '',
)

const typeLabel = computed(
  () => (material.value && MEDIA_TYPE_LABELS[material.value.media_type]) || '素材',
)
const platformLabel = computed(
  () => (material.value && PLATFORM_LABELS[material.value.platform]) || '本地',
)

const isVideo = computed(() => material.value?.media_type === 'video')

const statusInfo = computed(() => {
  const map = {
    ready: { label: '文件就绪', tone: 'ok' },
    missing: { label: '文件缺失', tone: 'warn' },
    corrupted: { label: '文件损坏', tone: 'warn' },
  } as const
  return material.value ? map[material.value.status] : null
})

const aboutText = computed(() => {
  const m = material.value
  if (!m) return ''
  if (m.notes) return m.notes
  const parts = [`来自${platformLabel.value}`]
  if (m.author) parts.push(`作者 ${m.author}`)
  parts.push(`于 ${formatDate(m.created_at)} 加入素材库`)
  return `${parts.join('，')}。可在预览中查看详情，或一键导出到剪辑工程。`
})

const resolution = computed(() => {
  const m = material.value
  if (!m?.width || !m?.height) return '—'
  return `${m.width} × ${m.height}`
})

function onThumbError() {
  thumbError.value = true
}

async function openFolder() {
  if (!material.value) return
  await materialApi.openFolder(material.value.id)
  notifySuccess('已打开所在文件夹')
}

async function copyPath() {
  if (!material.value) return
  const res = await materialApi.copyPath(material.value.id)
  notifySuccess(`路径已复制：${res.path}`)
}

async function exportToEditor(target: EditorTarget) {
  if (!material.value) return
  const label = target === 'jianying' ? '剪映' : 'Premiere'
  const res = await materialApi.exportToEditor(material.value.id, target)
  if (res.fallback) {
    ElMessage({
      message: `已降级处理：${res.draft_path}（未能直接生成 ${label} 工程）`,
      type: 'warning',
      duration: 5200,
      showClose: true,
    })
  } else {
    notifySuccess(`已导入${label}：${res.draft_path}`)
  }
}

function onSaved() {
  notifySuccess('已更新')
  detail.onChange?.()
}
</script>

<template>
  <Transition name="panel">
    <aside v-if="detail.open && material" class="detail wt-glass" role="dialog" aria-label="素材详情">
      <header class="detail__head">
        <button class="detail__icon-btn wt-press" title="返回" @click="closeDetail">
          <el-icon :size="17"><ArrowLeft /></el-icon>
        </button>
        <span class="detail__head-label">素材详情</span>
        <button class="detail__icon-btn wt-press" title="打开所在文件夹" @click="openFolder">
          <el-icon :size="17"><FolderOpened /></el-icon>
        </button>
      </header>

      <div class="detail__body wt-scroll">
        <button class="detail__poster wt-press" type="button" @click="previewVisible = true">
          <img
            v-if="!thumbError"
            :src="thumbUrl"
            :alt="material.title"
            loading="lazy"
            @error="onThumbError"
          />
          <span v-else class="detail__poster-fallback">{{ typeLabel }}</span>
          <span v-if="isVideo" class="detail__play">
            <el-icon :size="15"><VideoPlay /></el-icon>
            播放预览
          </span>
        </button>

        <h3 class="detail__title">{{ material.title }}</h3>

        <div class="detail__meta">
          <span>{{ typeLabel }}</span>
          <i />
          <span v-if="material.duration">{{ formatDuration(material.duration) }}</span>
          <i v-if="material.duration" />
          <span>{{ material.quality || resolution }}</span>
        </div>

        <section class="detail__section">
          <h4 class="detail__section-title">关于该素材</h4>
          <p class="detail__about">{{ aboutText }}</p>
        </section>

        <dl class="detail__info">
          <div class="detail__row">
            <dt>文件名</dt>
            <dd class="ellipsis" :title="material.file_name">{{ material.file_name }}</dd>
          </div>
          <div class="detail__row">
            <dt>大小</dt>
            <dd>{{ formatBytes(material.file_size) }}</dd>
          </div>
          <div class="detail__row">
            <dt>分辨率</dt>
            <dd>{{ resolution }}</dd>
          </div>
          <div class="detail__row">
            <dt>加入时间</dt>
            <dd>{{ formatDate(material.created_at) }}</dd>
          </div>
        </dl>

        <div v-if="material.tags?.length" class="detail__tags">
          <span v-for="tag in material.tags" :key="tag.id" class="detail__tag">
            {{ tag.name }}
          </span>
        </div>
      </div>

      <footer class="detail__foot">
        <div class="detail__foot-info">
          <strong>{{ formatBytes(material.file_size) }}</strong>
          <span class="detail__status" :class="`is-${statusInfo?.tone}`">
            {{ statusInfo?.label }}
          </span>
        </div>
        <button class="detail__cta wt-press" type="button" @click="previewVisible = true">
          立即预览
        </button>
      </footer>

      <div class="detail__quick">
        <button type="button" class="detail__quick-btn" @click="copyPath">
          <el-icon :size="14"><CopyDocument /></el-icon>复制路径
        </button>
        <button type="button" class="detail__quick-btn" @click="openFolder">
          <el-icon :size="14"><FolderOpened /></el-icon>打开文件夹
        </button>
        <button type="button" class="detail__quick-btn" @click="exportToEditor('jianying')">
          导出剪映
        </button>
        <button type="button" class="detail__quick-btn" @click="exportToEditor('premiere')">
          导出 PR
        </button>
      </div>

      <MaterialPreviewDialog
        v-model="previewVisible"
        :material="material"
        @edit="() => { previewVisible = false; editVisible = true }"
      />
      <MaterialEditDialog v-model="editVisible" :material="material" @saved="onSaved" />
    </aside>
  </Transition>
</template>

<style scoped>
.detail {
  position: absolute;
  top: calc(var(--topbar-height) + 12px);
  right: 12px;
  bottom: 12px;
  z-index: var(--z-dropdown);
  display: flex;
  flex-direction: column;
  width: min(372px, calc(100vw - 32px));
  border-radius: var(--r-xl);
  overflow: hidden;
}

/* 入场：从右侧滑入 + 去模糊 */
.panel-enter-active {
  transition:
    transform 0.5s var(--ease-out-expo),
    opacity 0.4s var(--ease-out-expo),
    filter 0.45s var(--ease-out-expo);
}
.panel-leave-active {
  transition:
    transform 0.28s var(--ease-in-out),
    opacity 0.24s var(--ease-in-out),
    filter 0.24s var(--ease-in-out);
}
.panel-enter-from,
.panel-leave-to {
  opacity: 0;
  transform: translateX(48px);
  filter: blur(6px);
}

/* ---------------- 头部 ---------------- */
.detail__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--sp-3);
  padding: var(--sp-4) var(--sp-5);
  border-bottom: 1px solid var(--border-light);
}

.detail__head-label {
  font-size: 13.5px;
  font-weight: 600;
  color: var(--text-primary);
  letter-spacing: -0.01em;
}

.detail__icon-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 34px;
  height: 34px;
  border: none;
  border-radius: var(--r-full);
  background: transparent;
  color: var(--text-secondary);
  cursor: pointer;
  transition: background var(--dur-fast) var(--ease-out), color var(--dur-fast) var(--ease-out);
}
.detail__icon-btn:hover {
  background: var(--bg-fill);
  color: var(--text-primary);
}

/* ---------------- 主体 ---------------- */
.detail__body {
  flex: 1;
  min-height: 0;
  padding: var(--sp-5);
}

.detail__poster {
  position: relative;
  display: flex;
  align-items: center;
  justify-content: center;
  width: 100%;
  aspect-ratio: 16 / 10;
  padding: 0;
  border: none;
  border-radius: var(--r-lg);
  overflow: hidden;
  background: var(--bg-sunken);
  cursor: zoom-in;
}
.detail__poster img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  transition: transform 0.6s var(--ease-out-expo);
}
.detail__poster:hover img {
  transform: scale(1.04);
}
.detail__poster-fallback {
  font-size: 13px;
  color: var(--text-muted);
}

/* 播放徽标：悬浮海报底部，呼应参考稿的 Watch video */
.detail__play {
  position: absolute;
  left: 12px;
  bottom: 12px;
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 7px 14px;
  border-radius: var(--r-full);
  background: rgba(20, 20, 22, 0.62);
  backdrop-filter: blur(10px);
  color: #fff;
  font-size: 12.5px;
  font-weight: 600;
  letter-spacing: -0.01em;
  transition: background var(--dur-fast) var(--ease-out), transform var(--dur-fast) var(--ease-out);
}
.detail__poster:hover .detail__play {
  background: rgba(20, 20, 22, 0.78);
  transform: translateY(-2px);
}

.detail__title {
  margin-top: var(--sp-4);
  font-size: 18px;
  font-weight: 700;
  letter-spacing: -0.02em;
  line-height: 1.3;
  color: var(--text-primary);
  display: -webkit-box;
  -webkit-line-clamp: 2;
  line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}

.detail__meta {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-top: var(--sp-2);
  font-size: 12.5px;
  font-weight: 500;
  color: var(--text-secondary);
}
.detail__meta i {
  width: 3px;
  height: 3px;
  border-radius: 50%;
  background: var(--text-muted);
}

.detail__section {
  margin-top: var(--sp-5);
}
.detail__section-title {
  font-size: 13.5px;
  font-weight: 650;
  color: var(--text-primary);
}
.detail__about {
  margin-top: var(--sp-2);
  font-size: 13px;
  line-height: 1.7;
  color: var(--text-secondary);
}

.detail__info {
  margin: var(--sp-5) 0 0;
  border-top: 1px solid var(--border-light);
}
.detail__row {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: var(--sp-3);
  padding: 9px 0;
  border-bottom: 1px solid var(--border-light);
}
.detail__row dt {
  flex-shrink: 0;
  font-size: 12px;
  color: var(--text-muted);
}
.detail__row dd {
  margin: 0;
  min-width: 0;
  font-size: 12.5px;
  font-weight: 500;
  color: var(--text-primary);
  font-variant-numeric: tabular-nums;
}

.detail__tags {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: var(--sp-4);
}
.detail__tag {
  padding: 3px 10px;
  border-radius: var(--r-full);
  background: var(--bg-sunken);
  font-size: 11.5px;
  color: var(--text-secondary);
}

/* ---------------- 底部 ---------------- */
.detail__foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--sp-3);
  padding: var(--sp-4) var(--sp-5);
  border-top: 1px solid var(--border-light);
}
.detail__foot-info {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}
.detail__foot-info strong {
  font-size: 14.5px;
  font-weight: 700;
  letter-spacing: -0.01em;
  color: var(--text-primary);
  font-variant-numeric: tabular-nums;
}
.detail__status {
  font-size: 11.5px;
  color: var(--text-muted);
}
.detail__status.is-ok {
  color: var(--accent-emerald);
}
.detail__status.is-warn {
  color: var(--accent-amber);
}

.detail__cta {
  flex-shrink: 0;
  height: 42px;
  padding: 0 22px;
  border: none;
  border-radius: var(--r-full);
  background: var(--brand-primary);
  color: #fff;
  font-family: inherit;
  font-size: 13.5px;
  font-weight: 650;
  letter-spacing: -0.01em;
  cursor: pointer;
  box-shadow: 0 6px 18px var(--brand-primary-fade), 0 2px 6px rgba(0, 0, 0, 0.08);
  transition: background var(--dur-fast) var(--ease-out), transform var(--dur-fast) var(--ease-spring);
}
.detail__cta:hover {
  background: var(--brand-primary-strong);
}

/* 快捷操作行 */
.detail__quick {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 6px;
  padding: 0 var(--sp-5) var(--sp-4);
}
.detail__quick-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 4px;
  height: 32px;
  border: 1px solid var(--border-light);
  border-radius: var(--r-sm);
  background: var(--bg-surface);
  color: var(--text-secondary);
  font-family: inherit;
  font-size: 11.5px;
  font-weight: 500;
  cursor: pointer;
  white-space: nowrap;
  transition: all var(--dur-fast) var(--ease-out);
}
.detail__quick-btn:hover {
  border-color: var(--brand-primary-fade);
  background: var(--brand-primary-soft);
  color: var(--brand-primary);
}

@media (max-width: 640px) {
  .detail__quick {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
</style>
