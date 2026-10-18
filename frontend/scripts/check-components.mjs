/**
 * 静态检查：模板里用到的 Element Plus 组件 / 图标是否真实存在。
 *
 * 背景：`<el-textarea>` 这类「看起来像但不存在」的标签，Vue 会把它们当成
 * 未知自定义元素渲染 —— 不报编译错误、tsc 也查不出来，但运行时就是个死标签
 * （输入框无法输入、粘贴无反应）。这个脚本用来一次性揪出全部同类问题。
 *
 * 用法：node scripts/check-components.mjs
 * 退出码 0 表示无未知组件。
 */
import { readdirSync, readFileSync, statSync } from 'node:fs'
import { join, relative } from 'node:path'
import { fileURLToPath } from 'node:url'
import { dirname } from 'node:path'
import * as elementPlus from 'element-plus'
import * as icons from '@element-plus/icons-vue'

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..')
const SRC = join(ROOT, 'src')

/** PascalCase -> kebab-case（ElSubMenu -> el-sub-menu） */
function kebab(name) {
  return name
    .replace(/([a-z0-9])([A-Z])/g, '$1-$2')
    .replace(/([A-Z]+)([A-Z][a-z])/g, '$1-$2')
    .toLowerCase()
}

// Element Plus 组件名集合
const valid = new Set()
for (const key of Object.keys(elementPlus)) {
  if (/^El[A-Z]/.test(key)) valid.add(kebab(key))
}
// 官方别名 / 子组件（Element Plus 内部注册名，导出中不一定有）
for (const extra of [
  'el-sub-menu',
  'el-menu-item-group',
  'el-option-group',
  'el-tab-pane',
  'el-breadcrumb-item',
  'el-form-item',
  'el-table-column',
  'el-descriptions-item',
  'el-checkbox-group',
  'el-radio-group',
  'el-timeline-item',
  'el-carousel-item',
  'el-collapse-item',
  'el-dropdown-menu',
  'el-dropdown-item',
  'el-col',
  'el-row',
]) {
  valid.add(extra)
}

const iconNames = new Set(Object.keys(icons))

function walk(dir, out = []) {
  for (const entry of readdirSync(dir)) {
    const full = join(dir, entry)
    if (statSync(full).isDirectory()) walk(full, out)
    else if (entry.endsWith('.vue')) out.push(full)
  }
  return out
}

const unknownComponents = []
const unknownIcons = []
const files = walk(SRC)

for (const file of files) {
  const text = readFileSync(file, 'utf8')
  const lines = text.split('\n')
  const rel = relative(ROOT, file).replace(/\\/g, '/')

  lines.forEach((line, i) => {
    // 1) el-xxx 标签
    for (const m of line.matchAll(/<(el-[a-z0-9-]+)/g)) {
      const tag = m[1]
      // el-icon 等基础组件已包含在 valid 中；排除带命名空间的写法
      if (!valid.has(tag)) {
        unknownComponents.push({ file: rel, line: i + 1, tag, text: line.trim().slice(0, 90) })
      }
    }
    // 2) 模板里的 PascalCase 图标组件（<Download />）
    for (const m of line.matchAll(/<([A-Z][A-Za-z0-9]*)\s*\/?>/g)) {
      const name = m[1]
      // 本地自定义组件（如 Pages 下的）不在此列，仅当与图标集合的近似名都匹配不上时忽略
      if (iconNames.has(name)) continue
      // 只报告「看起来像图标但不在图标库」的：排除常见的本地组件与 HTML 标签
      const localLike = /View$|Panel$|Card$|Bar$|Dialog$|Drawer$|Tree$|Select$|Input$|Box$|Row$|Table$|Header$|State$|Button$|Tag$|Grid$|Chart$|Item$|List$|Cell$|Form$|Menu$/.test(name)
      if (!localLike) {
        unknownIcons.push({ file: rel, line: i + 1, name, text: line.trim().slice(0, 90) })
      }
    }
  })
}

console.log('='.repeat(66))
console.log('Element Plus 组件 / 图标 静态检查')
console.log('='.repeat(66))
console.log(`扫描 .vue 文件：${files.length} 个`)
console.log(`可用 el-* 组件：${valid.size} 个    可用图标：${iconNames.size} 个`)
console.log()

if (unknownComponents.length) {
  console.log(`[错误] 使用了不存在的 el-* 组件（${unknownComponents.length} 处）：`)
  for (const it of unknownComponents) {
    console.log(`  ${it.file}:${it.line}  <${it.tag}>`)
    console.log(`      ${it.text}`)
  }
} else {
  console.log('[通过] 未发现不存在的 el-* 组件 ✅')
}

if (unknownIcons.length) {
  console.log()
  console.log(`[提示] 模板中出现了图标库之外的 PascalCase 组件（${unknownIcons.length} 处，可能是本地组件，请人工确认）：`)
  const seen = new Set()
  for (const it of unknownIcons) {
    const key = `${it.file}:${it.name}`
    if (seen.has(key)) continue
    seen.add(key)
    console.log(`  ${it.file}:${it.line}  <${it.name}>`)
  }
}

console.log()
process.exit(unknownComponents.length ? 1 : 0)
