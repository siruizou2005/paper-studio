import type { Track } from '../../store/tour'

export type Place = 'top' | 'bottom' | 'left' | 'right'

export interface TourStep {
  /** 对应界面上的 data-tour 属性 */
  target: string
  /** i18n 前缀：tour.<key>.title / tour.<key>.body */
  key: string
  place: Place
}

/** 首页：先说清楚从哪开始 —— 光看两个按钮没人知道该干嘛 */
const HOME: TourStep[] = [
  { target: 'home-new', key: 'homeNew', place: 'bottom' },
  { target: 'home-import', key: 'homeImport', place: 'bottom' },
  { target: 'home-card', key: 'homeCard', place: 'bottom' },
  { target: 'home-help', key: 'homeHelp', place: 'bottom' },
]

/** 工作区：界面本身怎么用 */
const WORK: TourStep[] = [
  { target: 'panels', key: 'panels', place: 'bottom' },
  { target: 'tree', key: 'tree', place: 'right' },
  { target: 'editor', key: 'editor', place: 'right' },
  { target: 'pdf', key: 'pdf', place: 'left' },
  { target: 'companion', key: 'companion', place: 'left' },
  { target: 'compile', key: 'compile', place: 'bottom' },
  { target: 'chat-mode', key: 'chat', place: 'left' },
  { target: 'solidify', key: 'solidify', place: 'bottom' },
  { target: 'versions', key: 'versions', place: 'bottom' },
  { target: 'settings', key: 'settings', place: 'left' },
]

/** 找不到目标元素的步骤会被自动跳过（比如还没有论文时的 home-card）。 */
export const stepsFor = (t: Track): TourStep[] => (t === 'home' ? HOME : WORK)
