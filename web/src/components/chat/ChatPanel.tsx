import { useEffect, useRef, useState } from 'react'
import { Trans, useTranslation } from 'react-i18next'
import { useChat, type Turn } from '../../store/chat'
import { hasToken } from '../../api/client'
import { useProject } from '../../store/project'
import ModelPicker from './ModelPicker'
import type { Block } from '../../types'
import Markdown from './Markdown'
import SolidifyDialog from './SolidifyDialog'

export default function ChatPanel() {
  const { t } = useTranslation()
  const projectId = useProject((s) => s.id)
  const c = useChat()
  const [text, setText] = useState('')
  const [solidify, setSolidify] = useState(false)
  const logRef = useRef<HTMLDivElement>(null)
  const taRef = useRef<HTMLTextAreaElement>(null)
  // 公网部署未带 token 时：可以浏览、翻历史、走导览，但发不了 agent 回合
  const locked = !hasToken()

  useEffect(() => { if (projectId) void c.init(projectId) }, [projectId]) // eslint-disable-line
  useEffect(() => {
    const el = logRef.current
    if (el) el.scrollTop = el.scrollHeight
  }, [c.blocks, c.turns.length, c.approvals.length])

  // 输入框跟着内容长高，不用手动拖
  useEffect(() => {
    const ta = taRef.current
    if (!ta) return
    ta.style.height = 'auto'
    ta.style.height = `${Math.min(ta.scrollHeight, 240)}px`
  }, [text])

  const send = () => {
    const v = text.trim()
    if (!v || c.streaming || locked) return
    setText('')
    void c.send(v)
  }

  // 正在跑的这一轮就是 turns 的最后一项，blocks 单独拿出来实时渲染
  const done = c.streaming ? c.turns.slice(0, -1) : c.turns
  const live: Turn | null = c.streaming ? c.turns[c.turns.length - 1] ?? { blocks: [] } : null

  return (
    <div className="pane chat">
      <div className="pane-head">
        <div className="seg sm" data-tour="chat-mode">
          <button className={c.mode === 'write' ? 'on' : ''} onClick={() => c.setMode('write')}>
            {t('chat.modeWrite')}
          </button>
          <button className={c.mode === 'ask' ? 'on' : ''} onClick={() => c.setMode('ask')}>
            {t('chat.modeAsk')}
          </button>
        </div>
        <span style={{ flex: 1 }} />
        <button className="btn sm ghost" data-tour="solidify" disabled={c.turns.length === 0}
                title={c.turns.length === 0 ? t('chat.solidifyEmpty') : undefined}
                onClick={() => setSolidify(true)}>✦ {t('chat.solidify')}</button>
        <button className="btn sm ghost" onClick={() => void c.newChat()}>+ {t('chat.newChat')}</button>
      </div>

      <div className="chat-log" ref={logRef}>
        {c.turns.length === 0 && !c.streaming && (
          <div className="chat-empty">
            <h3>{t('chat.emptyTitle')}</h3>
            <Trans i18nKey="chat.emptyBody" components={{ b: <b />, br: <br /> }} />
          </div>
        )}

        {done.map((turn, i) => <TurnView key={i} turn={turn} />)}
        {live && <TurnView turn={{ user: live.user, blocks: c.blocks }} />}

        {c.compiles.length > 0 && (
          <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
            {c.compiles.map((cc) => (
              <span key={cc.variantLabel} className={`badge ${cc.ok ? 'ok' : 'err'}`}>
                {cc.variantLabel}: {cc.ok ? t('compile.ok') : t('compile.errors', { n: cc.errors.length })}
              </span>
            ))}
          </div>
        )}

        {c.citationWarning && (
          <div className="approval" style={{ borderColor: 'var(--danger)' }}>
            <b>⚠ {t('chat.citationWarn')}</b>
            <div className="desc" style={{ marginTop: 4 }}>{c.citationWarning}</div>
          </div>
        )}

        {c.approvals.map((a) => (
          <div key={a.id} className="approval">
            <b>{t('chat.approvalTitle')}</b>
            <div className="cmd">{a.command}</div>
            {a.detail && <div className="desc">{a.detail}</div>}
            <div style={{ display: 'flex', gap: 8, marginTop: 8, flexWrap: 'wrap' }}>
              <button className="btn sm primary" onClick={() => void c.resolve(a.id, 'allow')}>
                {t('chat.allow')}
              </button>
              <button className="btn sm" title={t('chat.allowRunHint')}
                      onClick={() => void c.resolve(a.id, 'allow_run')}>
                {t('chat.allowRun')}
              </button>
              <button className="btn sm" onClick={() => void c.resolve(a.id, 'deny')}>
                {t('chat.deny')}
              </button>
            </div>
          </div>
        ))}

        {c.streaming && c.blocks.length === 0 && (
          <div className="event-line"><span className="spinner" /> {t('chat.thinking')}</div>
        )}
      </div>

      <div className="chat-input">
        {locked && <div className="token-lock">{t('chat.tokenLock')}</div>}
        {c.context.map((cx, i) => (
          <div key={i} className="context-chip">
            <span className="txt">{cx.source ? `[${cx.source}] ` : ''}{cx.text}</span>
            <span style={{ flex: 1 }} />
            <button className="icon-btn" style={{ width: 18, height: 18, fontSize: 12 }}
                    onClick={() => c.dropContext(i)}>×</button>
          </div>
        ))}
        <textarea
          ref={taRef} value={text} rows={2} disabled={locked}
          placeholder={locked ? t('chat.tokenLockShort') : t('chat.placeholder')}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) { e.preventDefault(); send() }
          }}
        />
        {/* 模型/思考/终端单独一行 —— 对话栏只有三百来宽，
            跟发送按钮挤在一起三个下拉全被截成省略号 */}
        <div className="row controls"><ModelPicker /></div>
        <div className="row">
          <span style={{ flex: 1, fontSize: 11, color: 'var(--faint)' }}>⌘↵</span>
          {c.streaming
            ? <button className="btn sm" onClick={() => void c.stop()}>■ {t('chat.stop')}</button>
            : <button className="btn sm primary" onClick={send} disabled={locked || !text.trim()}>
                {t('chat.send')}
              </button>}
        </div>
      </div>

      {solidify && <SolidifyDialog onClose={() => setSolidify(false)} />}
    </div>
  )
}

