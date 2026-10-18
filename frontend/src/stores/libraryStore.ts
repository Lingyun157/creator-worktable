/**
 * 素材库 Store：分类树、标签、筛选条件、视图模式与批量选择
 */
import { computed, ref } from 'vue'
import { defineStore } from 'pinia'
import { categoryApi, tagApi } from '@/api'
import type { Category, Material, MaterialListQuery, Tag } from '@/types'
import type { MaterialStatus, MediaType, Platform, SortOrder } from '@/types/common'
import { notifyError } from '@/api/http'

/** 扁平化后的分类节点（带层级，供下拉/树使用） */
export interface FlatCategory extends Category {
  level: number
}

export type LibraryViewMode = 'grid' | 'list'

export const useLibraryStore = defineStore('library', () => {
  /* ---------------- state ---------------- */
  const categories = ref<Category[]>([])
  const categoriesLoading = ref(false)
  const tags = ref<Tag[]>([])
  const tagsLoading = ref(false)

  /** 当前选中分类；null 表示「全部素材」 */
  const selectedCategoryId = ref<number | null>(null)
  const includeSubcategory = ref(true)
  const viewMode = ref<LibraryViewMode>('grid')

  /** 检索条件 */
  const keyword = ref('')
  const selectedTagIds = ref<number[]>([])
  const mediaTypes = ref<MediaType[]>([])
  const platforms = ref<Platform[]>([])
  const author = ref<string>('')
  const minDuration = ref<number | null>(null)
  const maxDuration = ref<number | null>(null)
  const startDate = ref<string>('')
  const endDate = ref<string>('')
  const onlyDuplicate = ref(false)
  const statusFilter = ref<MaterialStatus | ''>('')
  const sortBy = ref<string>('created_at')
  const order = ref<SortOrder>('desc')

  /** 分页 */
  const page = ref(1)
  const pageSize = ref(24)
  const total = ref(0)

  /** 批量选择 */
  const selectedIds = ref<number[]>([])

  const categoriesError = ref<string | null>(null)

  /* ---------------- getters ---------------- */

  /** 扁平化分类（含层级），用于下拉与计数查找 */
  const flatCategories = computed<FlatCategory[]>(() => {
    const out: FlatCategory[] = []
    const walk = (nodes: Category[], level: number) => {
      for (const node of nodes) {
        out.push({ ...node, level })
        if (node.children?.length) walk(node.children, level + 1)
      }
    }
    walk(categories.value, 0)
    return out
  })

  /** 分类下拉选项（排除虚拟根 / 全部素材） */
  const categoryOptions = computed(() =>
    flatCategories.value
      .filter((c) => c.slug !== 'all')
      .map((c) => ({
        value: c.id,
        label: `${'　'.repeat(c.level)}${c.level > 0 ? '└ ' : ''}${c.name}`,
        color: c.color,
      })),
  )

  const selectedCategory = computed<Category | null>(
    () => flatCategories.value.find((c) => c.id === selectedCategoryId.value) ?? null,
  )

  const allTagIds = computed(() => flatCategories.value.map((c) => c.id))

  /** 当前是否处于「全部素材」 */
  const isAllCategory = computed(
    () => selectedCategoryId.value === null || selectedCategory.value?.slug === 'all',
  )

  /** 是否有生效的筛选条件（用于显示「重置筛选」） */
  const hasActiveFilters = computed(
    () =>
      Boolean(keyword.value) ||
      selectedTagIds.value.length > 0 ||
      mediaTypes.value.length > 0 ||
      platforms.value.length > 0 ||
      Boolean(author.value) ||
      minDuration.value !== null ||
      maxDuration.value !== null ||
      Boolean(startDate.value) ||
      Boolean(endDate.value) ||
      Boolean(statusFilter.value) ||
      onlyDuplicate.value,
  )

  const selectedCount = computed(() => selectedIds.value.length)

  /** 组装素材列表查询参数 */
  const listQuery = computed<MaterialListQuery>(() => {
    const query: MaterialListQuery = {
      page: page.value,
      page_size: pageSize.value,
      sort_by: sortBy.value,
      order: order.value,
      include_subcategory: includeSubcategory.value,
    }
    if (keyword.value.trim()) query.keyword = keyword.value.trim()
    if (!isAllCategory.value && selectedCategoryId.value !== null) {
      query.category_id = selectedCategoryId.value
    }
    if (selectedTagIds.value.length) query.tag_ids = [...selectedTagIds.value]
    if (mediaTypes.value.length) query.media_type = [...mediaTypes.value]
    if (platforms.value.length) query.platform = [...platforms.value]
    if (author.value.trim()) query.author = author.value.trim()
    if (minDuration.value !== null) query.min_duration = minDuration.value
    if (maxDuration.value !== null) query.max_duration = maxDuration.value
    if (startDate.value) query.start_date = startDate.value
    if (endDate.value) query.end_date = endDate.value
    if (statusFilter.value) query.status = statusFilter.value
    if (onlyDuplicate.value) query.only_duplicate = true
    return query
  })

  /* ---------------- actions ---------------- */

  async function loadCategories(silent = false) {
    categoriesLoading.value = true
    try {
      const data = await categoryApi.list(true, true)
      categories.value = data.items ?? []
      categoriesError.value = null
    } catch (e) {
      categoriesError.value = (e as Error).message
      if (!silent) notifyError('分类加载失败，请确认后端服务已启动')
      categories.value = []
    } finally {
      categoriesLoading.value = false
    }
  }

  async function loadTags(limit = 40) {
    tagsLoading.value = true
    try {
      const data = await tagApi.hot(limit)
      tags.value = data.items ?? []
    } catch {
      tags.value = []
    } finally {
      tagsLoading.value = false
    }
  }

  function selectCategory(id: number | null) {
    selectedCategoryId.value = id
    page.value = 1
    clearSelection()
  }

  function resetFilters() {
    keyword.value = ''
    selectedTagIds.value = []
    mediaTypes.value = []
    platforms.value = []
    author.value = ''
    minDuration.value = null
    maxDuration.value = null
    startDate.value = ''
    endDate.value = ''
    onlyDuplicate.value = false
    statusFilter.value = ''
    sortBy.value = 'created_at'
    order.value = 'desc'
    page.value = 1
  }

  function toggleTag(id: number) {
    const set = new Set(selectedTagIds.value)
    if (set.has(id)) set.delete(id)
    else set.add(id)
    selectedTagIds.value = Array.from(set)
    page.value = 1
  }

  function toggleSelection(id: number) {
    const set = new Set(selectedIds.value)
    if (set.has(id)) set.delete(id)
    else set.add(id)
    selectedIds.value = Array.from(set)
  }

  function setSelection(ids: number[]) {
    selectedIds.value = Array.from(new Set(ids))
  }

  function clearSelection() {
    selectedIds.value = []
  }

  function isSelected(id: number) {
    return selectedIds.value.includes(id)
  }

  /** 同步当前页的全选状态 */
  function syncPageSelection(items: Material[], checked: boolean) {
    const pageIds = items.map((m) => m.id)
    if (checked) {
      selectedIds.value = Array.from(new Set([...selectedIds.value, ...pageIds]))
    } else {
      selectedIds.value = selectedIds.value.filter((id) => !pageIds.includes(id))
    }
  }

  function setViewMode(mode: LibraryViewMode) {
    viewMode.value = mode
    localStorage.setItem('wt-library-view', mode)
  }

  function restoreViewMode() {
    const stored = localStorage.getItem('wt-library-view')
    if (stored === 'grid' || stored === 'list') viewMode.value = stored
  }

  /** 分类树上的计数刷新（增删素材后调用） */
  async function refreshCounts() {
    await loadCategories(true)
  }

  /** 在分类树中查找节点（含父链） */
  function findCategory(id: number): FlatCategory | null {
    return flatCategories.value.find((c) => c.id === id) ?? null
  }

  /** 素材默认归档分类 id（按平台推断，找不到返回 null） */
  function defaultCategoryForPlatform(platform: Platform): number | null {
    const slug =
      platform === 'bilibili' ? 'bilibili-video' : platform === 'douyin' ? 'douyin-video' : 'personal'
    return flatCategories.value.find((c) => c.slug === slug)?.id ?? null
  }

  return {
    // state
    categories,
    categoriesLoading,
    categoriesError,
    tags,
    tagsLoading,
    selectedCategoryId,
    includeSubcategory,
    viewMode,
    keyword,
    selectedTagIds,
    mediaTypes,
    platforms,
    author,
    minDuration,
    maxDuration,
    startDate,
    endDate,
    onlyDuplicate,
    statusFilter,
    sortBy,
    order,
    page,
    pageSize,
    total,
    selectedIds,
    // getters
    flatCategories,
    categoryOptions,
    selectedCategory,
    allTagIds,
    isAllCategory,
    hasActiveFilters,
    selectedCount,
    listQuery,
    // actions
    loadCategories,
    loadTags,
    selectCategory,
    resetFilters,
    toggleTag,
    toggleSelection,
    setSelection,
    clearSelection,
    isSelected,
    syncPageSelection,
    setViewMode,
    restoreViewMode,
    refreshCounts,
    findCategory,
    defaultCategoryForPlatform,
  }
})
