<script setup lang="ts">
/**
 * 下载默认值 + 命名模板 + 素材库默认项（API.md 附录 download.* / library.*）
 */
import { computed, onMounted, ref } from 'vue'
import { categoryApi } from '@/api'
import type { AppSettings, Category, MediaType, QualityCode } from '@/types'
import { MEDIA_TYPE_LABELS, QUALITY_LABELS } from '@/types'
import NamingTemplateInput from '@/components/NamingTemplateInput.vue'
import SettingsSection from './SettingsSection.vue'
import SettingField from './SettingField.vue'
import CookieFields from './CookieFields.vue'
import type { CookieField } from './cookie-types'

const props = defineProps<{
  model: AppSettings
  disabled?: boolean
}>()

const qualityOptions = Object.entries(QUALITY_LABELS).map(([value, label]) => ({
  value: value as QualityCode,
  label,
}))

const mediaTypeOptions = Object.entries(MEDIA_TYPE_LABELS).map(([value, label]) => ({
  value: value as MediaType,
  label,
}))

/** 可空字符串项：空串写回 null（与后端默认值语义一致） */
function nullable(key: 'download.user_agent' | 'download.cookie_bilibili' | 'download.cookie_douyin') {
  return computed<string>({
    get: () => (props.model[key] as string | null) ?? '',
    set: (v: string) => {
      props.model[key] = v.trim() === '' ? null : v
    },
  })
}

const userAgent = nullable('download.user_agent')
const cookieBilibili = nullable('download.cookie_bilibili')
const cookieDouyin = nullable('download.cookie_douyin')

/* ---------------- 结构化 Cookie 字段 ---------------- */

const biliCookieFields: CookieField[] = [
  { key: 'SESSDATA', label: 'SESSDATA', required: true, hint: '登录态核心，必填' },
  { key: 'bili_jct', label: 'bili_jct', hint: 'CSRF 令牌，建议填写' },
  { key: 'DedeUserID', label: 'DedeUserID', hint: '用户 ID，建议填写' },
  { key: 'buvid3', label: 'buvid3', hint: '设备标识，可降低风控概率' },
]

const douyinCookieFields: CookieField[] = [
  { key: 'sessionid', label: 'sessionid', required: true, hint: '登录态核心，必填' },
  { key: 'ttwid', label: 'ttwid', hint: '设备标识，建议填写' },
  { key: 'msToken', label: 'msToken', hint: '风控令牌，建议填写' },
  { key: 'tt_webid', label: 'tt_webid', hint: '网页端标识，可选' },
]

const biliCookieGuide =
  '获取方式：浏览器登录 bilibili.com → F12 打开开发者工具 → Application → Cookies → 找到对应字段复制其 Value 填到上方即可；也可点「直接粘贴整段 Cookie」自动拆分。'
const douyinCookieGuide =
  '获取方式：浏览器登录 douyin.com → F12 打开开发者工具 → Application → Cookies → 找到对应字段复制其 Value 填到上方即可；也可点「直接粘贴整段 Cookie」自动拆分。'

/* ---------------- 默认分类 ---------------- */

const categories = ref<Array<{ id: number; name: string }>>([])
const categoryFailed = ref(false)

function collect(list: Category[], depth = 0, out: Array<{ id: number; name: string }> = []) {
  for (const item of list) {
    out.push({ id: item.id, name: `${'　'.repeat(depth)}${item.name}` })
    if (item.children?.length) collect(item.children, depth + 1, out)
  }
  return out
}

onMounted(async () => {
  try {
    const res = await categoryApi.list(false, false)
    categories.value = collect(res.items ?? [])
  } catch {
    categoryFailed.value = true
  }
})
</script>

