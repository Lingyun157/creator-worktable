/**
 * 创作工具表单内部通用契约
 *
 * 每个工具表单（ConvertForm / TrimForm / …）自身是一个独立弹窗，
 * props/emits 统一遵循本文件定义，由 ToolFormDialog 调度。
 */
import type { FormItemRule } from 'element-plus'

/** 所有工具表单共用的 props */
export interface ToolFormProps {
  /** 弹窗可见性（v-model） */
  modelValue: boolean
  /** 弹窗标题，默认取工具名 */
  title?: string
}

/** 表单提交成功后的回执，由 ToolsView 统一处理（订阅任务、提示、跳转） */
export interface ToolFormSubmit {
  /** 本次提交产生的任务 ID */
  taskIds: string[]
  /** 成功提示文案，如「已创建 2 个任务」 */
  message: string
}

/** 素材多选/单选校验规则：至少要选 1 个，且不超过上限 */
export function materialIdsRule(min: number, max: number): FormItemRule {
  return {
    validator: (_rule, value, callback) => {
      const ids = Array.isArray(value) ? (value as number[]) : []
      if (ids.length < min) {
        callback(new Error(min > 1 ? `请至少选择 ${min} 个素材` : '请先选择素材'))
        return
      }
      if (ids.length > max) {
        callback(new Error(`最多选择 ${max} 个素材`))
        return
      }
      callback()
    },
    trigger: 'change',
  }
}

/** 输出目录提示文案 */
export function outputDirPlaceholder(dir: string): string {
  return dir ? `默认：${dir}` : '默认使用「设置 → 工具输出目录」'
}
