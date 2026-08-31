import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../../api/client'
import { useProject } from '../../store/project'
import type { SkillMeta, SkillSource } from '../../types'

export interface SkillDraft {
  name: string
  description: string
  body: string
  meta: Partial<SkillMeta>
  layer: SkillSource
}

/**
 * 写作规范编辑器。校验走后端（同一套 ADK 规则），所以这里显示的问题
 * 和实际加载时会遇到的问题完全一致 —— 不会出现「界面说没问题、跑起来报错」。
 */
export default function SkillEditor({ draft, onClose, onSaved }: {
  draft: SkillDraft
  onClose: () => void
  onSaved?: (name: string) => void
}) {
  const { t } = useTranslation()
  const projectId = useProject((s) => s.id)
  const refreshSkills = useProject((s) => s.refreshSkills)

  const [d, setD] = useState<SkillDraft>(draft)
  const [problems, setProblems] = useState<string[]>([])
  const [checking, setChecking] = useState(false)
  const [saving, setSaving] = useState(false)
  const [err, setErr] = useState<string | null>(null)

  const set = <K extends keyof SkillDraft>(k: K, v: SkillDraft[K]) => setD((s) => ({ ...s, [k]: v }))
  const setMeta = (k: keyof SkillMeta, v: string) =>
    setD((s) => ({ ...s, meta: { ...s.meta, [k]: v || undefined } }))

  // 实时校验（防抖）
  useEffect(() => {
    const h = setTimeout(async () => {
      setChecking(true)
      try {
        const r = await api.validateSkill({
          name: d.name, description: d.description, body: d.body, meta: d.meta,
        })
        setProblems(r.problems)
      } catch (e) { setProblems([(e as Error).message]) } finally { setChecking(false) }
    }, 400)
    return () => clearTimeout(h)
  }, [d.name, d.description, d.body, d.meta])

  const save = async () => {
    setSaving(true); setErr(null)
    try {
      await api.saveSkill(d.name, {
        description: d.description, body: d.body, meta: d.meta,
        layer: d.layer, project: d.layer === 'project' ? projectId : undefined,
      })
      await refreshSkills()
      onSaved?.(d.name)
      onClose()
    } catch (e) { setErr((e as Error).message) } finally { setSaving(false) }
  }

  return (
    <div className="overlay" onClick={onClose}>
      <div className="drawer" onClick={(e) => e.stopPropagation()}>
        <div className="drawer-head">
          <h2>{t('skillEditor.title')}</h2>
          <span style={{ flex: 1 }} />
          {checking
            ? <span className="spinner" />
            : problems.length === 0
              ? <span className="badge ok">✓ {t('skillEditor.valid')}</span>
              : <span className="badge err">{t('skillEditor.problems', { n: problems.length })}</span>}
          <button className="btn" onClick={onClose}>{t('app.cancel')}</button>
          <button className="btn primary" disabled={saving || problems.length > 0} onClick={() => void save()}>
            {saving ? <span className="spinner" /> : t('app.save')}
          </button>
        </div>

        <div className="drawer-body">
          {problems.length > 0 && (
            <div className="card" style={{ borderColor: 'var(--danger)' }}>
              {problems.map((p, i) => <div key={i} className="desc" style={{ color: 'var(--danger)' }}>· {p}</div>)}
            </div>
          )}
          {err && <div className="badge err" style={{ marginBottom: 10 }}>{err}</div>}

          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 14 }}>
            <div className="field">
              <label>{t('skillEditor.name')}</label>
              <input type="text" value={d.name} onChange={(e) => set('name', e.target.value)} />
              <span className="hint">{t('skillEditor.nameHint')}</span>
            </div>
            <div className="field">
              <label>{t('skillEditor.layer')}</label>
              <select value={d.layer} onChange={(e) => set('layer', e.target.value as SkillSource)}>
                <option value="user">{t('settings.source.user')}（~/.paper-studio/skills）</option>
                <option value="project">{t('settings.source.project')}（随论文导出）</option>
              </select>
            </div>
          </div>

          <div className="field">
            <label>{t('skillEditor.description')}（{d.description.length}/1024）</label>
            <textarea value={d.description} rows={3}
                      onChange={(e) => set('description', e.target.value)} />
            <span className="hint">{t('skillEditor.descHint')}</span>
          </div>

          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 14 }}>
            {(['persona', 'translator', 'guide', 'terms'] as const).map((k) => (
              <div className="field" key={k}>
                <label>{t(`skillEditor.${k}`)}</label>
                <input type="text" value={(d.meta[k] as string) ?? ''}
                       onChange={(e) => setMeta(k, e.target.value)} />
              </div>
            ))}
          </div>

          <div className="field">
            <label>{t('skillEditor.body')}（{d.body.length} 字符 ≈ {Math.round(d.body.length / 3)} token）</label>
            <textarea value={d.body} rows={22} onChange={(e) => set('body', e.target.value)} />
          </div>
        </div>
      </div>
    </div>
  )
}
