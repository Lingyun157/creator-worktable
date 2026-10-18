<script setup lang="ts">
/** 404 页面：路由未匹配时的兜底，避免白屏 */
import { useRouter } from 'vue-router'
import EmptyState from '@/components/EmptyState.vue'

const router = useRouter()
</script>

<template>
  <div class="not-found">
    <EmptyState
      size="large"
      icon="Compass"
      title="页面不存在"
      description="你访问的页面可能已被移动或删除，请从左侧导航重新进入。"
    >
      <el-button type="primary" @click="router.push('/')">返回首页</el-button>
      <el-button @click="router.push('/materials')">前往素材库</el-button>
    </EmptyState>
  </div>
</template>

<style scoped>
.not-found {
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: calc(100vh - 200px);
}
</style>
