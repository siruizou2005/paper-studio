import React from 'react'
import { createRoot } from 'react-dom/client'
import App from './App'
import './i18n'
import './styles.css'
import 'katex/dist/katex.min.css'

// 首次访问用 ?token=xxx 带进来，存下后把它从地址栏抹掉 ——
// 免得用户去开 DevTools 敲 localStorage，也免得 token 一直留在地址栏里。
{
  const url = new URL(window.location.href)
  const t = url.searchParams.get('token')
  if (t) {
    try { localStorage.setItem('ps.token', t) } catch { /* 隐私模式下忽略 */ }
    url.searchParams.delete('token')
    window.history.replaceState({}, '', url.pathname + url.search + url.hash)
  }
}

createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>,
)
