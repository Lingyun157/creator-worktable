<script setup lang="ts">
/**
 * 背景音乐播放器（顶栏右上角常驻）
 *
 * 「不占视觉空间」的做法：收起时只有一个 38px 的角色图标按钮，混在顶栏右侧的操作区里，
 * 播放时才亮起一圈进度环；点开才浮出一张 272px 的迷你歌单卡，盖在内容之上而不是挤占布局。
 * 图标默认取 `art/bgm-aemeath.webp`（由 tools/prepare-bgm-icon.py 从 素材/ 生成），
 * 自定义皮肤下换成用户上传的 bgm-icon，原生简洁预设则退回通用耳机图标；
 * 面板里会再放大一份，让收起态看不清的翼状装饰完整呈现。
 *
 * 歌曲来源是磁盘目录 `音乐/`（后端实时扫盘，见 api/v1/music.py），
 * 用户往里丢文件、点面板右上角刷新即可看到，不需要导入流程、也没有数据库。
 *
 * 三个约束：
 * 1. 默认开启：进页面就播。浏览器禁止无手势自动播放，play() 会抛 NotAllowedError，
 *    所以拦下时挂一个一次性监听，用户第一次点/按任意处就接上 —— 观感等价于自动播放，
 *    并用图标外圈的呼吸光提示「点一下就会响」；
 * 2. 曲目索引 / 音量 / 循环模式写 localStorage，刷新页面不跳歌；
 * 3. 所有颜色走 theme.css 令牌；样式写在 MusicPlayer.css（不加 scoped —— scoped 会生成
 *    [data-v-x] 把特异性抬高一档，反而压过皮肤里同类的 .bgm-* 规则，之前吃过这个亏）。
 */
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import {
  ArrowLeft,
  ArrowRight,
  Close,
  Headset,
  RefreshRight,
  VideoPause,
  VideoPlay,
} from '@element-plus/icons-vue'
import { musicApi } from '@/api'
import { useSkin, skinAssetUrl } from '@/skins'
import type { MusicTrack } from '@/types/music'

const STORE_KEY = 'wt-bgm'

/** 原生简洁预设用通用耳机图标；爱弥斯 / 自定义预设用角色图（可 DIY 替换） */
const { skin } = useSkin()
const portraitSrc = computed(() => skinAssetUrl('bgm-icon'))

type LoopMode = 'list' | 'one'

const open = ref(false)
const loading = ref(false)
const playing = ref(false)
/** 自动播放被浏览器策略拦下了，正等用户第一次交互 */
const awaitingGesture = ref(false)
const tracks = ref<MusicTrack[]>([])
const index = ref(0)
const currentTime = ref(0)
const duration = ref(0)
const volume = ref(0.55)
const mode = ref<LoopMode>('list')
const dir = ref('')
const audioRef = ref<HTMLAudioElement | null>(null)
const rootRef = ref<HTMLElement | null>(null)

const current = computed<MusicTrack | null>(() => tracks.value[index.value] ?? null)
const volumePct = computed(() => Math.round(volume.value * 100))

const progressPct = computed(() =>
  duration.value > 0 ? Math.min(100, (currentTime.value / duration.value) * 100) : 0,
)

function fmt(sec: number): string {
  if (!Number.isFinite(sec) || sec <= 0) return '0:00'
  const m = Math.floor(sec / 60)
  const s = Math.floor(sec % 60)
  return `${m}:${String(s).padStart(2, '0')}`
}

/* ---------------- 持久化 ---------------- */

function restore(): void {
  try {
    const raw = localStorage.getItem(STORE_KEY)
    if (!raw) return
    const saved = JSON.parse(raw) as { id?: string; volume?: number; mode?: LoopMode }
    if (typeof saved.volume === 'number') volume.value = Math.min(1, Math.max(0, saved.volume))
    if (saved.mode === 'one' || saved.mode === 'list') mode.value = saved.mode
    // 用 id（相对路径）而不是下标：用户删掉排在前面的歌时也不会跳到别的曲目
    if (saved.id) {
      const hit = tracks.value.findIndex((t) => t.id === saved.id)
      if (hit >= 0) index.value = hit
    }
  } catch {
    /* 存储损坏就当没存过，不值得打断播放器 */
  }
}