function TurnView({ turn }: { turn: Turn }) {
  return (
    <div className="turn">
      {turn.user && (
        <div className="msg-user">
          {turn.user.context.map((cx, i) => (
            <div key={i} className="quoted">{cx.source ? `${cx.source} · ` : ''}{cx.text}</div>
          ))}
          {turn.user.text}
        </div>
      )}
      {group(turn.blocks).map((g, i) =>
        Array.isArray(g)
          ? <div key={i} className="tool-row">{g.map((b, k) => (
              <span key={k} className="tool-chip" title={b.detail}>
                {b.name}{b.detail ? <em> {b.detail}</em> : null}
              </span>
            ))}</div>
          : <BlockView key={i} b={g} />,
      )}
    </div>
  )
}

type ToolBlock = Extract<Block, { type: 'tool' }>

/** 连续的工具调用挤成一行 —— 十几个竖排的芯片把回答都推到屏幕外了 */
function group(blocks: Block[]): (Block | ToolBlock[])[] {
  const out: (Block | ToolBlock[])[] = []
  for (const b of blocks) {
    if (b.type === 'tool') {
      const last = out[out.length - 1]
      if (Array.isArray(last)) last.push(b)
      else out.push([b])
    } else out.push(b)
  }
  return out
}

function BlockView({ b }: { b: Block }) {
  if (b.type === 'text') return <div className="msg-assistant"><Markdown>{b.text}</Markdown></div>
  if (b.type === 'event') return <div className={`event-line${b.kind === 'error' ? ' err' : ''}`}>{b.text}</div>
  return null
}
