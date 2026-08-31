import * as pdfjs from 'pdfjs-dist'
import type { PDFDocumentProxy } from 'pdfjs-dist'
import { useCallback, useEffect, useRef, useState } from 'react'

pdfjs.GlobalWorkerOptions.workerSrc = new URL(
  'pdfjs-dist/build/pdf.worker.min.mjs', import.meta.url,
).toString()

export interface PdfClick { page: number; x: number; y: number }

/**
 * PDF 面板。默认按容器宽度铺满，滚轮 + 缩放条。
 * 每页 = canvas（画面）+ 透明文本层（可选中）。没有文本层就没法划词，
 * 「加入对话 / 解释此段」也就无从谈起，所以这层不是可选项。
 * 点击/划词回传页面坐标（pt, 原点左上），上层拿去走 SyncTeX 反查 tex 行号。
 */
export default function PdfPane({ url, onClick, onSelect }: {
  url: string
  onClick?: (c: PdfClick) => void
  onSelect?: (e: React.MouseEvent, c: PdfClick) => void
}) {
  const wrapRef = useRef<HTMLDivElement>(null)
  const scrollRef = useRef<HTMLDivElement>(null)
  // 页面画进这个独立的容器：renderer 会 replaceChildren，不能让它碰 React 自己的节点
  const pagesRef = useRef<HTMLDivElement>(null)
  const [doc, setDoc] = useState<PDFDocumentProxy | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const [zoom, setZoom] = useState(1)
  const [boxW, setBoxW] = useState(0)
  // 文档加载完到第一页画出来还有好几秒，这段时间不该露出一片空白
  const [painted, setPainted] = useState(false)
  const gen = useRef(0)

  // 容器宽度变了要重排（拖面板、开关面板都会触发）。
  // 量的是外层 wrap 而不是滚动区：滚动区的宽度会因为渲染出内容→出现滚动条→变窄
  // 而反过来触发重排，形成 ResizeObserver 自激循环，页面永远停在空白。
  // 再加一个阈值，亚像素抖动不重排。
  useEffect(() => {
    const el = wrapRef.current
    if (!el) return
    let raf = 0
    const ro = new ResizeObserver(([e]) => {
      const w = e.contentRect.width
      cancelAnimationFrame(raf)
      raf = requestAnimationFrame(() => setBoxW((prev) => (Math.abs(prev - w) > 2 ? w : prev)))
    })
    ro.observe(el)
    setBoxW(el.clientWidth)
    return () => { ro.disconnect(); cancelAnimationFrame(raf) }
  }, [])

  useEffect(() => {
    let cancelled = false
    let loaded: PDFDocumentProxy | null = null
    setErr(null); setPainted(false)
    const tk = localStorage.getItem('ps.token') || ''
    pdfjs.getDocument({
      url,
      withCredentials: false,
      // pdf.js 用自己的 loader 发请求，不经过 api/client.ts，token 得在这里带
      httpHeaders: tk ? { 'x-access-token': tk } : undefined,
      // CJK 走 CID 字体，没有 CMap 表的话中日韩页面会渲染成一片空白
      //（数字和拉丁字母照常显示，很容易误判成"编译坏了"）
      cMapUrl: '/pdfjs/cmaps/',
      cMapPacked: true,
      standardFontDataUrl: '/pdfjs/standard_fonts/',
    }).promise.then((d) => {
      if (cancelled) { void d.destroy(); return }
      loaded = d
      setDoc(d)
    }).catch((e: Error) => { if (!cancelled) setErr(e.message) })
    return () => { cancelled = true; void loaded?.destroy() }
  }, [url])

  const render = useCallback(async () => {
    const host = pagesRef.current
    const sc = scrollRef.current
    if (!doc || !host || !sc || boxW < 120) return
    const my = ++gen.current
    const dpr = Math.min(window.devicePixelRatio || 1, 2)
    const cancelled = () => my !== gen.current

    // 可用宽度要取滚动容器的 clientWidth，不能取外层 wrap：
    // 系统设成「始终显示滚动条」时滚动条真占宽度（悬浮滚动条占 0），
    // 拿 wrap 的宽度算，页面会比可用区域宽十几像素，横向滚动条就冒出来了。
    // 画完第一页再核一次；对不上就用新值在本趟里重来，不经过 state，
    // 免得两趟渲染互相打断，留下一片画了一半的白页。
    for (let attempt = 0; attempt < 3; attempt++) {
      const avail = sc.clientWidth
      if (avail < 120) return

      const p1 = await doc.getPage(1)
      if (cancelled()) return
      const scale = ((avail - 12) / p1.getViewport({ scale: 1 }).width) * zoom

      const frag = document.createDocumentFragment()
      const pages: { el: HTMLDivElement; n: number }[] = []
      for (let n = 1; n <= doc.numPages; n++) {
        const el = document.createElement('div')
        el.className = 'pdf-page'
        el.dataset.page = String(n)
        frag.appendChild(el)
        pages.push({ el, n })
      }
      host.replaceChildren(frag)

      let restart = false
      for (const { el, n } of pages) {
        if (cancelled()) return
        const page = await doc.getPage(n)
        if (cancelled()) return
        const vp = page.getViewport({ scale })
        el.style.width = `${vp.width}px`
        el.style.height = `${vp.height}px`
        // pdf.js 的 TextLayer 靠 --scale-factor 定位每个 span，必须由容器提供
        el.style.setProperty('--scale-factor', String(scale))

        const canvas = document.createElement('canvas')
        canvas.width = Math.floor(vp.width * dpr)
        canvas.height = Math.floor(vp.height * dpr)
        el.appendChild(canvas)
        const ctx = canvas.getContext('2d')
        if (!ctx) continue
        await page.render({
          canvasContext: ctx,
          viewport: page.getViewport({ scale: scale * dpr }),
        }).promise
        if (cancelled()) return

        // 第一页落地后宽度才是确定的（滚动条到这时候才可能出现）
        if (n === 1) {
          if (sc.clientWidth !== avail) { restart = true; break }
          setPainted(true)
        }

        // 透明文本层：位置与 canvas 完全重合，选中的是真文字。
        // 没有它就没法在 PDF 上划词，「加入对话 / 解释此段」也就无从谈起。
        const layer = document.createElement('div')
        layer.className = 'pdf-text'
        el.appendChild(layer)
        await new pdfjs.TextLayer({
          textContentSource: page.streamTextContent(),
          container: layer,
          viewport: vp,
        }).render()
      }
      if (!restart) return
    }
  }, [doc, boxW, zoom])

  // 渲染整趟失败（最常见是换 PDF 时旧 doc 已被 destroy）不能把 gen 留在
  // 高位，否则后续每一趟都会被当成过期直接 return，面板永远停在空白。
  useEffect(() => {
    render().catch(() => { gen.current--; })
  }, [render])

  // 转成 pt（72dpi，原点左上）—— SyncTeX 用的就是这个坐标系
  const pointAt = (e: React.MouseEvent): PdfClick | null => {
    const el = (e.target as HTMLElement).closest('.pdf-page') as HTMLElement | null
    if (!el) return null
    const r = el.getBoundingClientRect()
    return {
      page: Number(el.dataset.page || 1),
      x: ((e.clientX - r.left) / r.width) * 612,
      y: ((e.clientY - r.top) / r.height) * 792,
    }
  }

  const handleUp = (e: React.MouseEvent) => {
    const p = pointAt(e)
    if (!p) return
    const text = window.getSelection()?.toString().trim()
    if (text && text.length > 1) onSelect?.(e, p)
    else onClick?.(p)
  }

  const fit = () => setZoom(1)

  return (
    <div className="pdf-wrap" ref={wrapRef}>
      <div ref={scrollRef} className="pdf-scroll" onMouseUp={handleUp}>
        <div ref={pagesRef} className="pdf-pages" />
      </div>
      {err && <div className="pdf-msg err">{err}</div>}
      {!err && (!doc || !painted) && <div className="pdf-msg"><span className="spinner" /></div>}
      {doc && (
        <div className="pdf-toolbar">
          <button className="icon-btn" title="缩小" onClick={() => setZoom((z) => Math.max(0.4, z - 0.15))}>−</button>
          <span className="pdf-zoom" onDoubleClick={fit}>{Math.round(zoom * 100)}%</span>
          <button className="icon-btn" title="放大" onClick={() => setZoom((z) => Math.min(3, z + 0.15))}>＋</button>
          <button className="icon-btn" title="适应宽度" onClick={fit}>⤢</button>
        </div>
      )}
    </div>
  )
}
