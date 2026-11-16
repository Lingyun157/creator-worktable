<script setup lang="ts">
/**
 * 自定义皮肤 DIY 面板（设置 → 界面与更新）
 *
 * 逐项列出素材槽位、建议尺寸、文件名、用途与制图注意点；
 * 上传走后端 `自定义皮肤/` 目录，上传完立即重建覆盖样式，无需刷新。
 */
import { computed, onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { RefreshRight } from '@element-plus/icons-vue'
import {
  COLOR_SPECS,
  SLOT_GROUPS,
  SLOT_SPECS,
  useSkin,
  type SkinColorSpec,
  type SkinSlotId,
  type SkinSlotSpec,
} from '@/skins'
import { notifyWarning } from '@/api/http'
import FileDropZone from '@/components/FileDropZone.vue'
import { collectDroppedFiles } from '@/utils/upload'
import type { DropUploader, UploadedFile } from '@/utils/upload'

const {
  skin,
  customAssets,
  customColors,
  customDir,
  refreshCustomAssets,
  uploadAsset,
  removeAsset,
  setColor,
  resetColors,
  setSkin,
} = useSkin()

const grouped = computed(() =>
  SLOT_GROUPS.map((group) => ({
    group,
    items: SLOT_SPECS.filter((s) => s.group === group),
  })),
)

const activeSlot = ref<SkinSlotId | null>(null)
const dialogVisible = ref(false)
const uploading = ref<SkinSlotId | null>(null)
const removing = ref<SkinSlotId | null>(null)
const rowDragging = ref<SkinSlotId | null>(null)

function assetFor(slot: SkinSlotId) {
  return customAssets.value[slot]
}

function previewSrc(spec: SkinSlotSpec): string {
  return assetFor(spec.id)?.url ?? `/art/${spec.defaultFile}`
}

function actualSize(slot: SkinSlotId): string {
  const asset = assetFor(slot)
  return asset?.width && asset.height ? `${asset.width}×${asset.height}` : ''
}

/** 所有槽位共用同一个「拖入 + 点击」上传通道 */
async function uploadToSlot(slot: SkinSlotId, file: File, onProgress?: (r: number) => void): Promise<UploadedFile> {
  uploading.value = slot
  try {
    onProgress?.(0.35)
    const info = await uploadAsset(slot, file)
    onProgress?.(1)
    const spec = SLOT_SPECS.find((s) => s.id === slot)
    if (info?.width && info.height && spec && (info.width !== spec.width || info.height !== spec.height)) {
      notifyWarning(
        `已上传「${spec.label}」，实际 ${info.width}×${info.height}，建议 ${spec.width}×${spec.height}，可能出现拉伸`,
      )
    } else {
      ElMessage({ message: `已替换「${spec?.label ?? slot}」`, type: 'success', duration: 1800 })
    }
    await refreshCustomAssets()
    return {
      upload_id: '', name: file.name, size: file.size,
      ext: file.name.slice(file.name.lastIndexOf('.')),
      media_type: 'image', supported: true, probe: null,
      probe_error: null, created_at: '',
    }
  } catch (e) {
    ElMessage({ message: (e as Error).message || '上传失败', type: 'error', duration: 2800 })
    throw e
  } finally {
    uploading.value = null
  }
}

function pick(slot: SkinSlotId): void {
  activeSlot.value = slot
  dialogVisible.value = true
}

const slotUploader: DropUploader = (file, onProgress) =>
  uploadToSlot(activeSlot.value as SkinSlotId, file, onProgress)

function onRowDragOver(e: DragEvent, slot: SkinSlotId) {
  e.preventDefault()
  e.stopPropagation()
  rowDragging.value = slot
}

function onRowDragLeave(e: DragEvent) {
  e.preventDefault()
  e.stopPropagation()
  rowDragging.value = null
}

async function onRowDrop(e: DragEvent, slot: SkinSlotId) {
  e.preventDefault()
  e.stopPropagation()
  rowDragging.value = null
  const files = await collectDroppedFiles(e, 1)
  const image = files.find((f) => f.type.startsWith('image/'))
  if (!image) {
    ElMessage({ message: '皮肤素材只支持图片文件', type: 'warning' })
    return
  }
  try {
    await uploadToSlot(slot, image)
  } catch {
    /* 错误已在 uploadToSlot 内提示 */
  }
}

async function remove(slot: SkinSlotId): Promise<void> {
  removing.value = slot
  try {
    await removeAsset(slot)
    ElMessage({ message: '已恢复内置素材', type: 'success', duration: 1600 })
  } catch (e) {
    ElMessage({ message: (e as Error).message || '删除失败', type: 'error', duration: 2600 })
  } finally {
    removing.value = null
  }
}

function onColor(id: SkinColorSpec['id'], ev: Event): void {
  setColor(id, (ev.target as HTMLInputElement).value)
}

onMounted(() => {
  void refreshCustomAssets()
})
</script>

<template>
  <div class="skin-cust">
    <header class="skin-cust__head">
      <div class="skin-cust__head-text">
        <div class="skin-cust__title">自定义素材 · 规格清单</div>
        <p class="skin-cust__intro">
          按下面给出的尺寸做图，逐项上传即可；也可以直接把图片放进目录并按槽位命名。
          支持 PNG / WebP / JPG，单张 ≤ 12MB，透明底优先。<strong>全部可选</strong>，
          未上传的槽位自动沿用内置爱弥斯素材。自定义皮肤复用同一套 UI 骨架，
          只替换图片与品牌配色，不会改变布局。
        </p>
        <div v-if="customDir" class="skin-cust__dir mono" :title="customDir">
          目录：{{ customDir }}
        </div>
      </div>
      <div class="skin-cust__head-ops">
        <el-button size="small" :icon="RefreshRight" @click="refreshCustomAssets">刷新</el-button>
        <el-button v-if="skin !== 'custom'" size="small" type="primary" @click="setSkin('custom')">
          应用自定义皮肤
        </el-button>
        <el-tag v-else size="small" type="success" effect="plain">当前已启用</el-tag>
      </div>
    </header>

    <el-dialog v-model="dialogVisible" title="上传自定义皮肤素材" width="520px" destroy-on-close>
      <p class="skin-cust__drop-hint">
        {{ SLOT_SPECS.find((s) => s.id === activeSlot)?.label }} · 建议
        {{ SLOT_SPECS.find((s) => s.id === activeSlot)?.width }} ×
        {{ SLOT_SPECS.find((s) => s.id === activeSlot)?.height }} px，透明底 PNG 优先
      </p>
      <FileDropZone
        title="拖拽图片到这里，或点击选择"
        subtitle="也可以直接把图片拖到下方对应的素材行上"
        accept="image/png,image/webp,image/jpeg"
        :multiple="false"
        :directory="false"
        :max-size-mb="12"
        :show-probe="false"
        :show-list="false"
        compact
        :uploader="slotUploader"
        hide-storage-hint
        @uploaded="dialogVisible = false"
      />
    </el-dialog>

    <section v-for="block in grouped" :key="block.group" class="skin-cust__group">
      <div class="skin-cust__group-title">{{ block.group }}</div>
      <div
        v-for="spec in block.items"
        :key="spec.id"
        class="skin-cust__row"
        :class="{ 'is-dropping': rowDragging === spec.id }"
        data-dropzone
        @dragover="onRowDragOver($event, spec.id)"
        @dragleave="onRowDragLeave"
        @drop="onRowDrop($event, spec.id)"
      >
        <div class="skin-cust__thumb">
          <img :src="previewSrc(spec)" :alt="spec.label" />
        </div>

        <div class="skin-cust__info">
          <div class="skin-cust__name">
            {{ spec.label }}
            <span class="skin-cust__state" :class="{ 'is-custom': !!assetFor(spec.id) }">
              {{ assetFor(spec.id) ? '已自定义' : '内置素材' }}
            </span>
            <span v-if="spec.optional" class="skin-cust__optional">可选</span>
          </div>
          <div class="skin-cust__usage">{{ spec.usage }}</div>
          <div class="skin-cust__hint">{{ spec.hint }}</div>
          <div class="skin-cust__meta">
            <span class="mono skin-cust__size">{{ spec.width }} × {{ spec.height }} px</span>
            <code>{{ spec.id }}.png / .webp / .jpg</code>
            <span v-if="actualSize(spec.id)" class="mono skin-cust__actual">
              实际 {{ actualSize(spec.id) }}
            </span>
          </div>
        </div>

        <div class="skin-cust__ops">
          <el-button size="small" :loading="uploading === spec.id" @click="pick(spec.id)">
            {{ assetFor(spec.id) ? '替换' : '上传' }}
          </el-button>
          <el-button
            v-if="assetFor(spec.id)"
            size="small"
            :loading="removing === spec.id"
            @click="remove(spec.id)"
          >
            恢复内置
          </el-button>
        </div>
      </div>
    </section>

    <section class="skin-cust__colors">
      <div class="skin-cust__group-title">品牌配色</div>
      <p class="skin-cust__hint">
        三支品牌色会同步替换骨架里由它们派生的渐变、光晕与描边；
        浅色模式自动压暗一档保证可读，背景与文字色保持不变。改动即时生效。
      </p>
      <div class="skin-cust__color-list">
        <label v-for="color in COLOR_SPECS" :key="color.id" class="skin-cust__color">
          <input
            type="color"
            :value="customColors[color.id]"
            :aria-label="color.label"
            @input="onColor(color.id, $event)"
          />
          <span class="skin-cust__color-meta">
            <span class="skin-cust__color-label">{{ color.label }}</span>
            <span class="skin-cust__color-hint">{{ color.hint }}</span>
          </span>
        </label>
        <el-button size="small" @click="resetColors">恢复默认配色</el-button>
      </div>
    </section>
  </div>
</template>

<style scoped>
.skin-cust {
  display: flex;
  flex-direction: column;
  gap: var(--sp-4);
}

.skin-cust__head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: var(--sp-4);
  flex-wrap: wrap;
  padding: var(--sp-4);
  border: 1px dashed var(--border-strong);
  border-radius: var(--r-md);
  background: var(--bg-surface-2);
}

