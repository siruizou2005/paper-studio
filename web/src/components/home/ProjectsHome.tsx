import { useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../../api/client'
import type { Preset, ProjectMeta } from '../../types'
import Spotlight from '../onboarding/Spotlight'
import { useTour } from '../../store/tour'
import CreateWizard from './CreateWizard'

export default function ProjectsHome({ onOpen }: { onOpen: (id: string) => void }) {
  const { t } = useTranslation()
  const [projects, setProjects] = useState<ProjectMeta[]>([])
  const [presets, setPresets] = useState<Preset[]>([])
  const [wizard, setWizard] = useState(false)
  const [err, setErr] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const fileRef = useRef<HTMLInputElement>(null)
  const tour = useTour()

  const load = async () => {
    try {
      const [p, pr] = await Promise.all([api.listProjects(), api.presets()])
      setProjects(p); setPresets(pr); setErr(null)
    } catch (e) { setErr((e as Error).message) }
  }
  useEffect(() => { void load() }, [])

  // 欢迎向导走完、首页导览还没看过 → 列表渲染好就自动开始。
  // 延一拍等卡片布局稳定，否则高亮框会落空。
  useEffect(() => {
    const s = useTour.getState()
    if (!s.welcomeDone || s.homeDone || s.running) return
    const timer = setTimeout(() => useTour.getState().start('home'), 500)
    return () => clearTimeout(timer)
  }, [projects.length, tour.welcomeDone])

  const importZip = async (f: File) => {
    setBusy(true)
    try {
      const meta = await api.importProject(f, f.name.replace(/\.zip$/i, ''))
      onOpen(meta.id)
    } catch (e) { setErr((e as Error).message) } finally { setBusy(false) }
  }

  const del = async (p: ProjectMeta, e: React.MouseEvent) => {
    e.stopPropagation()
    if (!confirm(t('home.deleteConfirm', { name: p.name }))) return
    await api.deleteProject(p.id)
    void load()
  }

  return (
    <div className="home">
      <button className="corner-help" data-tour="home-help" title={t('welcome.help')}
              onClick={() => tour.openHelp()}>?</button>

      <div className="home-hero">
        <div className="logo-mark">¶</div>
        <h1>{t('home.title')}</h1>
        <p className="home-sub">{t('home.subtitle')}</p>
        <div className="home-actions">
          <button className="btn primary" data-tour="home-new"
                  onClick={() => setWizard(true)}>+ {t('home.new')}</button>
          <button className="btn" data-tour="home-import" disabled={busy}
                  onClick={() => fileRef.current?.click()}>
            {busy ? <span className="spinner" /> : '↥'} {t('home.import')}
          </button>
          <input ref={fileRef} type="file" accept=".zip" hidden
                 onChange={(e) => { const f = e.target.files?.[0]; if (f) void importZip(f); e.target.value = '' }} />
        </div>
        {err && <p className="home-sub" style={{ color: 'var(--danger)', cursor: 'pointer' }}
                   onClick={() => void load()}>{err} · {t('app.retry')}</p>}
      </div>

      <div className="home-grid">
        {projects.length === 0 && <div className="home-empty">{t('home.empty')}</div>}
        {projects.map((p, idx) => {
          const skills = [...p.skills.resident, ...p.skills.onDemand]
          return (
            <div key={p.id} className="proj-card" data-tour={idx === 0 ? 'home-card' : undefined}
                 onClick={() => onOpen(p.id)}>
              <button className="proj-card-del" title={t('app.delete')}
                      onClick={(e) => void del(p, e)}>✕</button>
              <div className="proj-card-title">{p.name}</div>
              <div className="proj-card-tags">
                <span className="badge accent">{p.languages.paper}</span>
                {p.languages.companions.map((c) => <span key={c} className="badge">→ {c}</span>)}
                {skills.slice(0, 2).map((s) => <span key={s} className="badge">{s}</span>)}
              </div>
              <div className="proj-card-meta">
                <span>v{p.versionSeq}</span>
                <span>{rel(p.updatedAt, t as never)}</span>
              </div>
            </div>
          )
        })}
      </div>

      {wizard && (
        <CreateWizard presets={presets} onClose={() => setWizard(false)}
                      onCreated={(id) => onOpen(id)} />
      )}
      {tour.running === 'home' && <Spotlight track="home" />}
    </div>
  )
}

// "3 分钟前" 比 "2026/8/29 14:02:11" 有用得多
function rel(iso: string, t: (k: string, o?: Record<string, unknown>) => string) {
  const s = (Date.now() - new Date(iso).getTime()) / 1000
  if (s < 90) return t('home.justNow')
  if (s < 3600) return t('home.minsAgo', { n: Math.round(s / 60) })
  if (s < 86400) return t('home.hoursAgo', { n: Math.round(s / 3600) })
  if (s < 86400 * 7) return t('home.daysAgo', { n: Math.round(s / 86400) })
  return new Date(iso).toLocaleDateString()
}
