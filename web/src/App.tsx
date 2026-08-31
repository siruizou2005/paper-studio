import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import Welcome from './components/onboarding/Welcome'
import ProjectsHome from './components/home/ProjectsHome'
import Workspace from './components/workspace/Workspace'
import { useProject } from './store/project'
import { useTour } from './store/tour'
import { useUI } from './store/ui'

/** 极简路由：/ 是首页，/p/<id> 是工作区。地址栏可分享、可刷新。 */
function useRoute() {
  const [path, setPath] = useState(window.location.pathname)
  useEffect(() => {
    const on = () => setPath(window.location.pathname)
    window.addEventListener('popstate', on)
    return () => window.removeEventListener('popstate', on)
  }, [])
  const go = (p: string) => { window.history.pushState({}, '', p); setPath(p) }
  return { path, go }
}

export default function App() {
  const { path, go } = useRoute()
  const { i18n } = useTranslation()
  const uiLanguage = useUI((s) => s.uiLanguage)
  const open = useProject((s) => s.open)
  const welcomeDone = useTour((s) => s.welcomeDone)
  const helpOpen = useTour((s) => s.helpOpen)
  const projectId = useProject((s) => s.id)

  useEffect(() => { void i18n.changeLanguage(uiLanguage) }, [uiLanguage, i18n])

  const m = path.match(/^\/p\/([^/]+)/)
  const id = m ? decodeURIComponent(m[1]) : null

  useEffect(() => { if (id && id !== projectId) void open(id) }, [id, projectId, open])

  return (
    <>
      {id
        ? <Workspace onHome={() => go('/')} />
        : <ProjectsHome onOpen={(pid) => go(`/p/${encodeURIComponent(pid)}`)} />}
      {/* 首次访问的欢迎向导盖在最上面；后来点「?」也是它，只是跳过选语言那步 */}
      {(!welcomeDone || helpOpen) && <Welcome mode={welcomeDone ? 'help' : 'first'} />}
    </>
  )
}
