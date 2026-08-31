import { useEffect, useLayoutEffect, useRef, useState } from 'react'

export interface DropOption {
  value: string
  label: string
  hint?: string
  /** 右侧的小标记，比如"不满足比赛要求" */
  tag?: string
}

/**
 * 自己画的下拉。原生 <select> 的弹层由系统绘制，在这套暖纸底的界面里
 * 会突兀地弹出一块系统蓝，而且没法显示每个选项的说明。
 * 弹层挂在 body 上（fixed 定位），免得被面板的 overflow 裁掉。
 */
export default function Dropdown({ value, options, onChange, title, align = 'left' }: {
  value: string
  options: DropOption[]
  onChange: (v: string) => void
  title?: string
  align?: 'left' | 'right'
}) {
  const [open, setOpen] = useState(false)
  // 宽度必须在弹层第一次渲染前就定好：宽度没定时文字不换行，量出来的高度偏矮，
  // 上下翻转的判断就会错，弹层被挤出屏幕底部。
  const [width, setWidth] = useState(208)
  const [pos, setPos] = useState<{ left: number; top: number; maxH: number } | null>(null)
  const btnRef = useRef<HTMLButtonElement>(null)
  const popRef = useRef<HTMLDivElement>(null)

  const cur = options.find((o) => o.value === value)

  useLayoutEffect(() => {
    if (!open || !btnRef.current || !popRef.current) return
    const r = btnRef.current.getBoundingClientRect()
    const h = popRef.current.getBoundingClientRect().height
    const M = 8
    const spaceBelow = window.innerHeight - r.bottom - M - 6
    const spaceAbove = r.top - M - 6
    // 下面放得下就放下面；放不下就翻上去；两边都不够就选空间大的那侧并限高
    const below = spaceBelow >= h || spaceBelow >= spaceAbove
    const maxH = Math.max(120, Math.floor(below ? spaceBelow : spaceAbove))
    const top = below ? r.bottom + 6 : Math.max(M, r.top - Math.min(h, maxH) - 6)
    setPos({
      left: Math.max(M, Math.min(align === 'right' ? r.right - width : r.left,
                                 window.innerWidth - width - M)),
      top,
      maxH,
    })
  }, [open, align, width])

  useEffect(() => {
    if (!open) return
    const onDown = (e: MouseEvent) => {
      if (!popRef.current?.contains(e.target as Node) && !btnRef.current?.contains(e.target as Node)) {
        setOpen(false)
      }
    }
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') setOpen(false) }
    window.addEventListener('mousedown', onDown)
    window.addEventListener('keydown', onKey)
    window.addEventListener('resize', () => setOpen(false), { once: true })
    return () => {
      window.removeEventListener('mousedown', onDown)
      window.removeEventListener('keydown', onKey)
    }
  }, [open])

  return (
    <>
      <button ref={btnRef} className={`drop-btn${open ? ' on' : ''}`} title={title}
              onClick={() => {
                const r = btnRef.current?.getBoundingClientRect()
                if (r) setWidth(Math.min(Math.max(r.width, 216), window.innerWidth - 16))
                setOpen((v) => !v)
              }}>
        <span className="drop-label">{cur?.label ?? value}</span>
        <span className="drop-caret">▾</span>
      </button>
      {open && (
        <div ref={popRef} className="drop-pop"
             style={{ width, maxHeight: pos?.maxH,
                      ...(pos ? { left: pos.left, top: pos.top } : { left: -9999, top: 0, visibility: 'hidden' }) }}>
          {options.map((o) => (
            <button key={o.value} className={`drop-item${o.value === value ? ' on' : ''}`}
                    onClick={() => { onChange(o.value); setOpen(false) }}>
              <span className="drop-tick">{o.value === value ? '✓' : ''}</span>
              <span className="drop-text">
                <b>{o.label}{o.tag && <em className="drop-tag">{o.tag}</em>}</b>
                {o.hint && <small>{o.hint}</small>}
              </span>
            </button>
          ))}
        </div>
      )}
    </>
  )
}
