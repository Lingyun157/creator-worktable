/** 结构化 Cookie 输入的单个字段定义。 */
export interface CookieField {
  /** cookie 名，如 SESSDATA / sessionid */
  key: string
  /** 展示名 */
  label: string
  /** 字段说明 */
  hint?: string
  /** 是否必填（仅影响标记展示） */
  required?: boolean
  /** 输入框占位提示 */
  placeholder?: string
}
