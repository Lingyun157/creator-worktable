/** 版本号显示规范化：'1.0.0' → '1.0.0'，'v1.0.0' → '1.0.0' */
export function formatVersion(version: string | null | undefined): string {
  if (!version) return '1.0.0'
  return version.replace(/^v/i, '')
}
