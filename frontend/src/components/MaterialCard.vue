<script setup lang="ts">
/**
 * 素材卡片（网格视图）：缩略图 + 时长角标 + 元信息 + 标签 + 悬浮操作
 */
import { computed, ref } from 'vue'
import { materialApi } from '@/api'
import { MEDIA_TYPE_LABELS, PLATFORM_LABELS } from '@/types/common'
import type { EditorTarget, Material } from '@/types'
import { formatBytes, formatDuration, formatRelativeTime } from '@/utils/format'

const props = withDefaults(
  defineProps<{
    material: Material
    selectable?: boolean
    selected?: boolean
    /** 是否展示操作按钮（列表页复用时可关闭） */
    showActions?: boolean
  }>(),
  { selectable: false, selected: false, showActions: true },
)

const emit = defineEmits<{
  (e: 'preview', material: Material): void
  (e: 'edit', material: Material): void
  (e: 'delete', material: Material): void
  (e: 'open-folder', material: Material): void
  (e: 'copy-path', material: Material): void
  (e: 'export', material: Material, target: EditorTarget): void
  (e: 'toggle-select', material: Material): void
  (e: 'filter-tag', tagName: string): void
}>()

const thumbError = ref(false)

const thumbUrl = computed(() => materialApi.thumbnailUrl(props.material.id, 480, 270))

const isReady = computed(() => props.material.status === 'ready')

const typeLabel = computed(() => MEDIA_TYPE_LABELS[props.material.media_type] ?? '素材')

const platformLabel = computed(() => PLATFORM_LABELS[props.material.platform] ?? '本地')

/** 卡片图标（缩略图失败时展示） */
const fallbackIcon = computed(() => {
  switch (props.material.media_type) {
    case 'audio':
      return 'Headset'
    case 'image':
      return 'Picture'
    default:
      return 'VideoCamera'
  }
})

function onCardClick() {
  if (props.selectable) emit('toggle-select', props.material)
}

function onMenu(command: string) {
  const m = props.material
  switch (command) {
    case 'preview':
      emit('preview', m)
      break
    case 'edit':
      emit('edit', m)
      break
    case 'path':
      emit('copy-path', m)
      break
    case 'folder':
      emit('open-folder', m)
      break
    case 'jianying':
      emit('export', m, 'jianying')
      break
    case 'premiere':
      emit('export', m, 'premiere')
      break
    case 'delete':
      emit('delete', m)
      break
  }
}
</script>

<template>
  <article
    class="material-card wt-card wt-card--hover"
    :class="{ 'is-selected': selected, 'is-missing': !isReady }"
    @click="onCardClick"
  >
    <!-- 缩略图 -->
    <div class="material-card__thumb">
      <img
        v-if="!thumbError"
        :src="thumbUrl"
        :alt="material.title"
        loading="lazy"
        @error="thumbError = true"
      />
      <div v-else class="material-card__thumb-fallback">
        <el-icon><component :is="fallbackIcon" /></el-icon>
      </div>

      <!-- 角标 -->
      <div class="material-card__badges">
        <span class="badge badge--type">{{ typeLabel }}</span>
        <span v-if="material.quality" class="badge badge--quality">
          {{ material.quality === 'audio_only' ? 'AUDIO' : material.quality.toUpperCase() }}
        </span>
      </div>

      <span v-if="material.duration" class="material-card__duration mono">
        {{ formatDuration(material.duration) }}
      </span>

      <!-- 状态标记 -->
      <div v-if="material.is_duplicate" class="material-card__flag material-card__flag--dup">
        重复
      </div>
      <div v-else-if="!isReady" class="material-card__flag material-card__flag--missing">
        {{ material.status === 'missing' ? '文件丢失' : '文件损坏' }}
      </div>

      <!-- 选择框 -->
      <div v-if="selectable" class="material-card__check" @click.stop="emit('toggle-select', material)">
        <el-checkbox :model-value="selected" />
      </div>

      <!-- 悬浮操作层 -->
      <div v-if="showActions" class="material-card__overlay" @click.stop>
        <el-tooltip content="在线预览" placement="top" :show-after="200">
          <button class="ov-btn" @click="emit('preview', material)">
            <el-icon><VideoPlay /></el-icon>
          </button>
        </el-tooltip>
        <el-tooltip content="编辑信息" placement="top" :show-after="200">
          <button class="ov-btn" @click="emit('edit', material)">
            <el-icon><EditPen /></el-icon>
          </button>
        </el-tooltip>
        <el-tooltip content="打开文件夹" placement="top" :show-after="200">
          <button class="ov-btn" @click="emit('open-folder', material)">
            <el-icon><FolderOpened /></el-icon>
          </button>
        </el-tooltip>
        <el-dropdown trigger="click" @command="onMenu">
          <button class="ov-btn">
            <el-icon><MoreFilled /></el-icon>
          </button>
          <template #dropdown>
            <el-dropdown-menu>
              <el-dropdown-item command="path">
                <el-icon><CopyDocument /></el-icon>复制路径
              </el-dropdown-item>
              <el-dropdown-item command="jianying" divided>
                <el-icon><MagicStick /></el-icon>导入剪映
              </el-dropdown-item>
              <el-dropdown-item command="premiere">
                <el-icon><Film /></el-icon>导入 Premiere
              </el-dropdown-item>
              <el-dropdown-item command="edit" divided>
                <el-icon><EditPen /></el-icon>编辑标题 / 标签
              </el-dropdown-item>
              <el-dropdown-item command="delete" divided>
                <span class="text-rose"><el-icon><Delete /></el-icon>删除素材</span>
              </el-dropdown-item>
            </el-dropdown-menu>
          </template>
        </el-dropdown>
      </div>
    </div>

    <!-- 信息区 -->
    <div class="material-card__body">
      <h3 class="material-card__title clamp-2" :title="material.title">{{ material.title }}</h3>

      <div class="material-card__meta">
        <span class="material-card__platform">{{ platformLabel }}</span>
        <span v-if="material.author" class="material-card__author ellipsis">
          {{ material.author }}
        </span>
      </div>

      <div class="material-card__footer">
        <span class="mono text-muted">{{ formatBytes(material.file_size) }}</span>
        <span class="text-muted">{{ formatRelativeTime(material.created_at) }}</span>
      </div>

      <div v-if="material.tags?.length" class="material-card__tags">
        <button
          v-for="tag in material.tags.slice(0, 3)"
          :key="tag.id"
          class="mini-tag"
          :style="{ '--tag-color': tag.color }"
          type="button"
          @click.stop="emit('filter-tag', tag.name)"
        >
          {{ tag.name }}
        </button>
        <span v-if="material.tags.length > 3" class="mini-tag mini-tag--more">
          +{{ material.tags.length - 3 }}
        </span>
      </div>
    </div>
  </article>
</template>

<style scoped src="./MaterialCard.css"></style>
