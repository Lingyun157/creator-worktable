<script setup lang="ts">
/**
 * 首页「最近入库素材」卡片
 */
import { computed } from 'vue'
import { useRouter } from 'vue-router'
import EmptyState from '../EmptyState.vue'
import { materialApi } from '@/api'
import { MEDIA_TYPE_LABELS } from '@/types/common'
import type { Material } from '@/types'
import { formatBytes, formatDuration, formatRelativeTime } from '@/utils/format'

const props = defineProps<{
  materials: Material[]
  loading?: boolean
}>()

const router = useRouter()

const items = computed(() => (props.materials ?? []).slice(0, 8))

function goLibrary() {
  void router.push('/materials')
}
</script>

<template>
  <div class="recent-materials">
    <EmptyState
      v-if="loading"
      size="small"
      loading
      title="加载中"
    />

    <EmptyState
      v-else-if="items.length === 0"
      size="small"
      icon="Files"
      title="素材库还是空的"
      description="下载或导入素材后，最新入库的素材会展示在这里"
    >
      <el-button size="small" type="primary" @click="goLibrary">前往素材库</el-button>
    </EmptyState>

    <div v-else class="recent-materials__grid">
      <button
        v-for="m in items"
        :key="m.id"
        type="button"
        class="rm-item"
        :title="m.title"
        @click="goLibrary"
      >
        <div class="rm-item__thumb">
          <img :src="materialApi.thumbnailUrl(m.id, 260, 146)" alt="" loading="lazy" />
          <span v-if="m.duration" class="rm-item__duration mono">
            {{ formatDuration(m.duration) }}
          </span>
        </div>
        <div class="rm-item__body">
          <div class="rm-item__title ellipsis">{{ m.title }}</div>
          <div class="rm-item__meta">
            <span>{{ MEDIA_TYPE_LABELS[m.media_type] ?? m.media_type }}</span>
            <span>{{ formatBytes(m.file_size) }}</span>
            <span>{{ formatRelativeTime(m.created_at) }}</span>
          </div>
        </div>
      </button>
    </div>
  </div>
</template>

<style scoped>
.recent-materials__grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(150px, 1fr));
  gap: var(--sp-3);
}

.rm-item {
  display: flex;
  flex-direction: column;
  padding: 0;
  border: 1px solid var(--border-light);
  border-radius: var(--r-md);
  background: var(--bg-surface);
  font-family: inherit;
  text-align: left;
  cursor: pointer;
  overflow: hidden;
  transition: all var(--dur-base) var(--ease-out);
}
.rm-item:hover {
  border-color: var(--brand-primary-fade);
  box-shadow: var(--shadow-sm);
  transform: translateY(-2px);
}

.rm-item__thumb {
  position: relative;
  aspect-ratio: 16 / 10;
  background: var(--bg-sunken);
}
.rm-item__thumb img {
  width: 100%;
  height: 100%;
  object-fit: cover;
}

.rm-item__duration {
  position: absolute;
  right: 5px;
  bottom: 5px;
  padding: 1px 5px;
  border-radius: var(--r-xs);
  background: rgba(20, 26, 46, 0.75);
  color: #fff;
  font-size: 10.5px;
}

.rm-item__body {
  padding: 7px 9px 9px;
}

.rm-item__title {
  font-size: 12.5px;
  font-weight: 500;
  color: var(--text-primary);
}

.rm-item__meta {
  display: flex;
  gap: var(--sp-2);
  margin-top: 3px;
  font-size: 10.5px;
  color: var(--text-muted);
  flex-wrap: wrap;
}
</style>
