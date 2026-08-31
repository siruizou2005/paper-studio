import { create } from 'zustand'
import { api } from '../api/client'
import type { LanguageProfile, ModelInfo, Preset, ProjectMeta, SkillInfo, TreeResponse, VersionInfo } from '../types'

interface ProjectState {
  id: string | null
  meta: ProjectMeta | null
  tree: TreeResponse | null
  languages: LanguageProfile[]
  skills: SkillInfo[]
  presets: Preset[]
  models: ModelInfo[]
  versions: VersionInfo[]
  macros: Record<string, string>
  pdfBust: number            // 编译完自增，用来强制 PDF 面板重新取
  loading: boolean
  error: string | null

  open: (id: string) => Promise<void>
  fileEpoch: number          // agent 改完文件后自增，编辑器据此重读当前文件

  refreshTree: () => Promise<void>
  refreshMeta: () => Promise<void>
  filesChanged: () => void
  refreshSkills: () => Promise<void>
  refreshVersions: () => Promise<void>
  bumpPdf: () => void
  patch: (p: Record<string, unknown>) => Promise<void>
  lang: (code: string) => LanguageProfile | undefined
}

export const useProject = create<ProjectState>((set, get) => ({
  id: null, meta: null, tree: null, languages: [], skills: [], presets: [], models: [],
  versions: [], macros: {}, pdfBust: Date.now(), fileEpoch: 0, loading: false, error: null,

  open: async (id) => {
    set({ loading: true, error: null, id })
    try {
      const [meta, tree, languages, skills, presets, versions, macros, models] = await Promise.all([
        api.getProject(id), api.tree(id), api.languages(), api.skills(id),
        api.presets(), api.versions(id), api.macros(id).catch(() => ({ macros: {} })),
        api.models().catch(() => ({ models: [], efforts: [] })),
      ])
      set({ meta, tree, languages, skills, presets, versions, macros: macros.macros,
            models: models.models, loading: false })
    } catch (e) {
      set({ error: (e as Error).message, loading: false })
    }
  },

  refreshTree: async () => {
    const id = get().id
    if (id) set({ tree: await api.tree(id) })
  },
  refreshSkills: async () => {
    const id = get().id
    if (id) set({ skills: await api.skills(id) })
  },
  refreshVersions: async () => {
    const id = get().id
    if (id) set({ versions: await api.versions(id) })
  },
  refreshMeta: async () => {
    const id = get().id
    if (id) set({ meta: await api.getProject(id) })
  },
  filesChanged: () => set((s) => ({ fileEpoch: s.fileEpoch + 1 })),
  bumpPdf: () => set({ pdfBust: Date.now() }),

  patch: async (p) => {
    const id = get().id
    if (!id) return
    const meta = await api.updateProject(id, p)
    set({ meta })
    await get().refreshSkills()
  },

  lang: (code) => get().languages.find((l) => l.code === code),
}))
