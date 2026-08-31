import i18n from 'i18next'
import { initReactI18next } from 'react-i18next'
import en from './locales/en.json'
import zhHans from './locales/zh-Hans.json'

const stored = (() => {
  try { return JSON.parse(localStorage.getItem('ps.ui') || '{}')?.state?.uiLanguage } catch { return null }
})()

void i18n.use(initReactI18next).init({
  resources: { en: { translation: en }, 'zh-Hans': { translation: zhHans } },
  lng: stored || 'zh-Hans',
  fallbackLng: 'en',
  interpolation: { escapeValue: false },
})

export default i18n
