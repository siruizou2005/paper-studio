import type {
  Chat, ChatSummary, CompileResult, LanguageProfile, ModelInfo, Preset, ProjectMeta,
  SkillDetail, SkillInfo, TreeResponse, VersionDiff, VersionInfo,
} from '../types'

const BASE = '/api'

// 部署到公网时后端要求共享 token 才能用 AI 功能；本地开发留空
const token = () => localStorage.getItem('ps.token') || ''

/** 有没有配 token —— 前端据此提前禁用 AI 相关入口（浏览不受影响）。 */
export const hasToken = () => !!token()

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const headers: Record<string, string> = { ...(init?.headers as Record<string, string>) }
  if (init?.body && !headers['content-type']) headers['content-type'] = 'application/json'
  const t = token()
  if (t) headers['x-access-token'] = t

  const r = await fetch(`${BASE}${path}`, { ...init, headers })
  if (!r.ok) {
    let detail = r.status === 401
      ? 'AI 功能需要访问令牌。请用带 ?token=… 的链接打开本站（令牌在 Devpost 测试说明里）。'
      : `${r.status} ${r.statusText}`
    try {
      const j = await r.json()
      if (j?.detail) detail = typeof j.detail === 'string' ? j.detail : JSON.stringify(j.detail)
    } catch { /* 非 JSON 错误体 */ }
    throw new Error(detail)
  }
  if (r.status === 204) return undefined as T
  const ct = r.headers.get('content-type') || ''
  return (ct.includes('json') ? r.json() : r.text()) as Promise<T>
}

const j = (body: unknown) => ({ body: JSON.stringify(body) })

// <a download> / <img src> 这类由浏览器直接发起的请求带不了自定义头，
// 只能把 token 放进查询参数（后端两种都认）
const withToken = (url: string) => {
  const t = token()
  if (!t) return url
  return url + (url.includes('?') ? '&' : '?') + 'token=' + encodeURIComponent(t)
}

