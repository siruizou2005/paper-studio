// 与后端 pydantic 模型对齐（后端对外一律 camelCase）

export type Mode = 'write' | 'ask'
export type SkillMode = 'off' | 'on_demand' | 'resident'
export type SkillSource = 'builtin' | 'user' | 'project'

export interface LanguageProfile {
  code: string
  name_native: string
  name_en: string
  label: string
  engine: 'pdflatex' | 'xelatex' | 'lualatex'
  preamble: string[]
  remove_packages: string[]
  rtl: boolean
  glyph_probe?: string
  fonts_hint?: string
  term_policy: string
}

export interface LanguageConfig {
  paper: string
  companions: string[]
  chat: string
}

export interface SkillConfig {
  resident: string[]
  onDemand: string[]
  byMode: Record<string, { resident: string[]; on_demand: string[] }>
}

export interface ModelConfig {
  id: string
  effort: 'low' | 'medium' | 'high' | null
}

export interface ProjectMeta {
  id: string
  name: string
  mainTex: string
  createdAt: string
  updatedAt: string
  versionSeq: number
  lastDigest: string | null
  languages: LanguageConfig
  skills: SkillConfig
  model: ModelConfig
  refDirs: string[]
  presetFrom: string | null
  ui: Record<string, unknown>
  shellPolicy: 'ask' | 'auto' | 'off'
}

export interface SkillMeta {
  domain?: string | null
  persona?: string | null
  translator?: string | null
  terms?: string | null
  guide?: string | null
  default_mode: SkillMode
  languages: string[]
}

export interface SkillInfo {
  name: string
  description: string
  source: SkillSource
  path: string
  meta: SkillMeta
  instructionChars: number
  approxTokens: number
  references: string[]
  assets: string[]
  scripts: string[]
  allowedTools?: string | null
  shadowed: SkillSource[]
  editable: boolean
  mode: SkillMode
}

export interface SkillDetail extends SkillInfo {
  frontmatter: Record<string, unknown>
  body: string
}

export interface Preset {
  name: string
  label: string
  description: string
  languages: LanguageConfig
  skills: SkillConfig
  model?: ModelConfig
  builtin: boolean
}

export interface TreeNode {
  type: 'dir' | 'file'
  name: string
  path: string
  size?: number
  children?: TreeNode[]
}

export interface TreeResponse {
  tree: TreeNode[]
  mainTex: string | null
  companions: { code: string; tex: string }[]
  zhTex: string | null
}

export interface CompileIssue {
  kind: 'error' | 'warning'
  message: string
  file?: string
  line?: number
}

export interface CompileResult {
  ok: boolean
  pdf: boolean
  variant: string
  texFile: string
  engine?: string
  issues: CompileIssue[]
  durationMs: number
  log: string
  version: VersionInfo | null
}

export interface VersionInfo {
  id: string
  seq: number
  message: string
  source: string
  chatId: string | null
  fileCount: number
  createdAt: string
}

export interface DiffHunkLine { t: ' ' | '+' | '-'; text: string }
export interface DiffHunk { start: number; lines: DiffHunkLine[] }
export interface DiffFile {
  file: string
  status: 'added' | 'deleted' | 'modified'
  binary: boolean
  added?: number | null
  removed?: number | null
  hunks?: DiffHunk[] | null
}
export interface VersionDiff { version: VersionInfo; prev: string | null; files: DiffFile[] }

// ---- 对话 ----

export interface ContextBlock {
  text: string
  source?: string
  loc?: { file: string; line: number; lineEnd?: number }
}

export type Block =
  | { type: 'text'; text: string }
  | { type: 'tool'; name: string; detail: string }
  | { type: 'event'; kind: string; text: string }
  | { type: 'permission'; tool: string; command: string; detail: string; state: string }

export interface ChatMessage {
  role: 'user' | 'assistant' | 'event'
  text?: string
  blocks?: Block[]
  context?: ContextBlock[]
  mode?: Mode
  kind?: string
  version?: VersionInfo
  compiles?: unknown[]
  meta?: { durationMs?: number; subtype?: string }
  at: string
}

export interface Chat {
  id: string
  title: string
  createdAt: string
  updatedAt: string
  sessionId: string | null
  messages: ChatMessage[]
  running?: boolean
}

export interface ChatSummary {
  id: string
  title: string
  createdAt: string
  updatedAt: string
  messageCount: number
}

// ---- SSE 事件 ----

export type SSEEvent =
  | { type: 'init'; sessionId?: string; mode?: Mode; lang?: string; target?: string; engine?: string }
  | { type: 'delta'; text: string }
  | { type: 'block_end' }
  | { type: 'tool'; name: string; detail: string }
  | { type: 'compile'; compile: { variant: string; variantLabel: string; ok: boolean; pdf: boolean; errors: CompileIssue[]; warnings: number } }
  | { type: 'autofix'; attempt: number; errors: number }
  | { type: 'version'; version: VersionInfo }
  | { type: 'citation_warning'; entries: { file: string; key: string }[]; message: string }
  | { type: 'permission'; id: string; tool: string; command: string; detail: string; at: string }
  | { type: 'permission_resolved'; id: string; decision: string; reason?: string }
  | { type: 'preamble_adapted'; engine: string; injected: string[]; removed: string[] }
  | { type: 'error'; message: string }
  | { type: 'done'; subtype?: string; durationMs?: number; filesChanged?: boolean; target?: string }
  | { type: 'no-run' }

export interface ModelInfo {
  id: string
  label: string
  hint: string
  hackathonOk: boolean
}
