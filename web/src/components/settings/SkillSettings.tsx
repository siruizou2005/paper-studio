import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../../api/client'
import { useProject } from '../../store/project'
import type { SkillInfo, SkillMode } from '../../types'
import SkillEditor, { type SkillDraft } from './SkillEditor'
import SkillImport from './SkillImport'

const MODES: SkillMode[] = ['off', 'on_demand', 'resident']

export default function SkillSettings() {
  const { t } = useTranslation()
  const { meta, skills, patch, id, refreshSkills } = useProject()
  const [editing, setEditing] = useState<SkillDraft | null>(null)
  const [importing, setImporting] = useState(false)
  const [err, setErr] = useState<string | null>(null)

  if (!meta) return null

  const setMode = async (name: string, mode: SkillMode) => {
    const resident = meta.skills.resident.filter((n) => n !== name)
    const onDemand = meta.skills.onDemand.filter((n) => n !== name)
    if (mode === 'resident') resident.push(name)
    if (mode === 'on_demand') onDemand.push(name)
    await patch({ skills: { resident, onDemand } })
  }

  const edit = async (s: SkillInfo) => {
    const full = await api.skill(s.name, id ?? undefined)
    setEditing({
      name: full.name, description: full.description, body: full.body,
      meta: full.meta, layer: s.editable ? s.source : 'user',
    })
  }

  const copyToEdit = async (s: SkillInfo) => {
    try {
      await api.copySkill(s.name, { layer: 'user', project: id })
      await refreshSkills()
      const full = await api.skill(s.name, id ?? undefined)
      setEditing({ name: full.name, description: full.description, body: full.body,
                   meta: full.meta, layer: 'user' })
    } catch (e) { setErr((e as Error).message) }
  }

  const residentTokens = skills
    .filter((s) => meta.skills.resident.includes(s.name))
    .reduce((n, s) => n + s.approxTokens, 0)

  return (
    <>
      <div style={{ display: 'flex', gap: 8, marginBottom: 12, alignItems: 'center' }}>
        <span className="hint" style={{ flex: 1 }}>{t('settings.skillModeHint')}</span>
        <button className="btn sm" onClick={() => setImporting(true)}>{t('settings.importSkill')}</button>
        <button className="btn sm primary" onClick={() => setEditing({
          name: 'my-standard', description: '', body: '# 我的写作规范\n\n', meta: {}, layer: 'user',
        })}>{t('settings.newSkill')}</button>
      </div>

      {residentTokens > 0 && (
        <div className="badge warn" style={{ marginBottom: 10 }}>
          常驻规范合计 {t('settings.tokens', { n: residentTokens.toLocaleString() })}／每轮
        </div>
      )}
      {err && <div className="badge err" style={{ marginBottom: 8 }}>{err}</div>}

      {skills.map((s) => {
        const mode = meta.skills.resident.includes(s.name) ? 'resident'
          : meta.skills.onDemand.includes(s.name) ? 'on_demand' : 'off'
        return (
          <div className="card" key={s.name}>
            <div className="card-head">
              <span className="name">{s.name}</span>
              <span className="badge">{t(`settings.source.${s.source}`)}</span>
              {!s.editable && <span className="badge">{t('settings.readonly')}</span>}
              <span className="badge">{t('settings.tokens', { n: s.approxTokens.toLocaleString() })}</span>
              <span style={{ flex: 1 }} />
              <div className="seg">
                {MODES.map((m) => (
                  <button key={m} className={mode === m ? 'on' : ''}
                          onClick={() => void setMode(s.name, m)}>
                    {t(`settings.skillMode.${m}`)}
                  </button>
                ))}
              </div>
            </div>
            <div className="desc">{s.description}</div>
            {s.shadowed.length > 0 && (
              <div className="hint" style={{ marginTop: 4 }}>
                {t('settings.shadowedBy', { layers: s.shadowed.map((l) => t(`settings.source.${l}`)).join('、') })}
              </div>
            )}
            <div style={{ display: 'flex', gap: 6, marginTop: 8, alignItems: 'center' }}>
              {s.meta.guide && <span className="hint" style={{ flex: 1 }}>💡 {s.meta.guide}</span>}
              <span style={{ flex: 1 }} />
              {s.references.length > 0 && <span className="badge">{s.references.length} refs</span>}
              <a className="btn sm ghost" href={api.exportSkillUrl(s.name, id ?? undefined)} download>
                {t('settings.exportSkill')}
              </a>
              {s.editable
                ? <button className="btn sm" onClick={() => void edit(s)}>{t('settings.editSkill')}</button>
                : <button className="btn sm" onClick={() => void copyToEdit(s)}>{t('settings.copyToEdit')}</button>}
            </div>
          </div>
        )
      })}

      {editing && <SkillEditor draft={editing} onClose={() => setEditing(null)} />}
      {importing && <SkillImport onClose={() => setImporting(false)} />}
    </>
  )
}
