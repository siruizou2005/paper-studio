import ReactMarkdown from 'react-markdown'
import rehypeKatex from 'rehype-katex'
import remarkGfm from 'remark-gfm'
import remarkMath from 'remark-math'
import { useProject } from '../../store/project'

/**
 * 助手回复的渲染。论文自己 \newcommand 的记号宏会传给 KaTeX，
 * 否则 agent 引用正文写 P_{\re}(s) 时会显示成一串生的 \re。
 */
export default function Markdown({ children }: { children: string }) {
  const macros = useProject((s) => s.macros)
  return (
    <div className="msg-assistant">
      <ReactMarkdown
        remarkPlugins={[remarkGfm, remarkMath]}
        rehypePlugins={[[rehypeKatex, { macros, throwOnError: false, strict: false }]]}
      >
        {children}
      </ReactMarkdown>
    </div>
  )
}
