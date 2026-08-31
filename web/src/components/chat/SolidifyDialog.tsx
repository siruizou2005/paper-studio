import { useMemo, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useChat } from '../../store/chat'
import SkillEditor, { type SkillDraft } from '../settings/SkillEditor'

/**
 * 「把这次对话里的纠正固化成写作规范」。
 *
 * 你在对话里反复说「别用被动语态」「表格要 booktabs」「不要写 In this paper we」，
 * 这些纠正每开一个新对话就丢了。这里把它们抽出来变成一条常驻规范，
 * 以后每轮都生效。
 *
 * 抽取只用你自己说过的话 —— 不额外调模型，你看到什么就是什么，然后自己改。
 */
export default function SolidifyDialog({ onClose }: { onClose: () => void }) {
  const { t } = useTranslation()
  const turns = useChat((s) => s.turns)
  const [step, setStep] = useState<'pick' | 'edit'>('pick')

  // 纠正就是你自己说过的话。第一句通常是任务描述，之后的才是"不对，应该…"，
  // 所以跳过第一轮，只拿后续的用户发言。
  const hints = useMemo(
    () => turns.slice(1).map((tn) => tn.user?.text?.trim()).filter((x): x is string => !!x && x.length > 6),
    [turns],
  )

  // 默认全选 —— 打开这个对话框的人已经知道自己纠正过什么了
  const [picked, setPicked] = useState<boolean[]>(() => hints.map(() => true))

  const draft: SkillDraft = {
    name: 'my-writing-rules',
    description:
      '我个人的写作偏好与反复纠正过的规则。写作和修改本论文时始终遵循这些约定。',
    body: [
      '# 我的写作规范',
      '',
      '以下是我在实际写作中反复强调过的要求，请始终遵守。',
      '',
      ...hints.filter((_, i) => picked[i]).map((h) => `- ${h.slice(0, 400).replace(/\n+/g, ' ')}`),
      '',
      '（在这里补充你自己的规则，每条一行。）',
    ].join('\n'),
    meta: { default_mode: 'resident', guide: '遵循我个人的写作偏好' },
    layer: 'project',
  }

  if (step === 'edit') {
    return <SkillEditor draft={draft} onClose={onClose} />
  }

  return (
    <div className="overlay" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()}>
        <h2 style={{ margin: '0 0 6px', fontSize: 16 }}>{t('chat.solidify')}</h2>
        <div className="desc" style={{ marginBottom: 14 }}>
          勾选想固化的内容，下一步可以自由编辑。存成「常驻」后每轮都会生效。
        </div>

        <div style={{ maxHeight: '46vh', overflow: 'auto', marginBottom: 14 }}>
          {hints.length === 0
            ? <div className="empty">这个对话里还没有可提取的纠正</div>
            : hints.map((h, i) => (
              <label key={i} className="card" style={{ display: 'block', cursor: 'pointer' }}>
                <div className="card-head">
                  <input type="checkbox" checked={picked[i]}
                         onChange={() => setPicked((p) => p.map((v, k) => (k === i ? !v : v)))} />
                  <span className="desc" style={{ flex: 1 }}>{h.length > 160 ? h.slice(0, 160) + '…' : h}</span>
                </div>
              </label>
            ))}
        </div>

        <div style={{ display: 'flex', gap: 8, justifyContent: 'flex-end' }}>
          <button className="btn" onClick={onClose}>{t('app.cancel')}</button>
          <button className="btn primary" onClick={() => setStep('edit')}>下一步 →</button>
        </div>
      </div>
    </div>
  )
}
