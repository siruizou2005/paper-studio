import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api, type SkillCandidate } from '../../api/client'
import { useProject } from '../../store/project'

/** 从已知目录（~/.claude、~/.codex 等）或任意路径批量导入写作规范。 */
export default function SkillImport({ onClose }: { onClose: () => void }) {
  const { t } = useTranslation()
  const { id, refreshSkills } = useProject()
  const [groups, setGroups] = useState<{ dir: string; candidates: SkillCandidate[] }[]>([])
  const [picked, setPicked] = useState<Set<string>>(new Set())
  const [layer, setLayer] = useState<'user' | 'project'>('user')
  const [custom, setCustom] = useState('')
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState<string | null>(null)

  useEffect(() => { void api.skillSources().then((r) => setGroups(r.wellKnown)) }, [])

  const scan = async () => {
    if (!custom.trim()) return
    try {
      const r = await api.scanSkillDir(custom.trim())
      setGroups((g) => [r, ...g.filter((x) => x.dir !== r.dir)])
      setMsg(null)
    } catch (e) { setMsg((e as Error).message) }
  }

  const doImport = async () => {
    setBusy(true); setMsg(null)
    try {
      const r = await api.importSkills([...picked], layer, id ?? undefined, true)
      await refreshSkills()
      setMsg(`导入 ${r.imported.length} 个${r.failed.length ? `，失败 ${r.failed.length} 个` : ''}`)
      setPicked(new Set())
    } catch (e) { setMsg((e as Error).message) } finally { setBusy(false) }
  }

  const toggle = (p: string) =>
    setPicked((s) => { const n = new Set(s); n.has(p) ? n.delete(p) : n.add(p); return n })

  return (
    <div className="overlay" onClick={onClose}>
      <div className="drawer" onClick={(e) => e.stopPropagation()}>
        <div className="drawer-head">
          <h2>{t('settings.importSkill')}</h2>
          <span style={{ flex: 1 }} />
          <select value={layer} onChange={(e) => setLayer(e.target.value as 'user' | 'project')}>
            <option value="user">{t('settings.source.user')}</option>
            <option value="project">{t('settings.source.project')}</option>
          </select>
          <button className="btn" onClick={onClose}>{t('app.close')}</button>
          <button className="btn primary" disabled={busy || picked.size === 0} onClick={() => void doImport()}>
            {busy ? <span className="spinner" /> : `导入 ${picked.size} 个`}
          </button>
        </div>

        <div className="drawer-body">
          <div style={{ display: 'flex', gap: 8, marginBottom: 14 }}>
            <input type="text" style={{ flex: 1 }} placeholder="扫描其他目录，如 ~/my-skills"
                   value={custom} onChange={(e) => setCustom(e.target.value)}
                   onKeyDown={(e) => { if (e.key === 'Enter') void scan() }} />
            <button className="btn" onClick={() => void scan()}>扫描</button>
          </div>
          {msg && <div className="badge" style={{ marginBottom: 10 }}>{msg}</div>}

          {groups.map((g) => (
            <div key={g.dir} style={{ marginBottom: 18 }}>
              <div className="hint" style={{ fontFamily: 'var(--font-mono)', marginBottom: 6 }}>{g.dir}</div>
              {g.candidates.map((c) => (
                <label key={c.path} className="card" style={{ display: 'block', cursor: c.importable ? 'pointer' : 'default', opacity: c.importable ? 1 : 0.55 }}>
                  <div className="card-head">
                    <input type="checkbox" disabled={!c.importable}
                           checked={picked.has(c.path)} onChange={() => toggle(c.path)} />
                    <span className="name">{c.name}</span>
                    <span className="badge">{(c.totalBytes / 1024).toFixed(0)} KB</span>
                    <span className="badge">≈{Math.round(c.instructionChars / 3).toLocaleString()} token</span>
                    {c.needsNormalize && <span className="badge warn">需归位</span>}
                  </div>
                  <div className="desc">{c.description.slice(0, 180)}</div>
                  {c.problems.map((p, i) => (
                    <div key={i} className="hint" style={{ color: 'var(--danger)', marginTop: 4 }}>⚠ {p}</div>
                  ))}
                </label>
              ))}
            </div>
          ))}
        </div>
      </div>
    </div>
  )
}
