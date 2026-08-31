import { useCallback, useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Panel, PanelGroup, PanelResizeHandle } from 'react-resizable-panels'
import { api } from '../../api/client'
import { useChat } from '../../store/chat'
import { useProject } from '../../store/project'
import { useTour } from '../../store/tour'
import { useUI } from '../../store/ui'
import ChatPanel from '../chat/ChatPanel'
import Spotlight from '../onboarding/Spotlight'
import SettingsPanel from '../settings/SettingsPanel'
import VersionsDrawer from './VersionsDrawer'
import EditorPane from './EditorPane'
import FileTree from './FileTree'
import PdfPane from './PdfPane'

interface Issue { kind: string; message: string; file?: string | null; line?: number | null }
/** 划词后浮出的小菜单。pdfLoc 有值说明是从 PDF 里选的，可以再走一次 SyncTeX 定位源码。 */
interface SelMenu {
  x: number; y: number; text: string; source: string
  loc?: { file: string; line: number; lineEnd?: number }
  pdfLoc?: { variant: string; page: number; px: number; py: number }
}

export default function Workspace({ onHome }: { onHome: () => void }) {
  const { t } = useTranslation()
  const { meta, tree, id, pdfBust, fileEpoch, bumpPdf, refreshTree, refreshVersions, refreshMeta, lang } = useProject()
  const ui = useUI()
  const tour = useTour()
  const addContext = useChat((s) => s.addContext)

  const [content, setContent] = useState('')
  const [dirty, setDirty] = useState(false)
  const [gotoLine, setGotoLine] = useState<{ line: number; n: number } | null>(null)
  const [compiling, setCompiling] = useState(false)
  const [issues, setIssues] = useState<Issue[]>([])
  const [compiled, setCompiled] = useState(false)
  const [showIssues, setShowIssues] = useState(false)
  const [dlOpen, setDlOpen] = useState(false)
  const [sel, setSel] = useState<SelMenu | null>(null)
  const centerRef = useRef<HTMLDivElement>(null)
  const uploadRef = useRef<HTMLInputElement>(null)
  const [dropping, setDropping] = useState(false)
  const [uploading, setUploading] = useState(false)
  // 编辑器里的选区（CodeMirror 在 mouseup 之前就报出来了，先存着给划词菜单用）
  const editorSel = useRef<{ text: string; line: number; lineEnd: number } | null>(null)

  const companions = tree?.companions ?? []
  const companionLang = ui.companionLang && companions.some((c) => c.code === ui.companionLang)
    ? ui.companionLang
    : companions[0]?.code ?? null

  const openFile = useCallback(async (path: string) => {
    if (!id) return
    const r = await api.readFile(id, path)
    setContent(r.content); setDirty(false); ui.set('openFile', path)
  }, [id]) // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!id || !tree) return
    const want = ui.openFile && findInTree(tree.tree, ui.openFile) ? ui.openFile : tree.mainTex
    if (want) void openFile(want)
  }, [id, tree?.mainTex]) // eslint-disable-line react-hooks/exhaustive-deps

  // 欢迎向导走完但还没导览过 → 工作区加载好就自动开始。
  // 延一拍等面板布局稳定，否则高亮框会落在旧位置上。
  useEffect(() => {
    if (!meta || !tree) return
    const s = useTour.getState()
    if (!s.welcomeDone || s.workDone || s.running) return
    const timer = setTimeout(() => useTour.getState().start('work'), 700)
    return () => clearTimeout(timer)
  }, [meta, tree])

  // agent 改完文件后重读当前打开的这个。有未保存的改动就不动它，
  // 免得把人正在敲的东西冲掉。
  useEffect(() => {
    if (!fileEpoch || !id || !ui.openFile || dirty) return
    void openFile(ui.openFile)
  }, [fileEpoch]) // eslint-disable-line react-hooks/exhaustive-deps

  // 上传资料：数据、图、.bib、参考 PDF 都进项目目录，助手能直接读、能拿去算
  const upload = useCallback(async (files: File[]) => {
    if (!id || !files.length) return
    setUploading(true)
    try {
      const r = await api.upload(id, files)
      await refreshTree()
      if (r.saved.length === 1) void openFile(r.saved[0].path)
    } catch (e) {
      setIssues([{ kind: 'error', message: (e as Error).message }])
      setCompiled(true); setShowIssues(true)
    } finally { setUploading(false) }
  }, [id, refreshTree, openFile])

  const save = useCallback(async () => {
    if (!id || !ui.openFile) return
    await api.writeFile(id, ui.openFile, content)
    setDirty(false)
  }, [id, ui.openFile, content])

  const compile = useCallback(async (variant = 'main') => {
    if (!id) return
    setCompiling(true)
    try {
      if (dirty) await save()
      const r = await api.compile(id, variant)
      setIssues(r.issues); setCompiled(true)
      if (r.issues.some((i) => i.kind === 'error')) setShowIssues(true)
      bumpPdf(); void refreshVersions(); void refreshTree(); void refreshMeta()
    } finally { setCompiling(false) }
  }, [id, dirty, save, bumpPdf, refreshVersions, refreshTree, refreshMeta])

  // ⌘S = 保存并编译
  useEffect(() => {
    const on = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key === 's') { e.preventDefault(); void compile() }
      if (e.key === 'Escape') { setSel(null); setShowIssues(false); setDlOpen(false) }
    }
    window.addEventListener('keydown', on)
    return () => window.removeEventListener('keydown', on)
  }, [compile])

  // PDF 点击 → SyncTeX 反查 tex 行号
  const jumpToSource = async (variant: string, page: number, px: number, py: number) => {
    if (!id) return null
    const r = await api.synctex(id, page, px, py, variant)
    if (!r.file || !r.line) return null
    if (!ui.showSource) ui.set('showSource', true)
    if (r.file !== ui.openFile) await openFile(r.file)
    setGotoLine({ line: r.line, n: Date.now() })
    return r
  }

  // 划词：不再自动塞进对话，先浮个菜单让人挑（v1 行为）
  const popSel = (e: React.MouseEvent, source: string, extra: Partial<SelMenu> = {}) => {
    const s = window.getSelection()
    const text = s?.toString().trim()
    const box = centerRef.current?.getBoundingClientRect()
    if (!text || text.length < 2 || !box) { setSel(null); return }
    setSel({
      x: Math.min(e.clientX - box.left, box.width - 300),
      y: Math.max(e.clientY - box.top - 46, 4),
      text, source, ...extra,
    })
  }

  const addToChat = async (m: SelMenu, ask: boolean) => {
    setSel(null)
    window.getSelection()?.removeAllRanges()
    let loc = m.loc
    if (!loc && m.pdfLoc) {
      const r = await api.synctex(id!, m.pdfLoc.page, m.pdfLoc.px, m.pdfLoc.py, m.pdfLoc.variant)
      if (r.file && r.line) loc = { file: r.file, line: r.line }
    }
    addContext({ text: m.text, source: m.source, loc })
    if (ask) useChat.getState().send(t('sel.explainPrompt'))
  }

  if (!meta || !tree) {
    return <div className="empty" style={{ paddingTop: 90 }}><span className="spinner" /></div>
  }

  const errors = issues.filter((i) => i.kind === 'error')
  const warns = issues.filter((i) => i.kind !== 'error')
  const paperLang = lang(meta.languages.paper)

  return (
    <div className="app">
      <header className="topbar">
        <div className="tb-left">
          <button className={`icon-btn${ui.showTree ? ' on' : ''}`} title={t('panel.files')}
                  onClick={() => ui.toggle('showTree')}>☰</button>
          <button className="tb-back" title={t('panel.back')} onClick={onHome}>‹</button>
          <span className="tb-logo">¶</span>
          <span className="tb-name" title={meta.name}>{meta.name}</span>
          <span className={`save-dot${dirty ? ' dirty' : ''}`}>{dirty ? '● ' + t('panel.unsaved') : ''}</span>
        </div>

        <div className="tb-center">
          <div className="seg" data-tour="panels">
            <button className={ui.showSource ? 'on' : ''} onClick={() => ui.toggle('showSource')}>
              {t('panel.source')}
            </button>
            <button className={ui.showPdf ? 'on' : ''} onClick={() => ui.toggle('showPdf')}>
              {t('panel.pdf')}
            </button>
            {companions.length > 0 && (
              <button className={ui.showCompanion ? 'on' : ''} onClick={() => ui.toggle('showCompanion')}>
                {companionLang ? lang(companionLang)?.name_native ?? companionLang : t('panel.companion')}
              </button>
            )}
          </div>
          {ui.showPdf && ui.showCompanion && companionLang && (
            <button className={`btn sm${ui.syncScroll ? ' on' : ''}`} onClick={() => ui.toggle('syncScroll')}>
              ⇅ {t('panel.sync')}
            </button>
          )}
        </div>

        <div className="tb-right">
          <button className="btn primary sm" data-tour="compile" disabled={compiling} onClick={() => void compile()}>
            {compiling ? <span className="spinner" /> : '▶'} {t('panel.compile')}
          </button>
          {compiled && (
            <button className={`status-chip ${errors.length ? 'err' : warns.length ? 'warn' : 'ok'}`}
                    onClick={() => setShowIssues((v) => !v)}>
              {errors.length ? t('compile.errors', { n: errors.length })
                : warns.length ? t('compile.warnings', { n: warns.length })
                : t('compile.ok')}
            </button>
          )}
          <span className="tb-sep" />
          <button className="btn sm" data-tour="versions" onClick={() => ui.set('versionsOpen', true)}>
            {t('panel.versions')} <span className="badge">{meta.versionSeq}</span>
          </button>
          <div className="menu-wrap">
            <button className={`btn sm${dlOpen ? ' on' : ''}`} onClick={() => setDlOpen((v) => !v)}>
              {t('panel.download')} ▾
            </button>
            {dlOpen && <>
              <div className="menu-mask" onClick={() => setDlOpen(false)} />
              <div className="menu" onClick={() => setDlOpen(false)}>
                <a href={api.exportPdfUrl(meta.id, 'main')} download>
                  📄 PDF · {paperLang?.name_native}
                </a>
                {companions.map((c) => (
                  <a key={c.code} href={api.exportPdfUrl(meta.id, c.code)} download>
                    📄 PDF · {lang(c.code)?.name_native ?? c.code}
                  </a>
                ))}
                <div className="sep" />
                <a href={api.exportZipUrl(meta.id)} download>🗂 {t('panel.downloadZip')}</a>
              </div>
            </>}
          </div>
          <span className="tb-sep" />
          <button className={`icon-btn${ui.showChat ? ' on' : ''}`} title={t('panel.assistant')}
                  onClick={() => ui.toggle('showChat')}>✦</button>
          <button className="icon-btn" data-tour="settings" title={t('panel.settings')}
                  onClick={() => ui.openSettings()}>⚙</button>
          <button className="icon-btn" title={t('welcome.help')}
                  onClick={() => tour.openHelp()}>?</button>
        </div>
      </header>

      {showIssues && (
        <div className="issues-panel">
          <div className="issues-head">
            <span>{t('compile.issues')} · {issues.length}</span>
            <button className="icon-btn" onClick={() => setShowIssues(false)}>✕</button>
          </div>
          <div className="issues-body">
            {errors.map((i, k) => (
              <div key={`e${k}`} className="issue err">✕ {i.file ? `${i.file}:${i.line} — ` : ''}{i.message}</div>
            ))}
            {warns.map((i, k) => <div key={`w${k}`} className="issue warn">⚠ {i.message}</div>)}
            {issues.length === 0 && <div className="issue">{t('compile.clean')}</div>}
          </div>
        </div>
      )}

      <PanelGroup direction="horizontal" className="panes" autoSaveId="ps.layout.v3">
        {ui.showTree && <>
          <Panel order={1} defaultSize={14} minSize={8} maxSize={30}>
            <div className="pane rail" data-tour="tree">
              <div className="pane-head">
                <span className="cap">{t('panel.files')}</span>
                <span style={{ flex: 1 }} />
                <button className="icon-btn" title={t('panel.upload')}
                        onClick={() => uploadRef.current?.click()}>
                  {uploading ? <span className="spinner" /> : '↥'}
                </button>
                <span className="badge">{paperLang?.engine}</span>
              </div>
              <input ref={uploadRef} type="file" multiple hidden
                     onChange={(e) => {
                       void upload([...(e.target.files ?? [])])
                       e.target.value = ''
                     }} />
              <div className={`pane-body${dropping ? ' dropping' : ''}`}
                   onDragOver={(e) => { e.preventDefault(); setDropping(true) }}
                   onDragLeave={() => setDropping(false)}
                   onDrop={(e) => {
                     e.preventDefault(); setDropping(false)
                     void upload([...e.dataTransfer.files])
                   }}>
                <FileTree tree={tree.tree} active={ui.openFile} mainTex={tree.mainTex ?? ''}
                          onOpen={(p) => void openFile(p)} />
                <div className="drop-hint">{t('panel.dropHint')}</div>
              </div>
            </div>
          </Panel>
          <PanelResizeHandle />
        </>}

        <Panel order={2} minSize={25}>
          <div ref={centerRef} style={{ height: '100%', position: 'relative' }}>
            <PanelGroup direction="horizontal" autoSaveId="ps.center.v3">
              {ui.showSource && (
                <Panel order={1} defaultSize={30} minSize={14}>
                  <div className="pane editor-wrap" data-tour="editor">
                    <div className="pane-head">
                      <span className="name">{ui.openFile}</span>
                      <span style={{ flex: 1 }} />
                      {dirty && <button className="btn sm ghost" onClick={() => void save()}>⌘S {t('panel.save')}</button>}
                    </div>
                    <div className="pane-body" onMouseUp={(e) => {
                      const es = editorSel.current
                      popSel(e, t('sel.fromSource'), es && ui.openFile
                        ? { loc: { file: ui.openFile, line: es.line, lineEnd: es.lineEnd } }
                        : {})
                    }}>
                      <EditorPane
                        value={content} path={ui.openFile} gotoLine={gotoLine}
                        onChange={(v) => { setContent(v); setDirty(true) }}
                        onSave={() => void compile()}
                        onSelect={(text, line, lineEnd) => { editorSel.current = { text, line, lineEnd } }}
                      />
                    </div>
                  </div>
                </Panel>
              )}

              {ui.showSource && ui.showPdf && <PanelResizeHandle />}

              {ui.showPdf && (
                <Panel order={2} defaultSize={35} minSize={14}>
                  <div className="pane sunken" data-tour="pdf">
                    <div className="pane-head">
                      <span className="cap">PDF</span>
                      <span>{paperLang?.name_native}</span>
                      <span style={{ flex: 1 }} />
                      <a className="icon-btn" title={t('panel.download')}
                         href={api.exportPdfUrl(meta.id, 'main')} download>↓</a>
                    </div>
                    <PdfPane url={api.pdfUrl(meta.id, 'main', pdfBust)}
                             onClick={(c) => void jumpToSource('main', c.page, c.x, c.y)}
                             onSelect={(e, c) => popSel(e, `PDF · ${paperLang?.name_native ?? ''}`,
                               { pdfLoc: { variant: 'main', page: c.page, px: c.x, py: c.y } })} />
                  </div>
                </Panel>
              )}

              {ui.showCompanion && companionLang && ui.showPdf && <PanelResizeHandle />}

              {ui.showCompanion && companionLang && (
                <Panel order={3} defaultSize={35} minSize={14}>
                  <div className="pane sunken" data-tour="companion">
                    <div className="pane-head">
                      <span className="cap">PDF</span>
                      <select className="bare" value={companionLang}
                              onChange={(e) => ui.set('companionLang', e.target.value)}>
                        {companions.map((c) => (
                          <option key={c.code} value={c.code}>{lang(c.code)?.name_native ?? c.code}</option>
                        ))}
                      </select>
                      <span style={{ flex: 1 }} />
                      <button className="icon-btn" title={t('panel.compile')}
                              onClick={() => void compile(companionLang)}>↻</button>
                      <a className="icon-btn" title={t('panel.download')}
                         href={api.exportPdfUrl(meta.id, companionLang)} download>↓</a>
                    </div>
                    <PdfPane url={api.pdfUrl(meta.id, companionLang, pdfBust)}
                             onClick={(c) => void jumpToSource(companionLang, c.page, c.x, c.y)}
                             onSelect={(e, c) => popSel(e, `PDF · ${lang(companionLang)?.name_native ?? companionLang}`,
                               { pdfLoc: { variant: companionLang, page: c.page, px: c.x, py: c.y } })} />
                  </div>
                </Panel>
              )}

              {!ui.showSource && !ui.showPdf && !(ui.showCompanion && companionLang) && (
                <Panel order={4}>
                  <div className="pane sunken">
                    <div className="pdf-msg">{t('panel.allClosed')}</div>
                  </div>
                </Panel>
              )}
            </PanelGroup>

            {sel && (
              <div className="sel-menu" style={{ left: sel.x, top: sel.y }}
                   onMouseDown={(e) => e.preventDefault()}>
                <button onClick={() => void addToChat(sel, false)}>➦ {t('sel.addToChat')}</button>
                <button onClick={() => void addToChat(sel, true)}>✦ {t('sel.explain')}</button>
                {sel.pdfLoc && (
                  <button onClick={() => {
                    const p = sel.pdfLoc!
                    setSel(null); window.getSelection()?.removeAllRanges()
                    void jumpToSource(p.variant, p.page, p.px, p.py)
                  }}>⌖ {t('sel.locate')}</button>
                )}
              </div>
            )}
          </div>
        </Panel>

        {ui.showChat && <>
          <PanelResizeHandle />
          <Panel order={3} defaultSize={23} minSize={16} maxSize={45}>
            <ChatPanel />
          </Panel>
        </>}
      </PanelGroup>

      {ui.settingsOpen && <SettingsPanel />}
      {ui.versionsOpen && <VersionsDrawer />}
      {tour.running === 'work' && <Spotlight track="work" />}
    </div>
  )
}

function findInTree(nodes: { path: string; children?: unknown }[], target: string): boolean {
  for (const n of nodes) {
    if (n.path === target) return true
    const kids = (n as { children?: { path: string; children?: unknown }[] }).children
    if (kids && findInTree(kids, target)) return true
  }
  return false
}
