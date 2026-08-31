import { create } from 'zustand'
import { persist } from 'zustand/middleware'

/** 导览分两段：首页（怎么开始）和工作区（怎么用）。各自记住看过没有。 */
export type Track = 'home' | 'work'

/**
 * welcomeDone / homeDone / workDone 要留在 localStorage（只该自动出现一次）；
 * running / step / helpOpen 是这一次的临时状态，刷新就该没了，所以 partialize 掉。
 */
interface TourState {
  welcomeDone: boolean
  homeDone: boolean
  workDone: boolean
  running: Track | null
  step: number
  helpOpen: boolean

  finishWelcome: () => void
  start: (track: Track) => void
  go: (d: 1 | -1) => void
  stop: () => void
  openHelp: () => void
  closeHelp: () => void
}

export const useTour = create<TourState>()(
  persist(
    (set, get) => ({
      welcomeDone: false,
      homeDone: false,
      workDone: false,
      running: null,
      step: 0,
      helpOpen: false,

      finishWelcome: () => set({ welcomeDone: true, helpOpen: false }),
      start: (track) => set({ running: track, step: 0, helpOpen: false }),
      go: (d) => set((s) => ({ step: Math.max(0, s.step + d) })),
      // 走完或跳过都记成"看过了"，不再自动弹；想重看走「?」
      stop: () => {
        const track = get().running
        set({
          running: null,
          step: 0,
          ...(track === 'home' ? { homeDone: true } : track === 'work' ? { workDone: true } : {}),
        })
      },
      openHelp: () => set({ helpOpen: true, running: null }),
      closeHelp: () => set({ helpOpen: false }),
    }),
    {
      name: 'ps.tour',
      partialize: (s) => ({
        welcomeDone: s.welcomeDone, homeDone: s.homeDone, workDone: s.workDone,
      }) as TourState,
    },
  ),
)
