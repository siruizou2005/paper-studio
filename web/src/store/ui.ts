import { create } from 'zustand'
import { persist } from 'zustand/middleware'

/** 面板布局与视图状态。刷新不丢，对应 v1 存在 localStorage 的那部分。 */
interface UIState {
  showTree: boolean
  showChat: boolean
  showSource: boolean
  showPdf: boolean
  showCompanion: boolean
  companionLang: string | null      // 第三个面板当前显示哪个对照版
  openFile: string | null
  syncScroll: boolean
  settingsOpen: boolean
  settingsTab: 'language' | 'skills' | 'model' | 'refdirs' | 'preset'
  versionsOpen: boolean
  uiLanguage: 'zh-Hans' | 'en'

  set: <K extends keyof UIState>(k: K, v: UIState[K]) => void
  toggle: (k: 'showTree' | 'showChat' | 'showSource' | 'showPdf' | 'showCompanion' | 'syncScroll') => void
  openSettings: (tab?: UIState['settingsTab']) => void
}

export const useUI = create<UIState>()(
  persist(
    (set) => ({
      showTree: true,
      showChat: true,
      showSource: true,
      showPdf: true,
      showCompanion: false,
      companionLang: null,
      openFile: null,
      syncScroll: false,
      settingsOpen: false,
      settingsTab: 'language',
      versionsOpen: false,
      uiLanguage: 'zh-Hans',

      set: (k, v) => set({ [k]: v } as Partial<UIState>),
      toggle: (k) => set((s) => ({ [k]: !s[k] } as Partial<UIState>)),
      openSettings: (tab) => set((s) => ({ settingsOpen: true, settingsTab: tab ?? s.settingsTab })),
    }),
    {
      name: 'ps.ui',
      // 抽屉的开合是当下的操作，不是偏好：持久化了会导致刷新后设置面板自己弹出来
      partialize: ({ settingsOpen, versionsOpen, ...rest }) => rest as UIState,
    },
  ),
)
