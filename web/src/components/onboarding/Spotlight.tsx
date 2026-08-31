import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useTour } from '../../store/tour'
import { useUI } from '../../store/ui'
import { stepsFor, type Place, type TourStep } from './steps'

const PAD = 6      // 高亮框比目标元素向外撑开多少
const GAP = 14     // 气泡与高亮框的间距
const M = 12       // 气泡离视口边缘的最小距离

/** 挖洞式引导。遮罩用 box-shadow 的超大扩散做，不用 SVG mask，圆角天然跟着走。 */
export default function Spotlight({ track }: { track: 'home' | 'work' }) {
  const { t } = useTranslation()
  const { step, go, stop } = useTour()
  const [steps, setSteps] = useState<TourStep[]>([])
  const [rect, setRect] = useState<DOMRect | null>(null)
  const [pos, setPos] = useState<{ left: number; top: number; place: Place } | null>(null)
  const tipRef = useRef<HTMLDivElement>(null)

  // 工作区导览前先把界面摆到能讲解的状态：关掉抽屉、把三栏打开。
  // 讲不了一个被藏起来的面板，所以这一步必须在收集步骤之前做。
  useEffect(() => {
    if (track === 'work') {
      useUI.setState({ settingsOpen: false, versionsOpen: false, showTree: true, showSource: true, showPdf: true })
    }
    // 界面上仍然不存在的目标直接剔掉（比如还没有论文、或这篇没有对照版），步数才是真实的
    const id = requestAnimationFrame(() => {
      setSteps(stepsFor(track).filter((s) => document.querySelector(`[data-tour="${s.target}"]`)))
    })
    return () => cancelAnimationFrame(id)
  }, [track])

  const cur = steps[step]

  const measure = useCallback(() => {
    if (!cur) return
    const el = document.querySelector(`[data-tour="${cur.target}"]`)
    setRect(el ? el.getBoundingClientRect() : null)
  }, [cur])

  useLayoutEffect(() => { measure() }, [measure])
  useEffect(() => {
    window.addEventListener('resize', measure)
    return () => window.removeEventListener('resize', measure)
  }, [measure])

  // 气泡的真实尺寸要量出来才能摆正，所以先渲染再定位
  useLayoutEffect(() => {
    const tip = tipRef.current
    if (!rect || !tip) { setPos(null); return }
    const { width: tw, height: th } = tip.getBoundingClientRect()
    const vw = window.innerWidth, vh = window.innerHeight
    const fits: Record<Place, boolean> = {
      bottom: vh - rect.bottom - GAP - th > M,
      top: rect.top - GAP - th > M,
      right: vw - rect.right - GAP - tw > M,
      left: rect.left - GAP - tw > M,
    }
    const place = ([cur?.place, 'bottom', 'top', 'right', 'left'] as Place[])
      .find((p) => p && fits[p]) ?? 'bottom'
    let left: number, top: number
    if (place === 'bottom' || place === 'top') {
      left = rect.left + rect.width / 2 - tw / 2
      top = place === 'bottom' ? rect.bottom + GAP : rect.top - GAP - th
    } else {
      left = place === 'right' ? rect.right + GAP : rect.left - GAP - tw
      top = rect.top + rect.height / 2 - th / 2
    }
    setPos({
      left: Math.max(M, Math.min(left, vw - tw - M)),
      top: Math.max(M, Math.min(top, vh - th - M)),
      place,
    })
  }, [rect, cur, step])

  const last = step >= steps.length - 1
  const next = useCallback(() => (last ? stop() : go(1)), [last, go, stop])

  useEffect(() => {
    const on = (e: KeyboardEvent) => {
      if (e.key === 'Escape') { e.preventDefault(); stop() }
      if (e.key === 'ArrowRight' || e.key === 'Enter') { e.preventDefault(); next() }
      if (e.key === 'ArrowLeft' && step > 0) { e.preventDefault(); go(-1) }
    }
    window.addEventListener('keydown', on, true)
    return () => window.removeEventListener('keydown', on, true)
  }, [next, go, stop, step])

  if (!cur || !rect) return null

  return (
    <>
      <div className="tour-block" onClick={next} />
      <div className="tour-hole" style={{
        left: rect.left - PAD, top: rect.top - PAD,
        width: rect.width + PAD * 2, height: rect.height + PAD * 2,
      }} />
      <div ref={tipRef} className={`tour-tip ${pos?.place ?? 'bottom'}`}
           style={pos ? { left: pos.left, top: pos.top } : { left: -9999, top: 0 }}
           onClick={(e) => e.stopPropagation()}>
        <div className="tour-tip-head">
          <b>{t(`tour.${cur.key}.title`)}</b>
          <span className="tour-count">{step + 1}/{steps.length}</span>
        </div>
        <p>{t(`tour.${cur.key}.body`)}</p>
        <div className="tour-dots">
          {steps.map((s, i) => (
            <span key={s.target} className={i === step ? 'on' : i < step ? 'past' : ''} />
          ))}
        </div>
        <div className="tour-actions">
          <button className="btn sm ghost" onClick={() => stop()}>{t('tour.skip')}</button>
          <span style={{ flex: 1 }} />
          {step > 0 && <button className="btn sm" onClick={() => go(-1)}>{t('tour.back')}</button>}
          <button className="btn sm primary" onClick={next}>
            {last ? t(track === 'home' ? 'tour.doneHome' : 'tour.done') : t('tour.next')}
          </button>
        </div>
      </div>
    </>
  )
}