.skin-cust__head-text {
  flex: 1;
  min-width: 260px;
}

.skin-cust__title {
  font-size: 13.5px;
  font-weight: 650;
  color: var(--text-primary);
}

.skin-cust__intro {
  margin-top: 6px;
  font-size: 12px;
  line-height: 1.7;
  color: var(--text-secondary);
}

.skin-cust__dir {
  margin-top: 8px;
  font-size: 11px;
  color: var(--text-muted);
  word-break: break-all;
}

.skin-cust__head-ops {
  display: flex;
  align-items: center;
  gap: var(--sp-2);
  flex-wrap: wrap;
}

.skin-cust__file {
  display: none;
}

.skin-cust__drop-hint {
  margin: 0 0 var(--sp-3);
  font-size: 12px;
  color: var(--text-secondary);
}

.skin-cust__row.is-dropping {
  background: var(--brand-primary-soft);
  outline: 1.5px dashed var(--brand-primary);
  outline-offset: 4px;
}

.skin-cust__group-title {
  margin-bottom: var(--sp-2);
  font-size: 10.5px;
  font-weight: 700;
  letter-spacing: 0.16em;
  color: var(--text-muted);
}

.skin-cust__row {
  display: grid;
  grid-template-columns: 84px minmax(0, 1fr) auto;
  gap: var(--sp-3);
  align-items: start;
  padding: var(--sp-3) 0;
  border-top: 1px dashed var(--border-light);
}

