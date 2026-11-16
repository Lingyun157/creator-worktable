/**
 * 全局导入状态：任意页面拖入文件都能唤起同一个「添加素材」抽屉。
 *
 * pendingFiles 保存浏览器 File 对象（不需要绝对路径），抽屉打开后由
 * FileDropZone 统一上传；importedTick 用于通知素材库等页面刷新。
 */
import { ref } from 'vue'
import { defineStore } from 'pinia'

export const useImportStore = defineStore('import', () => {
  const visible = ref(false)
  const pendingFiles = ref<File[]>([])
  const importedTick = ref(0)

  function open(files: File[] = []) {
    if (files.length) pendingFiles.value = files
    visible.value = true
  }

  function close() {
    visible.value = false
    pendingFiles.value = []
  }

  /** 取走并清空待上传文件，避免抽屉重复打开时重复导入 */
  function takePending(): File[] {
    const files = pendingFiles.value
    pendingFiles.value = []
    return files
  }

  function notifyImported() {
    importedTick.value += 1
  }

  return { visible, pendingFiles, importedTick, open, close, takePending, notifyImported }
})
