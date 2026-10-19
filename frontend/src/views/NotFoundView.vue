<script setup lang="ts">
/** 404 页面：路由未匹配时的兜底，避免白屏 */
import { useRouter } from 'vue-router'

const router = useRouter()
</script>

<template>
  <div class="not-found">
    <div class="not-found__code">404</div>
    <h1 class="not-found__title">这个页面去了别处</h1>
    <p class="not-found__desc">
      你访问的页面可能已被移动或删除。回到首页重新开始，或者去素材库看看已有的收藏。
    </p>
    <div class="not-found__actions">
      <el-button type="primary" size="large" @click="router.push('/')">返回首页</el-button>
      <el-button size="large" @click="router.push('/materials')">前往素材库</el-button>
    </div>
  </div>
</template>

<style scoped>
.not-found {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  justify-content: center;
  min-height: calc(100vh - var(--dock-inset) - var(--dock-height) - 160px);
  padding: var(--sp-8) 0;
}

.not-found__code {
  font-size: clamp(96px, 18vw, 168px);
  font-weight: 800;
  letter-spacing: -0.05em;
  line-height: 1;
  background: var(--brand-gradient);
  background-size: 220% 220%;
  -webkit-background-clip: text;
  background-clip: text;
  -webkit-text-fill-color: transparent;
  user-select: none;
  animation: wt-gradient-pan 6s var(--ease-in-out) infinite alternate,
    wt-rise 0.9s var(--ease-out-expo) 0.05s backwards;
}

.not-found__title {
  margin-top: var(--sp-5);
  font-size: var(--display-2);
  font-weight: 700;
  letter-spacing: -0.03em;
  color: var(--text-primary);
  animation: wt-rise 0.8s var(--ease-out-expo) 0.18s backwards;
}

.not-found__desc {
  max-width: 480px;
  margin-top: var(--sp-3);
  font-size: 14.5px;
  line-height: 1.7;
  color: var(--text-secondary);
  animation: wt-rise 0.8s var(--ease-out-expo) 0.26s backwards;
}

.not-found__actions {
  display: flex;
  gap: var(--sp-3);
  flex-wrap: wrap;
  margin-top: var(--sp-6);
  animation: wt-rise 0.7s var(--ease-out-expo) 0.34s backwards;
}
</style>
