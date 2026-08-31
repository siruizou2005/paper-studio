import { defaultKeymap, history, historyKeymap, indentWithTab } from '@codemirror/commands'
import { StreamLanguage } from '@codemirror/language'
import { stex } from '@codemirror/legacy-modes/mode/stex'
import { searchKeymap } from '@codemirror/search'
import { EditorState } from '@codemirror/state'
import { EditorView, keymap, lineNumbers, highlightActiveLine } from '@codemirror/view'
import { useEffect, useRef } from 'react'

/**
 * CodeMirror 6 + stex —— 和 Overleaf 同一套选择。
 * 划词后触发 onSelect，供「加入对话 / 解释此段」用。
 */
export default function EditorPane({ value, path, onChange, onSelect, onSave, gotoLine }: {
  value: string
  path: string | null
  onChange: (v: string) => void
  onSelect: (text: string, line: number, lineEnd: number) => void
  onSave: () => void
  /** n 是自增序号：同一行连点两次也要重新滚过去 */
  gotoLine?: { line: number; n: number } | null
}) {
  const host = useRef<HTMLDivElement>(null)
  const view = useRef<EditorView | null>(null)
  const cbs = useRef({ onChange, onSelect, onSave })
  cbs.current = { onChange, onSelect, onSave }
  // 程序化写入文档时置位，避免把「打开文件 / 恢复版本」当成用户编辑
  const syncing = useRef(false)

  useEffect(() => {
    if (!host.current) return
    const isTex = !path || /\.(tex|bib|sty|cls)$/i.test(path)

    const v = new EditorView({
      parent: host.current,
      state: EditorState.create({
        doc: value,
        extensions: [
          lineNumbers(),
          history(),
          highlightActiveLine(),
          EditorView.lineWrapping,
          ...(isTex ? [StreamLanguage.define(stex)] : []),
          keymap.of([
            { key: 'Mod-s', run: () => { cbs.current.onSave(); return true } },
            ...defaultKeymap, ...historyKeymap, ...searchKeymap, indentWithTab,
          ]),
          EditorView.updateListener.of((u) => {
            if (u.docChanged && !syncing.current) cbs.current.onChange(u.state.doc.toString())
            if (u.selectionSet) {
              const { from, to } = u.state.selection.main
              if (to > from) {
                cbs.current.onSelect(
                  u.state.doc.sliceString(from, to),
                  u.state.doc.lineAt(from).number,
                  u.state.doc.lineAt(to).number,
                )
              }
            }
          }),
        ],
      }),
    })
    view.current = v
    return () => { v.destroy(); view.current = null }
    // path 变了要重建（语言模式可能不同）
  }, [path]) // eslint-disable-line react-hooks/exhaustive-deps

  // 外部改了内容（切文件、恢复版本、agent 改完刷新）时同步进编辑器
  useEffect(() => {
    const v = view.current
    if (!v || v.state.doc.toString() === value) return
    syncing.current = true
    v.dispatch({ changes: { from: 0, to: v.state.doc.length, insert: value } })
    syncing.current = false
  }, [value])

  // PDF 里点一下反查过来的定位
  useEffect(() => {
    const v = view.current
    if (!v || !gotoLine) return
    const line = v.state.doc.line(Math.max(1, Math.min(gotoLine.line, v.state.doc.lines)))
    v.dispatch({
      selection: { anchor: line.from, head: line.to },
      effects: EditorView.scrollIntoView(line.from, { y: 'center' }),
    })
    v.focus()
  }, [gotoLine?.n]) // eslint-disable-line react-hooks/exhaustive-deps

  return <div ref={host} style={{ height: '100%', overflow: 'hidden' }} />
}
