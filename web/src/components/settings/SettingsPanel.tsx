import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../../api/client'
import { useProject } from '../../store/project'
import { useUI } from '../../store/ui'
import LanguageSettings from './LanguageSettings'
import SkillSettings from './SkillSettings'

const TABS = ['language', 'skills', 'model', 'refdirs', 'preset'] as const

export default function SettingsPanel() {
  const { t } = useTranslation()
  const ui = useUI()
  const { meta, presets, patch, id } = useProject()
  const [presetName, setPresetName] = useState('')
  const [msg, setMsg] = useState<string | null>(null)

  if (!meta) return null

  return (
    <div className="overlay" onClick={() => ui.set('settingsOpen', false)}>
      <div className="drawer" onClick={(e) => e.stopPropagation()}>
        <div className="drawer-head">
          <h2>{t('settings.title')}</h2>
          <span className="badge">{meta.name}</span>
          <span style={{ flex: 1 }} />
          <button className="btn" onClick={() => ui.set('settingsOpen', false)}>{t('app.close')}</button>
        </div>

        <div className="tabs">
          {TABS.map((tab) => (
            <button key={tab} className={ui.settingsTab === tab ? 'on' : ''}
                    onClick={() => ui.set('settingsTab', tab)}>{t(`settings.${tab}`)}</button>
          ))}
        </div>

        <div className="drawer-body">
          {ui.settingsTab === 'language' && <LanguageSettings />}
          {ui.settingsTab === 'skills' && <SkillSettings />}

          {ui.settingsTab === 'model' && (
            <>
              <div className="field">
                <label>模型</label>
                <input type="text" value={meta.model.id}
                       onChange={(e) => void patch({ model: { ...meta.model, id: e.target.value } })} />
                <span className="hint">默认 gemini-3.7-flash（Vertex AI）</span>
              </div>
              <div className="field">
                <label>思考强度</label>
                <select value={meta.model.effort ?? ''}
                        onChange={(e) => void patch({ model: { ...meta.model, effort: e.target.value || null } })}>
                  <option value="">默认</option>
                  <option value="low">低</option>
                  <option value="medium">中</option>
                  <option value="high">高</option>
                </select>
              </div>
            </>
          )}

          {ui.settingsTab === 'refdirs' && (
            <>
              <div className="field">
                <label>{t('settings.refdirs')}</label>
                <span className="hint">
                  助手可以读取这些目录来查证数据、代码与结果；写入被系统硬性拦截，
                  产出只会落在论文项目里。每行一个绝对路径。
                </span>
                <textarea rows={6} value={meta.refDirs.join('\n')}
                          onChange={(e) => void patch({
                            refDirs: e.target.value.split('\n').map((s) => s.trim()).filter(Boolean),
                          })} />
              </div>
            </>
          )}

          {ui.settingsTab === 'preset' && (
            <>
              <div className="field">
                <label>{t('settings.savePreset')}</label>
                <div style={{ display: 'flex', gap: 8 }}>
                  <input type="text" style={{ flex: 1 }} placeholder={t('settings.presetName')}
                         value={presetName} onChange={(e) => setPresetName(e.target.value)} />
                  <button className="btn primary" disabled={!presetName.trim()} onClick={async () => {
                    await api.savePreset({ projectId: id, name: presetName.trim(), label: presetName.trim() })
                    setMsg('已保存'); setPresetName('')
                  }}>{t('app.save')}</button>
                </div>
                {msg && <span className="badge ok">{msg}</span>}
              </div>
              {presets.map((p) => (
                <div className="card" key={p.name}>
                  <div className="card-head">
                    <span className="name">{p.label}</span>
                    <span className="badge">{p.languages.paper}
                      {p.languages.companions.length > 0 && ` → ${p.languages.companions.join('+')}`}</span>
                    {p.name === meta.presetFrom && <span className="badge accent">当前来源</span>}
                  </div>
                  <div className="desc">{p.description}</div>
                </div>
              ))}
            </>
          )}
        </div>
      </div>
    </div>
  )
}
