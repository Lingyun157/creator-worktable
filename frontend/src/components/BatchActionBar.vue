<script setup lang="ts">
/**
 * 批量操作条：批量打标 / 移动分类 / 删除（API.md 9.5 POST /materials/batch）
 * 自带三个操作弹窗，父组件只需传入选中 id 并监听 done 事件
 */
import { computed, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { materialApi, tagApi } from '@/api'
import { notifySuccess } from '@/api/http'
import { useLibraryStore } from '@/stores'
import TagSelect from './TagSelect.vue'
import type { MaterialBatchResult } from '@/types'

const props = defineProps<{
  ids: number[]
}>()

const emit = defineEmits<{
  (e: 'done', result: MaterialBatchResult): void
  (e: 'clear'): void
}>()

const libraryStore = useLibraryStore()

const submitting = ref(false)
const tagDialog = ref(false)
const moveDialog = ref(false)
const tagMode = ref<'add_tags' | 'remove_tags'>('add_tags')
const tagNames = ref<string[]>([])
const targetCategory = ref<number | null>(null)

const count = computed(() => props.ids.length)
const categoryOptions = computed(() => libraryStore.categoryOptions)

function openTagDialog(mode: 'add_tags' | 'remove_tags') {
  tagMode.value = mode
  tagNames.value = []
  tagDialog.value = true
}

function openMoveDialog() {
  targetCategory.value = libraryStore.selectedCategoryId ?? null
  moveDialog.value = true
}

async function submitTags() {
  if (tagNames.value.length === 0) {
    ElMessage({ message: '请至少选择一个标签', type: 'warning' })
    return
  }
  submitting.value = true
  try {
    const tagIds = await tagApi.resolveIds(tagNames.value, tagMode.value === 'add_tags')
    if (tagIds.length === 0) {
      ElMessage({ message: '没有可用的标签，请重新选择', type: 'warning' })
      return
    }
    const res = await materialApi.batch({
      ids: props.ids,
      action: tagMode.value,
      tag_ids: tagIds,
    })
    notifySuccess(
      tagMode.value === 'add_tags'
        ? `已为 ${res.affected} 个素材添加标签`
        : `已为 ${res.affected} 个素材移除标签`,
    )
    tagDialog.value = false
    emit('done', res)
  } finally {
    submitting.value = false
  }
}

async function submitMove() {
  submitting.value = true
  try {
    const res = await materialApi.batch({
      ids: props.ids,
      action: 'move_category',
      category_id: targetCategory.value,
    })
    notifySuccess(`已移动 ${res.affected} 个素材`)
    moveDialog.value = false
    emit('done', res)
    await libraryStore.loadCategories(true)
  } finally {
    submitting.value = false
  }
}

async function removeSelected() {
  // 第一步：确认数量
  try {
    await ElMessageBox.confirm(
      `即将删除 ${count.value} 个素材的库记录，此操作不可恢复。是否继续？`,
      '批量删除素材',
      { type: 'warning', confirmButtonText: '继续', cancelButtonText: '取消' },
    )
  } catch {
    return
  }

  // 第二步：单独询问是否连物理文件一起删除（危险操作需二次确认）
  let deleteFile = false
  try {
    await ElMessageBox.confirm(
      '是否同时删除本地磁盘上的素材文件？选择「仅删除记录」不会影响磁盘文件。',
      '是否删除物理文件',
      {
        type: 'warning',
        confirmButtonText: '同时删除文件',
        cancelButtonText: '仅删除记录',
        distinguishCancelAndClose: true,
      },
    )
    deleteFile = true
  } catch (action) {
    if (action === 'close') return
    deleteFile = false
  }

  submitting.value = true
  try {
    const res = await materialApi.batch({
      ids: props.ids,
      action: 'delete',
      delete_file: deleteFile,
    })
    notifySuccess(`已删除 ${res.affected} 个素材${deleteFile ? '（含物理文件）' : ''}`)
    emit('done', res)
    await libraryStore.loadCategories(true)
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <transition name="fade-slide">
    <div v-if="count > 0" class="batch-bar wt-glass">
      <div class="batch-bar__info">
        <el-icon><Select /></el-icon>
        <span>已选择 <strong>{{ count }}</strong> 个素材</span>
      </div>

      <div class="batch-bar__actions">
        <el-button size="small" @click="openTagDialog('add_tags')">
          <el-icon><PriceTag /></el-icon>批量打标
        </el-button>
        <el-button size="small" @click="openTagDialog('remove_tags')">
          <el-icon><Remove /></el-icon>移除标签
        </el-button>
        <el-button size="small" @click="openMoveDialog">
          <el-icon><FolderAdd /></el-icon>移动分类
        </el-button>
        <el-button size="small" type="danger" plain :loading="submitting" @click="removeSelected">
          <el-icon><Delete /></el-icon>批量删除
        </el-button>
        <el-button size="small" text @click="emit('clear')">取消选择</el-button>
      </div>
    </div>
  </transition>

  <!-- 打标弹窗 -->
  <el-dialog
    v-model="tagDialog"
    :title="tagMode === 'add_tags' ? '批量添加标签' : '批量移除标签'"
    width="480px"
    align-center
    append-to-body
  >
    <p class="text-sm text-secondary mb-4">
      将对选中的 {{ count }} 个素材{{ tagMode === 'add_tags' ? '添加' : '移除' }}以下标签：
    </p>
    <TagSelect v-model="tagNames" placeholder="选择或输入标签" />
    <template #footer>
      <el-button @click="tagDialog = false">取消</el-button>
      <el-button type="primary" :loading="submitting" @click="submitTags">确定</el-button>
    </template>
  </el-dialog>

  <!-- 移动分类弹窗 -->
  <el-dialog v-model="moveDialog" title="批量移动分类" width="460px" align-center append-to-body>
    <p class="text-sm text-secondary mb-4">将选中的 {{ count }} 个素材移动到：</p>
    <el-select
      v-model="targetCategory"
      clearable
      filterable
      placeholder="选择目标分类（留空则移出分类）"
      style="width: 100%"
    >
      <el-option
        v-for="opt in categoryOptions"
        :key="opt.value"
        :label="opt.label"
        :value="opt.value"
      />
    </el-select>
    <template #footer>
      <el-button @click="moveDialog = false">取消</el-button>
      <el-button type="primary" :loading="submitting" @click="submitMove">确定移动</el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.batch-bar {
  position: sticky;
  top: 0;
  z-index: 10;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--sp-4);
  flex-wrap: wrap;
  padding: var(--sp-3) var(--sp-4);
  margin-bottom: var(--sp-4);
  border: 1px solid var(--brand-primary-fade);
  border-radius: var(--r-lg);
  background: rgba(76, 125, 249, 0.06);
  box-shadow: var(--shadow-sm);
}

.batch-bar__info {
  display: flex;
  align-items: center;
  gap: var(--sp-2);
  font-size: 13px;
  color: var(--text-primary);
}
.batch-bar__info .el-icon {
  color: var(--brand-primary);
}

.batch-bar__actions {
  display: flex;
  align-items: center;
  gap: var(--sp-2);
  flex-wrap: wrap;
}

.batch-bar__actions :deep(.el-button) {
  margin-left: 0;
}
</style>
