<script setup lang="ts">
/**
 * 素材信息编辑弹窗：标题 / 作者 / 分类 / 标签 / 备注（PATCH /materials/{id}）
 */
import { computed, ref, watch } from 'vue'
import { materialApi } from '@/api'
import { notifySuccess } from '@/api/http'
import { useLibraryStore } from '@/stores'
import TagSelect from './TagSelect.vue'
import type { Material } from '@/types'

const props = defineProps<{
  modelValue: boolean
  material: Material | null
}>()

const emit = defineEmits<{
  (e: 'update:modelValue', value: boolean): void
  (e: 'saved', material: Material): void
}>()

const libraryStore = useLibraryStore()

const visible = computed({
  get: () => props.modelValue,
  set: (v: boolean) => emit('update:modelValue', v),
})

const formRef = ref()
const saving = ref(false)
const form = ref({
  title: '',
  author: '',
  category_id: null as number | null,
  tags: [] as string[],
  notes: '',
})

const rules = {
  title: [
    { required: true, message: '请输入素材标题', trigger: 'blur' },
    { min: 1, max: 200, message: '标题长度需在 1~200 字符之间', trigger: 'blur' },
  ],
  author: [{ max: 100, message: '作者长度不超过 100 字符', trigger: 'blur' }],
  notes: [{ max: 2000, message: '备注长度不超过 2000 字符', trigger: 'blur' }],
}

/** 素材变更时回填表单 */
watch(
  () => [props.modelValue, props.material?.id] as const,
  ([open]) => {
    if (open && props.material) {
      form.value = {
        title: props.material.title ?? '',
        author: props.material.author ?? '',
        category_id: props.material.category_id ?? null,
        tags: (props.material.tags ?? []).map((t) => t.name),
        notes: props.material.notes ?? '',
      }
      formRef.value?.clearValidate?.()
    }
  },
  { immediate: true },
)

/** 下拉选项去掉虚拟根 */
const categoryOptions = computed(() => libraryStore.categoryOptions)

async function submit() {
  if (!props.material) return
  try {
    await formRef.value?.validate()
  } catch {
    return
  }
  saving.value = true
  try {
    const updated = await materialApi.update(props.material.id, {
      title: form.value.title.trim(),
      author: form.value.author.trim() || undefined,
      category_id: form.value.category_id,
      tags: form.value.tags,
      notes: form.value.notes,
    })
    notifySuccess('素材信息已更新')
    emit('saved', updated)
    visible.value = false
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <el-dialog v-model="visible" title="编辑素材信息" width="560px" align-center destroy-on-close>
    <el-form ref="formRef" :model="form" :rules="rules" label-width="76px" label-position="top">
      <el-form-item label="标题" prop="title">
        <el-input v-model="form.title" maxlength="200" show-word-limit placeholder="素材标题" />
      </el-form-item>

      <el-form-item label="作者" prop="author">
        <el-input v-model="form.author" maxlength="100" placeholder="作者名" />
      </el-form-item>

      <el-form-item label="所属分类">
        <el-select
          v-model="form.category_id"
          clearable
          filterable
          placeholder="未分类（移出分类请留空）"
          style="width: 100%"
        >
          <el-option
            v-for="opt in categoryOptions"
            :key="opt.value"
            :label="opt.label"
            :value="opt.value"
          />
        </el-select>
      </el-form-item>

      <el-form-item label="标签">
        <TagSelect v-model="form.tags" placeholder="选择或输入标签，回车新建" />
      </el-form-item>

      <el-form-item label="备注" prop="notes">
        <el-input
          v-model="form.notes"
          type="textarea"
          :rows="4"
          maxlength="2000"
          show-word-limit
          placeholder="记录素材用途、适用场景，例如「用于第 3 期科普混剪开场」"
        />
      </el-form-item>
    </el-form>

    <template #footer>
      <el-button @click="visible = false">取消</el-button>
      <el-button type="primary" :loading="saving" @click="submit">保存</el-button>
    </template>
  </el-dialog>
</template>
