<script setup lang="ts">
/**
 * 分类树：新建 / 重命名 / 删除 / 拖拽排序（API.md 第十一章）
 * 「全部素材」(slug=all) 为虚拟根，不可重命名、不可删除
 */
import { computed, nextTick, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { categoryApi } from '@/api'
import { notifySuccess } from '@/api/http'
import { useLibraryStore } from '@/stores'
import EmptyState from './EmptyState.vue'
import type { Category } from '@/types'
import type { CategoryReorderItem } from '@/api/category'

const emit = defineEmits<{
  (e: 'changed'): void
}>()

const libraryStore = useLibraryStore()

const treeRef = ref()
const dialogVisible = ref(false)
const dialogMode = ref<'create' | 'rename'>('create')
const submitting = ref(false)
const form = ref({
  id: 0,
  name: '',
  parent_id: null as number | null,
  color: '#4C8DFF',
})

/** 预设颜色选项 */
const COLORS = ['#4C8DFF', '#FB7299', '#FF9800', '#10B981', '#7C5CFF', '#0EA5B7', '#F43F5E']

const categories = computed(() => libraryStore.categories)
const loading = computed(() => libraryStore.categoriesLoading)
const errorMessage = computed(() => libraryStore.categoriesError)
const selectedId = computed(() => libraryStore.selectedCategoryId)

/** 当前选中分类是否为虚拟根，虚拟根不可编辑 */
function isVirtualRoot(node: Category) {
  return node.slug === 'all'
}

/** 计算节点深度（用于限制最深 3 级） */
function depthOf(id: number | null): number {
  if (id === null) return 1
  const node = libraryStore.findCategory(id)
  if (!node) return 1
  let depth = 1
  let parentId = node.parent_id
  while (parentId !== null && depth < 10) {
    depth += 1
    parentId = libraryStore.findCategory(parentId)?.parent_id ?? null
  }
  return depth
}

function onNodeClick(data: Category) {
  libraryStore.selectCategory(isVirtualRoot(data) ? null : data.id)
}

/** el-tree 拖拽判定：虚拟根不可拖动 */
function allowDrag(node: { data: Category }) {
  return !isVirtualRoot(node.data)
}

/** 允许任意位置放置（层级上限由后端校验） */
function allowDrop() {
  return true
}

function openCreate(parent: Category | null) {
  const parentId = parent ? parent.id : null
  if (depthOf(parentId) >= 3) {
    ElMessage({ message: '分类层级最深 3 级，无法继续新建子分类', type: 'warning' })
    return
  }
  dialogMode.value = 'create'
  form.value = { id: 0, name: '', parent_id: parentId, color: '#4C8DFF' }
  dialogVisible.value = true
}

function openRename(node: Category) {
  if (isVirtualRoot(node)) {
    ElMessage({ message: '「全部素材」为虚拟节点，不可重命名', type: 'warning' })
    return
  }
  dialogMode.value = 'rename'
  form.value = {
    id: node.id,
    name: node.name,
    parent_id: node.parent_id,
    color: node.color || '#4C8DFF',
  }
  dialogVisible.value = true
}

async function submitDialog() {
  const name = form.value.name.trim()
  if (!name) {
    ElMessage({ message: '请输入分类名称', type: 'warning' })
    return
  }
  submitting.value = true
  try {
    if (dialogMode.value === 'create') {
      await categoryApi.create({
        name,
        parent_id: form.value.parent_id,
        color: form.value.color,
        icon: 'folder',
        sort_order: 100,
      })
      notifySuccess('分类已创建')
    } else {
      const node = libraryStore.findCategory(form.value.id)
      await categoryApi.update(form.value.id, {
        name,
        parent_id: node?.parent_id ?? null,
        color: form.value.color,
        icon: node?.icon ?? 'folder',
        sort_order: node?.sort_order ?? 100,
      })
      notifySuccess('分类已重命名')
    }
    dialogVisible.value = false
    await libraryStore.loadCategories(true)
    emit('changed')
  } finally {
    submitting.value = false
  }
}

/** 删除分类：有素材时询问迁移目标 */
async function removeCategory(node: Category) {
  if (isVirtualRoot(node)) {
    ElMessage({ message: '「全部素材」为虚拟节点，不可删除', type: 'warning' })
    return
  }
  const hasMaterials = (node.total_count ?? 0) > 0
  try {
    if (hasMaterials) {
      await ElMessageBox.confirm(
        `分类「${node.name}」下有 ${node.total_count} 个素材，删除后这些素材将自动移至「自用素材」。是否继续？`,
        '删除分类',
        { type: 'warning', confirmButtonText: '删除并迁移素材', cancelButtonText: '取消' },
      )
    } else {
      await ElMessageBox.confirm(`确定删除分类「${node.name}」吗？`, '删除分类', {
        type: 'warning',
        confirmButtonText: '删除',
        cancelButtonText: '取消',
      })
    }
  } catch {
    return
  }

  const res = await categoryApi.remove(node.id)
  if (res.moved_count > 0) {
    notifySuccess(`已删除分类，${res.moved_count} 个素材已迁移`)
  } else {
    notifySuccess('分类已删除')
  }
  if (selectedId.value === node.id) libraryStore.selectCategory(null)
  await libraryStore.loadCategories(true)
  emit('changed')
}

/** 拖拽结束：把整棵树的新 parent_id / sort_order 回传后端 */
async function onNodeDrop() {
  await nextTick()
  const items: CategoryReorderItem[] = []
  const walk = (nodes: Category[], parentId: number | null) => {
    nodes.forEach((node, index) => {
      // 虚拟根始终置顶，不参与排序
      if (isVirtualRoot(node)) return
      items.push({ id: node.id, parent_id: parentId, sort_order: index * 10 })
      if (node.children?.length) walk(node.children, node.id)
    })
  }
  walk(categories.value, null)

  if (items.length === 0) return
  try {
    await categoryApi.reorder(items)
    notifySuccess('分类顺序已保存')
    await libraryStore.loadCategories(true)
    emit('changed')
  } catch {
    // 失败时回滚为服务端顺序
    await libraryStore.loadCategories(true)
  }
}

defineExpose({ openCreate })
</script>

<template>
  <div class="category-tree">
    <div class="category-tree__head">
      <span class="category-tree__title">
        <el-icon><FolderOpened /></el-icon>
        素材分类
      </span>
      <el-tooltip content="新建根分类" placement="top">
        <el-button size="small" text @click="openCreate(null)">
          <el-icon><Plus /></el-icon>
        </el-button>
      </el-tooltip>
    </div>

    <EmptyState
      v-if="errorMessage && categories.length === 0"
      size="small"
      error
      icon="WarningFilled"
      title="分类加载失败"
      description="请确认后端服务已启动"
    >
      <el-button size="small" @click="libraryStore.loadCategories()">重试</el-button>
    </EmptyState>

    <div v-else-if="loading && categories.length === 0" class="category-tree__skeleton">
      <el-skeleton :rows="6" animated />
    </div>

    <EmptyState
      v-else-if="categories.length === 0"
      size="small"
      icon="FolderOpened"
      title="暂无分类"
      description="点击右上角 + 新建第一个分类"
    />

    <el-tree
      v-else
      ref="treeRef"
      class="category-tree__body"
      :data="categories"
      node-key="id"
      :props="{ label: 'name', children: 'children' }"
      :expand-on-click-node="false"
      :default-expanded-keys="categories.map((c) => c.id)"
      :current-node-key="selectedId ?? undefined"
      highlight-current
      draggable
      :allow-drop="allowDrop"
      :allow-drag="allowDrag"
      @node-click="onNodeClick"
      @node-drop="onNodeDrop"
    >
      <template #default="{ data }">
        <div class="ct-node">
          <span class="ct-node__dot" :style="{ background: data.color || 'var(--brand-primary)' }" />
          <span class="ct-node__name ellipsis" :title="data.name">{{ data.name }}</span>
          <span class="ct-node__count">
            {{ data.total_count ?? data.material_count ?? 0 }}
          </span>

          <span v-if="!isVirtualRoot(data)" class="ct-node__actions" @click.stop>
            <el-tooltip content="新建子分类" placement="top" :show-after="400">
              <button class="ct-act" @click="openCreate(data)">
                <el-icon><Plus /></el-icon>
              </button>
            </el-tooltip>
            <el-tooltip content="重命名" placement="top" :show-after="400">
              <button class="ct-act" @click="openRename(data)">
                <el-icon><EditPen /></el-icon>
              </button>
            </el-tooltip>
            <el-tooltip content="删除" placement="top" :show-after="400">
              <button class="ct-act ct-act--danger" @click="removeCategory(data)">
                <el-icon><Delete /></el-icon>
              </button>
            </el-tooltip>
          </span>
        </div>
      </template>
    </el-tree>

    <div class="category-tree__hint text-xs text-muted">拖拽分类可调整顺序与层级，最深 3 级</div>

    <!-- 新建 / 重命名弹窗 -->
    <el-dialog
      v-model="dialogVisible"
      :title="dialogMode === 'create' ? '新建分类' : '重命名分类'"
      width="420px"
      align-center
      append-to-body
    >
      <el-form label-position="top">
        <el-form-item label="分类名称">
          <el-input v-model="form.name" maxlength="30" show-word-limit placeholder="例如：知识区" />
        </el-form-item>
        <el-form-item label="标识颜色">
          <div class="color-picker">
            <button
              v-for="c in COLORS"
              :key="c"
              type="button"
              class="color-dot"
              :class="{ 'is-active': form.color === c }"
              :style="{ background: c }"
              @click="form.color = c"
            />
          </div>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="submitting" @click="submitDialog">确定</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped src="./CategoryTree.css"></style>