function persist(): void {
  try {
    localStorage.setItem(
      STORE_KEY,
      JSON.stringify({ id: current.value?.id, volume: volume.value, mode: mode.value }),
    )
  } catch {
    /* 隐私模式下 setItem 会抛配额异常，忽略 */
  }
}

/* ---------------- 歌单 ---------------- */

async function loadPlaylist(keepCurrent = true): Promise<void> {
  loading.value = true
  const keepId = keepCurrent ? current.value?.id : undefined
  try {
    const data = await musicApi.playlist()
    tracks.value = data.tracks ?? []
    dir.value = data.dir ?? ''
    const hit = keepId ? tracks.value.findIndex((t) => t.id === keepId) : -1
    index.value = hit >= 0 ? hit : Math.min(index.value, Math.max(0, tracks.value.length - 1))
    if (keepId && hit < 0) {
      // 当前这首被移走了：停掉播放，避免 audio 继续指向已删除的地址
      stop()
    }
  } catch {
    tracks.value = []
  } finally {
    loading.value = false
  }
}

/**
 * 默认开启的“起播闸门”：只放行一次。
 *
 * 之所以不放进歌单加载里：首次进页面要等 restore() 把音量/曲目恢复完再播，
 * 否则会先用默认音量、从第一首响一下再跳走。之后再有人调它（刷新歌单、
 * 往里丢新歌）也因为已放行而直接返回，不会把用户主动按下的暂停顶掉。
 */
let autoStarted = false

function autoStartIfReady(): void {
  if (autoStarted || !tracks.value.length) return
  autoStarted = true
  syncSource()
  void play()
}

function refresh(): void {
  void loadPlaylist(true).then(autoStartIfReady)
}

/* ---------------- 播放控制 ---------------- */

function syncSource(): void {
  const el = audioRef.value
  const track = current.value
  if (!el) return
  el.volume = volume.value
  if (!track) {
    el.removeAttribute('src')
    return
  }
  // 只在源真的变了时才重设，否则每次 timeupdate 都会把播放位置重置
  const target = new URL(track.url, window.location.origin).href
  if (el.src !== target) {
    el.src = target
    currentTime.value = 0
    duration.value = 0
  }
}

async function play(): Promise<void> {
  const el = audioRef.value
  if (!el || !current.value) return
  try {
    await el.play()
    playing.value = true
    disarmGesture()
  } catch (err) {
    playing.value = false
    // 只有「缺少用户手势」这一种才值得挂监听。换源失败、解码失败之类再挂也没用，
    // 反而会让用户点任何地方都白跑一次 play()。
    if ((err as { name?: string })?.name === 'NotAllowedError') armGesture()
  }
}

/**
 * 被浏览器拦下后，等用户第一次点页面/按键时接上播放。
 *
 * 用捕获阶段监听：React 也好 Vue 也好，页面上的 stopPropagation 拦不住，
 * 免得某个组件的点击处理把这次机会吃掉。
 */
let gestureHandler: ((event: Event) => void) | null = null

function armGesture(): void {
  if (gestureHandler) return
  awaitingGesture.value = true
  gestureHandler = (event: Event) => {
    // 点的是播放器自己的控件：各按钮有自己的 handler，这里让位，别抢
    if (rootRef.value?.contains(event.target as Node)) {
      disarmGesture()
      return
    }
    disarmGesture()
    void play()
  }
  document.addEventListener('pointerdown', gestureHandler, true)
  document.addEventListener('keydown', gestureHandler, true)
}

function disarmGesture(): void {
  if (!gestureHandler) return
  document.removeEventListener('pointerdown', gestureHandler, true)
  document.removeEventListener('keydown', gestureHandler, true)
  gestureHandler = null
  awaitingGesture.value = false
}

function stop(): void {
  const el = audioRef.value
  if (!el) return
  el.pause()
  el.removeAttribute('src')
  playing.value = false
  currentTime.value = 0
  duration.value = 0
}

