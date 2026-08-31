import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../../api/client'
import { useProject } from '../../store/project'
import { useUI } from '../../store/ui'
import type { VersionDiff } from '../../types'

export default function VersionsDrawer() {
  const { t } = useTranslation()
  const ui = useUI()
  const { versions, id, refreshVersions, refreshTree, bumpPdf } = useProject()
  const [diff, setDiff] = useState<VersionDiff | null>(null)
  const [sel, setSel] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const show = async (vid: string) => {
    if (!id) return
    setSel(vid); setDiff(null)
    setDiff(await api.versionDiff(id, vid))
  }

  // 打开就直接展示最新一版的改动 —— 空着右半边还要人再点一下没有道理
  useEffect(() => {
    if (!sel && versions.length) void show(versions[0].id)
  }, [versions.length]) // eslint-disable-line react-hooks/exhaustive-deps

  const restore = async (vid: string) => {
    if (!id || !confirm(t('versions.restoreConfirm', { id: vid }))) return
    setBusy(true)
    try {
      await api.restore(id, vid)
      await refreshVersions(); await refreshTree(); bumpPdf()
    } finally { setBusy(false) }
  }

  return (
    <div className="overlay" onClick={() => ui.set('versionsOpen', false)}>
      <div className="drawer" onClick={(e) => e.stopPropagation()}>
        <div className="drawer-head">
          <h2>{t('versions.title')}</h2>
          <span style={{ flex: 1 }} />
          <button className="btn" onClick={() => ui.set('versionsOpen', false)}>{t('app.close')}</button>
        </div>

        <div style={{ display: 'flex', flex: 1, minHeight: 0 }}>
          <div className="ver-list">
            {versions.map((v) => (
              <div key={v.id} className={`ver-item${sel === v.id ? ' active' : ''}`}
                   onClick={() => void show(v.id)}>
                <div className="ver-row">
                  <b>{v.id}</b>
                  <span className="badge">{v.source}</span>
                  <span style={{ flex: 1 }} />
                  <span className="ver-time">{t('versions.files', { n: v.fileCount })}</span>
                </div>
                <div className="ver-msg">{v.message}</div>
                <div className="ver-time">{new Date(v.createdAt).toLocaleString()}</div>
              </div>
            ))}
            {versions.length === 0 && <div className="empty">{t('versions.none')}</div>}
          </div>

          <div className="drawer-body" style={{ flex: 1 }}>
            {!diff && sel && <div className="empty"><span className="spinner" /></div>}
            {!diff && !sel && <div className="empty">{t('versions.pick')}</div>}
            {diff && (
              <>
                <div style={{ display: 'flex', gap: 8, alignItems: 'center', marginBottom: 12 }}>
                  <b>{diff.version.id}</b>
                  {diff.prev && <span className="badge">← {diff.prev}</span>}
                  <span style={{ flex: 1 }} />
                  <button className="btn sm" disabled={busy} onClick={() => void restore(diff.version.id)}>
                    {busy ? <span className="spinner" /> : '↺'} {t('versions.restore')}
                  </button>
                </div>

                {diff.files.length === 0 && <div className="empty">{t('versions.noDiff')}</div>}

                {diff.files.map((f) => (
                  <div className="diff-file" key={f.file}>
                    <div className="diff-file-head">
                      <span>{f.file}</span>
                      <span className={`badge ${f.status === 'added' ? 'ok' : f.status === 'deleted' ? 'err' : ''}`}>
                        {t(`versions.${f.status}`)}
                      </span>
                      {f.added != null && <span className="badge ok">+{f.added}</span>}
                      {f.removed != null && <span className="badge err">−{f.removed}</span>}
                      {f.binary && <span className="badge">{t('versions.binary')}</span>}
                    </div>
                    {f.hunks?.map((h, i) => (
                      <div key={i} style={{ borderTop: i ? '1px solid var(--line)' : undefined }}>
                        {h.lines.map((l, k) => (
                          <div key={k} className={`diff-line${l.t === '+' ? ' add' : l.t === '-' ? ' del' : ''}`}>
                            {l.t}{l.text}
                          </div>
                        ))}
                      </div>
                    ))}
                  </div>
                ))}
              </>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}
