import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useProject } from '../../store/project'
import { useTour } from '../../store/tour'
import { useUI } from '../../store/ui'

type Lang = 'zh-Hans' | 'en'

/**
 * 欢迎向导：选语言 → 说清楚这是什么 → 交给聚光灯导览。
 * mode='help' 是后来点「?」重看的，语言已经选过，直接从介绍开始。
 */
export default function Welcome({ mode }: { mode: 'first' | 'help' }) {
  const { t, i18n } = useTranslation()
  const ui = useUI()
  const tour = useTour()
  const inWorkspace = useProject((s) => !!s.id)
  const [step, setStep] = useState(mode === 'help' ? 1 : 0)

  const pick = (l: Lang) => {
    ui.set('uiLanguage', l)
    void i18n.changeLanguage(l)
    setStep(1)
  }

  const close = () => {
    tour.finishWelcome()
    tour.closeHelp()
  }

  // 点完就直接开讲：在哪个页面就讲哪一段
  const startTour = () => {
    close()
    tour.start(inWorkspace ? 'work' : 'home')
  }

  return (
    <div className="wel-mask" onClick={mode === 'help' ? close : undefined}>
      <div className="wel" onClick={(e) => e.stopPropagation()}>
        <div className="logo-mark">¶</div>

        {step === 0 && (
          <>
            <h1>Paper Studio</h1>
            <p className="wel-sub">{t('welcome.pickLang')}</p>
            <div className="wel-langs">
              <button onClick={() => pick('zh-Hans')}>
                <b>简体中文</b><span>界面与助手回复默认中文</span>
              </button>
              <button onClick={() => pick('en')}>
                <b>English</b><span>Interface and assistant replies in English</span>
              </button>
            </div>
            <p className="hint" style={{ marginTop: 14 }}>{t('welcome.pickLangHint')}</p>
          </>
        )}

        {step === 1 && (
          <>
            <h1>{t('welcome.whatTitle')}</h1>
            <div className="wel-feats">
              {(['f1', 'f2', 'f3'] as const).map((f, i) => (
                <div key={f} className="wel-feat">
                  <span className="wel-feat-ico">{['¶', '✦', '⚙'][i]}</span>
                  <div>
                    <b>{t(`welcome.${f}t`)}</b>
                    <p>{t(`welcome.${f}b`)}</p>
                  </div>
                </div>
              ))}
            </div>
          </>
        )}

        {step === 2 && (
          <>
            <h1>{t('welcome.readyTitle')}</h1>
            <p className="wel-sub">
              {inWorkspace ? t('welcome.readyBody') : t('welcome.readyBodyHome')}
            </p>
          </>
        )}

        <div className="wel-foot">
          <div className="tour-dots">
            {[0, 1, 2].map((i) => (
              <span key={i} className={i === step ? 'on' : i < step ? 'past' : ''} />
            ))}
          </div>
          <span style={{ flex: 1 }} />
          {step > 0 && (
            <button className="btn sm" onClick={() => setStep(step - 1)}>{t('welcome.back')}</button>
          )}
          {step === 1 && (
            <button className="btn sm primary" onClick={() => setStep(2)}>{t('welcome.next')}</button>
          )}
          {step === 2 && (
            <>
              <button className="btn sm ghost" onClick={close}>{t('welcome.later')}</button>
              <button className="btn sm primary" onClick={startTour}>{t('welcome.startTour')}</button>
            </>
          )}
        </div>
      </div>
    </div>
  )
}
