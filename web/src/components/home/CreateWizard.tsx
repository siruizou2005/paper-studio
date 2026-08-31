import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../../api/client'
import type { Preset } from '../../types'

/** 新建引导：选名字 + 选预设，一次配好语言与写作规范。 */
export default function CreateWizard({ presets, onClose, onCreated }: {
  presets: Preset[]
  onClose: () => void
  onCreated: (id: string) => void
}) {
  const { t } = useTranslation()
  const [name, setName] = useState('')
  const [preset, setPreset] = useState<string>(presets[0]?.name ?? '')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<string | null>(null)

  const create = async () => {
    setBusy(true); setErr(null)
    try {
      const meta = await api.createProject(name.trim() || 'Untitled paper', preset || undefined)
      onCreated(meta.id)
    } catch (e) { setErr((e as Error).message); setBusy(false) }
  }

  return (
    <div className="overlay" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()}>
        <h2 style={{ margin: '0 0 16px', fontSize: 16 }}>{t('home.wizardTitle')}</h2>

        <div className="field">
          <label>{t('home.wizardName')}</label>
          <input type="text" value={name} autoFocus
                 onChange={(e) => setName(e.target.value)}
                 onKeyDown={(e) => { if (e.key === 'Enter') void create() }}
                 placeholder="Insider Trading and Price Discovery" />
        </div>

        <div className="field">
          <label>{t('home.wizardPreset')}</label>
          {presets.map((p) => (
            <label key={p.name} className="card" style={{ marginBottom: 6, cursor: 'pointer',
              borderColor: preset === p.name ? 'var(--accent)' : undefined }}>
              <div className="card-head">
                <input type="radio" checked={preset === p.name} onChange={() => setPreset(p.name)} />
                <span className="name">{p.label}</span>
                <span className="badge">{p.languages.paper}
                  {p.languages.companions.length > 0 && ` → ${p.languages.companions.join('+')}`}</span>
              </div>
              <div className="desc">{p.description}</div>
            </label>
          ))}
          <label className="card" style={{ cursor: 'pointer', borderColor: preset === '' ? 'var(--accent)' : undefined }}>
            <div className="card-head">
              <input type="radio" checked={preset === ''} onChange={() => setPreset('')} />
              <span className="name">{t('home.wizardNoPreset')}</span>
            </div>
          </label>
        </div>

        {err && <div className="badge err" style={{ marginBottom: 10 }}>{err}</div>}

        <div style={{ display: 'flex', gap: 8, justifyContent: 'flex-end' }}>
          <button className="btn" onClick={onClose}>{t('app.cancel')}</button>
          <button className="btn primary" disabled={busy} onClick={() => void create()}>
            {busy ? <span className="spinner" /> : t('home.wizardCreate')}
          </button>
        </div>
      </div>
    </div>
  )
}