<template>
  <SettingsSection
    id="download"
    title="下载默认值"
    description="新建下载任务时的默认清晰度、并发与命名规则，可在提交任务时单独覆盖。"
  >
    <SettingField label="默认清晰度" hint="提交了平台不支持的档位时，服务端会自动降级到最接近的可用档位。">
      <el-select v-model="model['download.default_quality']" :disabled="disabled" class="ctrl-md">
        <el-option
          v-for="item in qualityOptions"
          :key="item.value"
          :label="item.label"
          :value="item.value"
        />
      </el-select>
    </SettingField>

    <SettingField label="默认素材类型">
      <el-select v-model="model['download.default_media_type']" :disabled="disabled" class="ctrl-md">
        <el-option
          v-for="item in mediaTypeOptions"
          :key="item.value"
          :label="item.label"
          :value="item.value"
        />
      </el-select>
    </SettingField>

    <SettingField label="最大并发下载数" hint="范围 1~10，数值过大易触发平台限流。">
      <el-input-number
        v-model="model['download.max_concurrent']"
        :min="1"
        :max="10"
        :disabled="disabled"
      />
    </SettingField>

    <SettingField label="失败重试次数" hint="范围 0~5，仅对可重试的下载错误生效。">
      <el-input-number
        v-model="model['download.retry_times']"
        :min="0"
        :max="5"
        :disabled="disabled"
      />
    </SettingField>

    <SettingField label="重试间隔（秒）">
      <el-input-number
        v-model="model['download.retry_delay']"
        :min="0"
        :max="120"
        :disabled="disabled"
      />
    </SettingField>

    <SettingField label="请求超时（秒）" hint="单次 HTTP 请求的超时时间，弱网环境可适当调大。">
      <el-input-number
        v-model="model['download.timeout']"
        :min="5"
        :max="600"
        :disabled="disabled"
      />
    </SettingField>

    <SettingField
      label="文件命名模板"
      hint="可用占位符见下方快捷按钮；非法字符会自动替换为下划线，超长文件名会从 {title} 截断。"
    >
      <NamingTemplateInput v-model="model['download.naming_template']" :disabled="disabled" />
    </SettingField>

    <SettingField label="下载后自动入库" hint="任务成功后自动写入素材库，关闭则仅落盘不登记。">
      <el-switch v-model="model['download.auto_add_to_library']" :disabled="disabled" />
    </SettingField>

    <SettingField
      label="优先无水印直链"
      hint="仅对提供独立无水印地址的平台有效（目前是抖音）。B站 的 UP 主水印由投稿时烧录进画面像素，服务端只有一份文件，任何解析方式都拿不到干净版本，此开关对它不起作用。"
    >
      <el-switch v-model="model['download.remove_watermark']" :disabled="disabled" />
    </SettingField>

    <SettingField label="自定义 UA" hint="留空表示使用内置默认 User-Agent。">
      <el-input
        v-model="userAgent"
        :disabled="disabled"
        placeholder="留空使用内置默认 UA"
        clearable
      />
    </SettingField>

    <SettingField label="B站 Cookie" hint="逐项填写即可，无需手动拼整段；用于拉取 1080P60 / 4K 等高清晰度资源。注意：画面上的 UP 主水印与 Cookie 无关，填了也不会消失。">
      <CookieFields
        v-model="cookieBilibili"
        :fields="biliCookieFields"
        :disabled="disabled"
        :guide="biliCookieGuide"
      />
      <p class="privacy-tip">
        <span>Cookie 仅本地保存，不会上传到任何服务器；请勿分享给他人。</span>
      </p>
    </SettingField>

    <SettingField label="抖音 Cookie" hint="逐项填写即可，无需手动拼整段；用于解析需要登录的内容。">
      <CookieFields
        v-model="cookieDouyin"
        :fields="douyinCookieFields"
        :disabled="disabled"
        :guide="douyinCookieGuide"
      />
      <p class="privacy-tip">
        <span>Cookie 仅本地保存，不会上传到任何服务器；请勿分享给他人。</span>
      </p>
    </SettingField>

    <SettingField label="素材库默认分类" hint="本地导入 / 下载入库时未指定分类则使用该分类。">
      <el-select
        v-if="!categoryFailed"
        v-model="model['library.default_category_id']"
        :disabled="disabled"
        filterable
        placeholder="选择默认分类"
        class="ctrl-md"
      >
        <el-option
          v-for="item in categories"
          :key="item.id"
          :label="item.name"
          :value="item.id"
        />
      </el-select>
      <el-input-number
        v-else
        v-model="model['library.default_category_id']"
        :min="0"
        :disabled="disabled"
      />
      <p v-if="categoryFailed" class="ctrl-hint">分类列表加载失败，可直接填写分类 ID。</p>
    </SettingField>

    <SettingField label="启动时校验素材" hint="启动后扫描素材库，标记文件丢失或损坏的记录。">
      <el-switch v-model="model['library.auto_scan_on_start']" :disabled="disabled" />
    </SettingField>
  </SettingsSection>
</template>

<style scoped>
.ctrl-md {
  width: 260px;
  max-width: 100%;
}

.ctrl-hint {
  font-size: 12px;
  color: var(--accent-amber);
}

.privacy-tip {
  display: flex;
  align-items: center;
  gap: 5px;
  font-size: 12px;
  color: var(--text-muted);
}
</style>