function toggle(): void {
  if (!current.value) {
    void loadPlaylist(false)
    return
  }
  if (playing.value) {
    audioRef.value?.pause()
    playing.value = false
  } else {
    void play()
  }
}

function playAt(i: number): void {
  index.value = i
  syncSource()
  void play()
  persist()
}

function next(auto = false): void {
  if (!tracks.value.length) return
  if (auto && mode.value === 'one') {
    audioRef.value?.play()
    return
  }
  const last = tracks.value.length - 1
  index.value = index.value >= last ? 0 : index.value + 1
  syncSource()
  if (playing.value || auto) void play()
  persist()
}

function prev(): void {
  if (!tracks.value.length) return
  // 播过 3 秒以上先回到本曲开头，符合常见播放器手感
  if (currentTime.value > 3) {
    audioRef.value!.currentTime = 0
    return
  }
  index.value = index.value <= 0 ? tracks.value.length - 1 : index.value - 1
  syncSource()
  if (playing.value) void play()
  persist()
}

function cycleMode(): void {
  mode.value = mode.value === 'list' ? 'one' : 'list'
  persist()
}

function seek(event: MouseEvent): void {
  const el = audioRef.value
  if (!el || !duration.value) return
  const box = (event.currentTarget as HTMLElement).getBoundingClientRect()
  const ratio = Math.min(1, Math.max(0, (event.clientX - box.left) / box.width))
  el.currentTime = ratio * duration.value
  currentTime.value = el.currentTime
}

function onVolume(event: Event): void {
  volume.value = Number((event.target as HTMLInputElement).value) / 100
  if (audioRef.value) audioRef.value.volume = volume.value
  persist()
}

/* ---------------- 事件 ---------------- */

function onTime(): void {
  const el = audioRef.value
  if (el) currentTime.value = el.currentTime
}

function onMeta(): void {
  const el = audioRef.value
  if (el) duration.value = el.duration || 0
}

function togglePanel(): void {
  open.value = !open.value
  // 每次打开都重扫一次盘，用户刚丢进 音乐/ 的文件立刻可见
  if (open.value) refresh()
}

function onClickOutside(event: MouseEvent): void {
  if (!open.value || !rootRef.value) return
  if (!rootRef.value.contains(event.target as Node)) open.value = false
}

function onKey(event: KeyboardEvent): void {
  if (event.key === 'Escape') open.value = false
}

watch(current, () => syncSource())

onMounted(async () => {
  await loadPlaylist(false)
  restore()
  syncSource()
  // 默认开启：进页面直接起播。被浏览器拦下时 play() 内部会转成「等首次交互」
  autoStartIfReady()
  document.addEventListener('click', onClickOutside)
  document.addEventListener('keydown', onKey)
})

onBeforeUnmount(() => {
  disarmGesture()
  document.removeEventListener('click', onClickOutside)
  document.removeEventListener('keydown', onKey)
  audioRef.value?.pause()
})
</script>

