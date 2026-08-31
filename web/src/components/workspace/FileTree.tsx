import { useState } from 'react'
import type { TreeNode } from '../../types'

const ICON: Record<string, string> = {
  tex: '¶', bib: '❝', sty: '§', cls: '§', pdf: '▤',
  png: '▣', jpg: '▣', jpeg: '▣', svg: '▣', csv: '▦', md: '≡',
}

function Node({ node, depth, active, mainTex, onOpen }: {
  node: TreeNode; depth: number; active: string | null; mainTex: string; onOpen: (p: string) => void
}) {
  const [open, setOpen] = useState(depth < 1)
  const pad = { paddingLeft: 8 + depth * 12 }

  if (node.type === 'dir') {
    return (
      <>
        <div className="tree-item dir" style={pad} onClick={() => setOpen(!open)}>
          <span className="caret">{open ? '▾' : '▸'}</span>
          <span className="nm">{node.name}</span>
        </div>
        {open && node.children?.map((c) => (
          <Node key={c.path} node={c} depth={depth + 1} active={active} mainTex={mainTex} onOpen={onOpen} />
        ))}
      </>
    )
  }

  const ext = node.name.split('.').pop()?.toLowerCase() ?? ''
  return (
    <div className={`tree-item${active === node.path ? ' active' : ''}`} style={pad}
         onClick={() => onOpen(node.path)} title={node.path}>
      <span className="caret" />
      <span className="ico">{ICON[ext] ?? '·'}</span>
      <span className="nm">{node.name}</span>
      {node.path === mainTex
        ? <span className="tag">main</span>
        : node.size != null && <span className="size">{fmt(node.size)}</span>}
    </div>
  )
}

const fmt = (b: number) => (b < 1024 ? `${b}B` : b < 1024 * 1024 ? `${Math.round(b / 1024)}K` : `${(b / 1048576).toFixed(1)}M`)

export default function FileTree({ tree, active, mainTex, onOpen }: {
  tree: TreeNode[]; active: string | null; mainTex: string; onOpen: (p: string) => void
}) {
  return (
    <div className="tree">
      {tree.map((n) => (
        <Node key={n.path} node={n} depth={0} active={active} mainTex={mainTex} onOpen={onOpen} />
      ))}
    </div>
  )
}
