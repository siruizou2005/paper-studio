import { useTranslation } from 'react-i18next'
import { useProject } from '../../store/project'
import Dropdown, { type DropOption } from '../ui/Dropdown'

/**
 * 模型 / 思考强度 / 终端权限，放在输入框下面这一行 ——
 * 这三样都是写作过程中会临时改的决定（这段要不要换 Pro 慢慢想、
 * 这轮要不要让它随便跑脚本），不该埋进设置面板的二级菜单。
 */
export default function ModelPicker() {
  const { t } = useTranslation()
  const { meta, models, patch } = useProject()
  if (!meta) return null

  const modelOpts: DropOption[] = models.map((m) => ({
    value: m.id, label: m.label, hint: m.hint,
    tag: m.hackathonOk ? undefined : t('settings.belowRule'),
  }))
  // 设置里手填过自定义 id 时也得能显示
  if (!models.some((m) => m.id === meta.model.id)) {
    modelOpts.unshift({ value: meta.model.id, label: meta.model.id, hint: t('settings.customModel') })
  }

  const effortOpts: DropOption[] = [
    { value: '', label: t('settings.effortAuto'), hint: t('settings.effortAutoHint') },
    { value: 'low', label: t('settings.effortLow'), hint: t('settings.effortLowHint') },
    { value: 'medium', label: t('settings.effortMid'), hint: t('settings.effortMidHint') },
    { value: 'high', label: t('settings.effortHigh'), hint: t('settings.effortHighHint') },
  ]

  const shellOpts: DropOption[] = [
    { value: 'ask', label: t('settings.shellAsk'), hint: t('settings.shellAskHint') },
    { value: 'auto', label: t('settings.shellAuto'), hint: t('settings.shellAutoHint') },
    { value: 'off', label: t('settings.shellOff'), hint: t('settings.shellOffHint') },
  ]

  return (
    <>
      <Dropdown value={meta.model.id} options={modelOpts} title={t('settings.model')}
                onChange={(v) => void patch({ model: { ...meta.model, id: v } })} />
      <Dropdown value={meta.model.effort ?? ''} options={effortOpts} title={t('settings.effortHint')}
                onChange={(v) => void patch({ model: { ...meta.model, effort: v || null } })} />
      <Dropdown value={meta.shellPolicy} options={shellOpts} title={t('settings.shell')}
                onChange={(v) => void patch({ shellPolicy: v })} />
    </>
  )
}