<template>
  <div
    ref="rootRef"
    class="bgm"
    :class="{ 'is-open': open, 'is-playing': playing, 'is-waiting': awaitingGesture }"
  >
    <button
      class="bgm__trigger wt-press"
      type="button"
      :aria-expanded="open"
      :title="
        awaitingGesture && current
          ? `已就绪：点击页面任意处开始播放 · ${current.title}`
          : current
            ? `背景音乐：${current.title} — ${current.artist}`
            : '背景音乐'
      "
      @click="togglePanel"
    >
      <span class="bgm__ring" :style="{ '--p': progressPct }" aria-hidden="true" />
      <!-- 角色像素图标：进度环留在外圈，图标本身不跟着转（Q 版脸转起来会晕）。
           原生简洁预设换成通用耳机图标；自定义预设优先用用户上传的 bgm-icon。 -->
      <img
        v-if="skin !== 'native'"
        class="bgm__portrait"
        :src="portraitSrc"
        alt=""
        aria-hidden="true"
      />
      <el-icon v-else class="bgm__native-icon" :size="20"><Headset /></el-icon>
    </button>

    <transition name="bgm-pop">
      <div v-if="open" class="bgm__panel" role="dialog" aria-label="背景音乐播放器">
        <header class="bgm__head">
          <span class="bgm__eyebrow">BGM</span>
          <span class="bgm__scale" aria-hidden="true" />
          <button class="bgm__iconbtn" type="button" title="重新扫描歌单" @click="refresh">
            <el-icon :size="12"><RefreshRight /></el-icon>
          </button>
          <button class="bgm__iconbtn" type="button" title="收起" @click="open = false">
            <el-icon :size="12"><Close /></el-icon>
          </button>
        </header>

        <div class="bgm__now">
          <!-- 收起态只有 36px，两侧翼状装饰看不清；面板里放大一份完整设计 -->
          <img
            v-if="skin !== 'native'"
            class="bgm__portrait-lg"
            :src="portraitSrc"
            alt=""
            aria-hidden="true"
          />
          <el-icon v-else class="bgm__native-icon bgm__native-icon--lg" :size="20">
            <Headset />
          </el-icon>
          <span class="bgm__now-text">
            <span class="bgm__title">{{ current?.title ?? '尚无曲目' }}</span>
            <span class="bgm__artist">{{ current?.artist ?? '' }}</span>
          </span>
        </div>

        <div class="bgm__bar" @click="seek">
          <span class="bgm__bar-fill" :style="{ width: `${progressPct}%` }" />
        </div>
        <div class="bgm__time">
          <span>{{ fmt(currentTime) }}</span>
          <span>{{ fmt(duration) }}</span>
        </div>

        <div class="bgm__ctrl">
          <button class="bgm__iconbtn bgm__iconbtn--nav" type="button" title="上一首" @click="prev">
            <el-icon :size="14"><ArrowLeft /></el-icon>
          </button>
          <button
            class="bgm__main"
            type="button"
            :title="playing ? '暂停' : '播放'"
            @click="toggle"
          >
            <el-icon :size="16">
              <VideoPause v-if="playing" />
              <VideoPlay v-else />
            </el-icon>
          </button>
          <button class="bgm__iconbtn bgm__iconbtn--nav" type="button" title="下一首" @click="next()">
            <el-icon :size="14"><ArrowRight /></el-icon>
          </button>
          <button
            class="bgm__iconbtn bgm__mode"
            type="button"
            :class="{ 'is-one': mode === 'one' }"
            :title="mode === 'one' ? '单曲循环（点击切换为列表循环）' : '列表循环（点击切换为单曲循环）'"
            @click="cycleMode"
          >
            <span class="bgm__label">{{ mode === 'one' ? '1' : 'ALL' }}</span>
          </button>
        </div>

        <div class="bgm__vol">
          <span class="bgm__label bgm__label--vol">VOL</span>
          <input
            class="bgm__range"
            type="range"
            min="0"
            max="100"
            step="1"
            :value="volumePct"
            aria-label="音量"
            @input="onVolume"
          />
        </div>

        <ul v-if="tracks.length" class="bgm__list wt-scroll">
          <li
            v-for="(track, i) in tracks"
            :key="track.id"
            class="bgm__item"
            :class="{ 'is-active': i === index }"
            @click="playAt(i)"
          >
            <span class="bgm__no">{{ String(i + 1).padStart(2, '0') }}</span>
            <span class="bgm__item-title">{{ track.title }}</span>
            <span class="bgm__item-artist">{{ track.artist }}</span>
          </li>
        </ul>

        <p v-else class="bgm__empty">
          <template v-if="loading">正在读取歌单…</template>
          <template v-else>
            把音频文件放进<br />
            <code>{{ dir || '音乐/' }}</code><br />
            再点右上角刷新
          </template>
        </p>
      </div>
    </transition>

    <audio
      ref="audioRef"
      preload="metadata"
      @timeupdate="onTime"
      @loadedmetadata="onMeta"
      @durationchange="onMeta"
      @ended="next(true)"
      @play="playing = true"
      @pause="playing = false"
    />
  </div>
</template>

<style src="./MusicPlayer.css"></style>
