import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../../api/client'
import { subscribe } from '../../api/sse'
import { useProject } from '../../store/project'
import { useUI } from '../../store/ui'

export default function LanguageSettings() {
  const { t } = useTranslation()
  const { meta, languages, tree, patch, id, refreshTree, bumpPdf } = useProject()
  const ui = useUI()
  const [busy, setBusy] = useState<string | null>(null)
  const [log, setLog] = useState<string>('')
  const [err, setErr] = useState<string | null>(null)

  if (!meta) return null
  const existing = new Set((tree?.companions ?? []).map((c) => c.code))

  const generate = async (code: string) => {
    if (!id) return
    setBusy(code); setLog(''); setErr(null)
    try {
      await api.translateInit(id, code)
      await new Promise<void>((resolve) => {
        subscribe(`/api/projects/${id}/translate-stream?lang=${code}`, (e) => {
          if (e.type === 'tool') setLog(`${e.name} · ${e.detail}`)
          else if (e.type === 'preamble_adapted') setLog(`已按 ${e.engine} 适配 preamble`)
          else if (e.type === 'compile') setLog(`编译 ${e.compile.variantLabel}：${e.compile.ok ? '通过' : `${e.compile.errors.length} 个错误`}`)
          else if (e.type === 'autofix') setLog(`自动修复第 ${e.attempt} 轮…`)
          else if (e.type === 'error') setErr(e.message)
          else if (e.type === 'done') resolve()
        }, () => resolve())
      })
      await refreshTree(); bumpPdf()
      ui.set('companionLang', code); ui.set('showCompanion', true)
    } catch (e) { setErr((e as Error).message) } finally { setBusy(null) }
  }

  const toggleCompanion = async (code: string, on: boolean) => {
    const next = on
      ? [...meta.languages.companions, code]
      : meta.languages.companions.filter((c) => c !== code)
    await patch({ languages: { ...meta.languages, companions: next } })
  }

  return (
    <>
      <div className="field">
        <label>{t('settings.paperLang')}</label>
        <select value={meta.languages.paper}
                onChange={(e) => void patch({ languages: { ...meta.languages, paper: e.target.value } })}>
          {languages.map((l) => <option key={l.code} value={l.code}>{l.label}</option>)}
        </select>
      </div>

      <div className="field">
        <label>{t('settings.chatLang')}</label>
        <select value={meta.languages.chat}
                onChange={(e) => void patch({ languages: { ...meta.languages, chat: e.target.value } })}>
          <option value="auto">{t('settings.chatAuto')}</option>
          {languages.map((l) => <option key={l.code} value={l.code}>{l.label}</option>)}
        </select>
      </div>

      <div className="field">
        <label>{t('settings.uiLang')}</label>
        <select value={ui.uiLanguage}
                onChange={(e) => ui.set('uiLanguage', e.target.value as 'zh-Hans' | 'en')}>
          <option value="zh-Hans">简体中文</option>
          <option value="en">English</option>
        </select>
      </div>

      <div className="field">
        <label>{t('settings.companions')}</label>
        <span className="hint">{t('settings.companionsHint')}</span>
      </div>

      {err && <div className="badge err" style={{ marginBottom: 8 }}>{err}</div>}
      {busy && <div className="event-line" style={{ marginBottom: 8 }}>
        <span className="spinner" /> {t('settings.generating')} {log}
      </div>}

      {languages.filter((l) => l.code !== meta.languages.paper).map((l) => {
        const enabled = meta.languages.companions.includes(l.code)
        const built = existing.has(l.code)
        return (
          <div className="lang-row" key={l.code}>
            <input type="checkbox" checked={enabled}
                   onChange={(e) => void toggleCompanion(l.code, e.target.checked)} />
            <div style={{ flex: 1, minWidth: 0 }}>
              <div>{l.label} {l.rtl && <span className="badge">{t('settings.rtl')}</span>}</div>
              {l.fonts_hint && enabled && (
                <div className="hint" style={{ marginTop: 2 }}>{t('settings.fontsHint')}：{l.fonts_hint}</div>
              )}
            </div>
            <span className="badge">{l.engine}</span>
            {enabled && (built
              ? <span className="badge ok">✓ main.{l.code}.tex</span>
              : <button className="btn sm" disabled={!!busy} onClick={() => void generate(l.code)}>
                  {t('settings.generate')}
                </button>)}
          </div>
        )
      })}
    </>
  )
}