export const api = {
  health: () => req<{ ok: boolean; version: string; model: string }>('/health'),

  // 项目
  listProjects: () => req<ProjectMeta[]>('/projects'),
  createProject: (name: string, preset?: string) =>
    req<ProjectMeta>('/projects', { method: 'POST', ...j({ name, preset }) }),
  importProject: (file: File, name?: string) =>
    req<ProjectMeta>(`/projects/import${name ? `?name=${encodeURIComponent(name)}` : ''}`,
      { method: 'POST', body: file, headers: { 'content-type': 'application/zip' } }),
  getProject: (id: string) => req<ProjectMeta>(`/projects/${id}`),
  updateProject: (id: string, patch: Record<string, unknown>) =>
    req<ProjectMeta>(`/projects/${id}`, { method: 'PATCH', ...j(patch) }),
  deleteProject: (id: string) => req<{ ok: boolean }>(`/projects/${id}`, { method: 'DELETE' }),
  exportZipUrl: (id: string) => withToken(`${BASE}/projects/${id}/export/zip`),

  // 文件
  tree: (id: string) => req<TreeResponse>(`/projects/${id}/tree`),
  upload: async (id: string, files: File[], dir = '') => {
    const fd = new FormData()
    for (const f of files) fd.append('files', f)
    if (dir) fd.append('dir', dir)
    return req<{ saved: { path: string; size: number }[] }>(
      `/projects/${id}/upload`, { method: 'POST', body: fd })
  },

  macros: (id: string) => req<{ macros: Record<string, string> }>(`/projects/${id}/macros`),
  readFile: (id: string, path: string) =>
    req<{ path: string; content: string }>(`/projects/${id}/file?path=${encodeURIComponent(path)}`),
  writeFile: (id: string, path: string, content: string) =>
    req<{ ok: boolean }>(`/projects/${id}/file`, { method: 'PUT', ...j({ path, content }) }),
  deleteFile: (id: string, path: string) =>
    req<{ ok: boolean }>(`/projects/${id}/file?path=${encodeURIComponent(path)}`, { method: 'DELETE' }),

  // 编译
  compile: (id: string, variant?: string) =>
    req<CompileResult>(`/projects/${id}/compile`, { method: 'POST', ...j({ variant }) }),
  compileAll: (id: string) =>
    req<{ compiles: { variant: string; ok: boolean; pdf: boolean }[] }>(
      `/projects/${id}/compile-all`, { method: 'POST' }),
  pdfUrl: (id: string, variant: string, bust: number) =>
    `${BASE}/projects/${id}/pdf?variant=${encodeURIComponent(variant)}&t=${bust}`,
  exportPdfUrl: (id: string, variant: string) =>
    withToken(`${BASE}/projects/${id}/export/pdf?variant=${encodeURIComponent(variant)}`),
  syncmap: (id: string, companion: string) =>
    req<{ anchors: { key: string; main: { page: number; y: number }; companion: { page: number; y: number } }[] }>(
      `/projects/${id}/syncmap?companion=${encodeURIComponent(companion)}`),
  synctex: (id: string, page: number, x: number, y: number, variant: string) =>
    req<{ file?: string; line?: number }>(`/projects/${id}/synctex`,
      { method: 'POST', ...j({ page, x, y, variant }) }),

  // 版本
  versions: (id: string) => req<VersionInfo[]>(`/projects/${id}/versions`),
  snapshot: (id: string, message: string) =>
    req<VersionInfo>(`/projects/${id}/versions`, { method: 'POST', ...j({ message }) }),
  restore: (id: string, vid: string) =>
    req<{ backup: VersionInfo; restored: VersionInfo }>(
      `/projects/${id}/versions/${vid}/restore`, { method: 'POST' }),
  versionFile: (id: string, vid: string, path: string) =>
    req<{ content: string }>(`/projects/${id}/versions/${vid}/file?path=${encodeURIComponent(path)}`),
  versionDiff: (id: string, vid: string) =>
    req<VersionDiff>(`/projects/${id}/versions/${vid}/diff`),

  // 对话
  listChats: (id: string) => req<ChatSummary[]>(`/projects/${id}/chats`),
  createChat: (id: string) => req<Chat>(`/projects/${id}/chats`, { method: 'POST' }),
  getChat: (id: string, cid: string) => req<Chat>(`/projects/${id}/chats/${cid}`),
  deleteChat: (id: string, cid: string) =>
    req<{ ok: boolean }>(`/projects/${id}/chats/${cid}`, { method: 'DELETE' }),
  sendMessage: (id: string, cid: string, body: Record<string, unknown>) =>
    req<{ ok: boolean }>(`/projects/${id}/chats/${cid}/message`, { method: 'POST', ...j(body) }),
  abort: (id: string, cid: string) =>
    req<{ ok: boolean }>(`/projects/${id}/chats/${cid}/abort`, { method: 'POST' }),
  approve: (aid: string, decision: 'allow' | 'deny' | 'allow_run') =>
    req<{ ok: boolean }>(`/approvals/${aid}`, { method: 'POST', ...j({ decision }) }),

  // 对照版
  translateInit: (id: string, lang: string) =>
    req<{ ok: boolean; lang: string }>(`/projects/${id}/translate-init`, { method: 'POST', ...j({ lang }) }),

  // 语言 / skill / 预设 / 设置
  languages: () => req<LanguageProfile[]>('/languages'),
  skills: (project?: string) =>
    req<SkillInfo[]>(`/skills${project ? `?project=${project}` : ''}`),
  skill: (name: string, project?: string) =>
    req<SkillDetail>(`/skills/${name}${project ? `?project=${project}` : ''}`),
  saveSkill: (name: string, body: Record<string, unknown>) =>
    req<{ ok: boolean; path: string; layer: string }>(`/skills/${name}`, { method: 'PUT', ...j(body) }),
  validateSkill: (body: Record<string, unknown>) =>
    req<{ ok: boolean; problems: string[]; skillMd: string }>('/skills/validate', { method: 'POST', ...j(body) }),
  copySkill: (name: string, body: Record<string, unknown>) =>
    req<{ ok: boolean; name: string }>(`/skills/${name}/copy`, { method: 'POST', ...j(body) }),
  deleteSkill: (name: string, layer: string, project?: string) =>
    req<{ ok: boolean }>(`/skills/${name}?layer=${layer}${project ? `&project=${project}` : ''}`,
      { method: 'DELETE' }),
  skillSources: () => req<{ wellKnown: { dir: string; candidates: SkillCandidate[] }[] }>('/skills/sources'),
  scanSkillDir: (dir: string) =>
    req<{ dir: string; candidates: SkillCandidate[] }>('/skills/scan', { method: 'POST', ...j({ dir }) }),
  importSkills: (paths: string[], layer: string, project?: string, force = false) =>
    req<{ imported: string[]; failed: { path: string; error: string }[] }>(
      '/skills/import', { method: 'POST', ...j({ paths, layer, project, force }) }),
  exportSkillUrl: (name: string, project?: string) =>
    withToken(`${BASE}/skills/${name}/export${project ? `?project=${project}` : ''}`),

  models: () => req<{ models: ModelInfo[]; efforts: string[] }>('/models'),
  presets: () => req<Preset[]>('/presets'),
  savePreset: (body: Record<string, unknown>) =>
    req<{ ok: boolean }>('/presets', { method: 'POST', ...j(body) }),
  deletePreset: (name: string) => req<{ ok: boolean }>(`/presets/${name}`, { method: 'DELETE' }),

  settings: () => req<Record<string, unknown>>('/settings'),
  saveSettings: (body: Record<string, unknown>) =>
    req<Record<string, unknown>>('/settings', { method: 'PUT', ...j(body) }),
}

export interface SkillCandidate {
  name: string
  description: string
  path: string
  instructionChars: number
  fileCount: number
  totalBytes: number
  problems: string[]
  needsNormalize: boolean
  importable: boolean
}
