<script setup lang="ts">
/**
 * 免责声明弹窗（PRD 第八章约束 2 / API.md 5.4-5.5）
 * 未接受时启动强制弹窗，用户必须确认才能继续使用
 */
import { computed, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { useSettingStore } from '@/stores'

const settingStore = useSettingStore()
const loading = ref(false)
const agreed = ref(false)

const visible = computed({
  get: () => settingStore.disclaimerVisible && Boolean(settingStore.disclaimer),
  set: (v: boolean) => {
    // 未接受声明时不允许关闭
    if (!v && !settingStore.disclaimer?.accepted) return
    settingStore.disclaimerVisible = v
  },
})

const title = computed(() => settingStore.disclaimer?.title ?? '使用声明与版权提示')
const content = computed(
  () =>
    settingStore.disclaimer?.content ??
    '本工具仅面向个人创作者的素材整理与学习研究，请勿用于商用搬运或侵权二次创作。',
)

async function accept() {
  if (!agreed.value) {
    ElMessage({ message: '请先勾选「我已阅读并同意」', type: 'warning', duration: 2000 })
    return
  }
  loading.value = true
  try {
    await settingStore.acceptDisclaimer(settingStore.disclaimer?.version ?? '1.0')
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <el-dialog
    v-model="visible"
    :title="title"
    width="620px"
    align-center
    :close-on-click-modal="false"
    :close-on-press-escape="false"
    :show-close="Boolean(settingStore.disclaimer?.accepted)"
    class="disclaimer-dialog"
  >
    <div class="disclaimer">
      <div class="disclaimer__badge">
        <el-icon><WarningFilled /></el-icon>
        <span>首次使用请阅读并确认</span>
      </div>

      <div class="disclaimer__content wt-scroll">{{ content }}</div>

      <ul class="disclaimer__list">
        <li>素材版权归原作者所有，下载内容仅限个人学习与创作参考；</li>
        <li>禁止用于商用搬运、侵权二次创作或任何违反平台规则的用途；</li>
        <li>本工具纯本地运行，不上传你的素材、链接与创作数据。</li>
      </ul>

      <el-checkbox v-model="agreed" class="disclaimer__agree">
        我已阅读并同意上述声明
      </el-checkbox>
    </div>

    <template #footer>
      <el-button type="primary" :loading="loading" :disabled="!agreed" @click="accept">
        同意并继续
      </el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.disclaimer__badge {
  display: inline-flex;
  align-items: center;
  gap: var(--sp-2);
  padding: 6px 12px;
  border-radius: var(--r-full);
  background: var(--accent-amber-soft);
  color: var(--accent-amber);
  font-size: 12.5px;
  font-weight: 500;
}

.disclaimer__content {
  max-height: 260px;
  margin: var(--sp-4) 0;
  padding: var(--sp-4);
  border: 1px solid var(--border-light);
  border-radius: var(--r-md);
  background: var(--bg-surface-2);
  font-size: 13px;
  line-height: 1.85;
  color: var(--text-secondary);
  white-space: pre-wrap;
}

.disclaimer__list {
  display: flex;
  flex-direction: column;
  gap: var(--sp-2);
  font-size: 12.5px;
  color: var(--text-muted);
}
.disclaimer__list li {
  position: relative;
  padding-left: 16px;
}
.disclaimer__list li::before {
  content: '';
  position: absolute;
  left: 2px;
  top: 8px;
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: var(--brand-primary);
  opacity: 0.6;
}

.disclaimer__agree {
  margin-top: var(--sp-5);
  font-weight: 500;
}
</style>