.skin-cust__thumb {
  display: grid;
  place-items: center;
  width: 84px;
  height: 60px;
  overflow: hidden;
  border: 1px solid var(--border-light);
  border-radius: var(--r-sm);
  background: var(--bg-sunken);
}

.skin-cust__thumb img {
  max-width: 100%;
  max-height: 100%;
  object-fit: contain;
}

.skin-cust__info {
  display: flex;
  flex-direction: column;
  gap: 3px;
  min-width: 0;
}

.skin-cust__name {
  display: flex;
  align-items: center;
  gap: var(--sp-2);
  font-size: 13px;
  font-weight: 600;
  color: var(--text-primary);
}

.skin-cust__state,
.skin-cust__optional {
  padding: 1px 6px;
  border-radius: var(--r-full);
  background: var(--bg-fill);
  color: var(--text-muted);
  font-size: 10px;
  font-weight: 500;
  white-space: nowrap;
}

.skin-cust__state.is-custom {
  background: var(--brand-primary-soft);
  color: var(--brand-primary);
}

.skin-cust__usage {
  font-size: 12px;
  line-height: 1.5;
  color: var(--text-secondary);
}

.skin-cust__hint {
  font-size: 11.5px;
  line-height: 1.6;
  color: var(--text-muted);
}

.skin-cust__meta {
  display: flex;
  align-items: center;
  gap: var(--sp-3);
  flex-wrap: wrap;
  margin-top: 3px;
  font-size: 10.5px;
  color: var(--text-muted);
}

.skin-cust__size {
  color: var(--brand-primary);
  font-weight: 650;
}

.skin-cust__meta code {
  padding: 1px 5px;
  border-radius: 4px;
  background: var(--bg-fill);
  font-family: var(--font-mono);
}

.skin-cust__actual {
  color: var(--accent-amber);
}

.skin-cust__ops {
  display: flex;
  gap: var(--sp-2);
  flex-wrap: wrap;
  justify-content: flex-end;
}

.skin-cust__colors {
  padding-top: var(--sp-3);
  border-top: 1px dashed var(--border-light);
}

.skin-cust__color-list {
  display: flex;
  align-items: center;
  gap: var(--sp-4);
  flex-wrap: wrap;
  margin-top: var(--sp-3);
}

.skin-cust__color {
  display: flex;
  align-items: center;
  gap: var(--sp-2);
  cursor: pointer;
}

.skin-cust__color input[type='color'] {
  width: 32px;
  height: 32px;
  padding: 2px;
  border: 1px solid var(--border-base);
  border-radius: var(--r-sm);
  background: var(--bg-surface);
  cursor: pointer;
}

.skin-cust__color-meta {
  display: flex;
  flex-direction: column;
  gap: 1px;
}

.skin-cust__color-label {
  font-size: 12.5px;
  font-weight: 600;
  color: var(--text-primary);
}

.skin-cust__color-hint {
  font-size: 10.5px;
  color: var(--text-muted);
}

@media (max-width: 760px) {
  .skin-cust__row {
    grid-template-columns: 68px minmax(0, 1fr);
  }
  .skin-cust__thumb {
    width: 68px;
    height: 52px;
  }
  .skin-cust__ops {
    grid-column: 1 / -1;
    justify-content: flex-start;
  }
}
</style>
