import { create } from 'zustand'
import { api } from '../api/client'
import { subscribe } from '../api/sse'
import type { Block, ChatSummary, ContextBlock, Mode, SSEEvent } from '../types'
import { useProject } from './project'

/** 一个回合：用户说的话 + 助手这一轮产出的 blocks。
 *  之前只存了 assistant 的 blocks，界面上看不到自己问了什么。 */
export interface Turn {
  user?: { text: string; mode: Mode; context: ContextBlock[] }
  blocks: Block[]
}

export interface PendingApproval {
  id: string; tool: string; command: string; detail: string; at: string
}

interface Live {
  blocks: Block[]
  streaming: boolean
  compiles: { variantLabel: string; ok: boolean; pdf: boolean; errors: unknown[] }[]
  approvals: PendingApproval[]
  citationWarning: string | null
}

interface ChatState extends Live {
  chats: ChatSummary[]
  chatId: string | null
  turns: Turn[]               // 已完成的回合（含用户消息）
  mode: Mode
  context: ContextBlock[]
  unsub: (() => void) | null

  init: (projectId: string) => Promise<void>
  selectChat: (cid: string) => Promise<void>
  newChat: () => Promise<void>
  send: (text: string) => Promise<void>
  stop: () => Promise<void>
  resolve: (id: string, decision: 'allow' | 'deny' | 'allow_run') => Promise<void>
  setMode: (m: Mode) => void
  addContext: (c: ContextBlock) => void
  dropContext: (i: number) => void
  attach: () => void          // 重新订阅（刷新页面后恢复进行中的回合）
}

const empty: Live = { blocks: [], streaming: false, compiles: [], approvals: [], citationWarning: null }

export const useChat = create<ChatState>((set, get) => ({
  ...empty,
  chats: [], chatId: null, turns: [], mode: 'write', context: [], unsub: null,

  init: async (projectId) => {
    const chats = await api.listChats(projectId)
    if (chats.length) {
      set({ chats })
      await get().selectChat(chats[0].id)
    } else {
      set({ chats })
      await get().newChat()
    }
  },

  selectChat: async (cid) => {
    const pid = useProject.getState().id!
    get().unsub?.()
    const chat = await api.getChat(pid, cid)
    // 按时间顺序合并：用户消息开一个新回合，随后的 assistant blocks 挂进去
    const turns: Turn[] = []
    for (const m of chat.messages) {
      if (m.role === 'user') {
        turns.push({
          user: { text: m.text ?? '', mode: m.mode ?? 'write', context: m.context ?? [] },
          blocks: [],
        })
      } else if (m.blocks?.length) {
        if (!turns.length) turns.push({ blocks: [] })
        turns[turns.length - 1].blocks.push(...m.blocks)
      }
    }
    set({ chatId: cid, turns, ...empty, unsub: null })
    if (chat.running) get().attach()
  },

  newChat: async () => {
    const pid = useProject.getState().id!
    const chat = await api.createChat(pid)
    set({ chats: [{ id: chat.id, title: chat.title, createdAt: chat.createdAt, updatedAt: chat.updatedAt, messageCount: 0 }, ...get().chats] })
    await get().selectChat(chat.id)
  },

  attach: () => {
    const pid = useProject.getState().id!
    const cid = get().chatId!
    get().unsub?.()
    set({ streaming: true })

    const push = (b: Block) => set((s) => ({ blocks: [...s.blocks, b] }))

    const unsub = subscribe(`/api/projects/${pid}/chats/${cid}/stream`, (e: SSEEvent) => {
      switch (e.type) {
        case 'delta': {
          const bs = get().blocks
          const last = bs[bs.length - 1]
          if (last?.type === 'text') {
            set({ blocks: [...bs.slice(0, -1), { type: 'text', text: last.text + e.text }] })
          } else push({ type: 'text', text: e.text })
          break
        }
        case 'tool': push({ type: 'tool', name: e.name, detail: e.detail }); break
        case 'autofix':
          push({ type: 'event', kind: 'autofix', text: `编译发现 ${e.errors} 个问题，自动修复中（第 ${e.attempt} 轮）…` })
          break
        case 'preamble_adapted':
          push({ type: 'event', kind: 'preamble', text: `已按 ${e.engine} 适配 preamble：注入 ${e.injected.join(' ')}` })
          break
        case 'compile':
          set((s) => ({ compiles: [...s.compiles.filter((c) => c.variantLabel !== e.compile.variantLabel), e.compile] }))
          useProject.getState().bumpPdf()
          break
        case 'version':
          useProject.getState().refreshVersions()
          useProject.getState().refreshTree()
          useProject.getState().refreshMeta()      // 顶栏的版本号
          useProject.getState().filesChanged()     // 编辑器重读当前文件
          push({ type: 'event', kind: 'version', text: `已存档 ${e.version.id}（${e.version.fileCount} 个文件）` })
          break
        case 'citation_warning': set({ citationWarning: e.message }); break
        case 'permission':
          set((s) => ({ approvals: [...s.approvals, { id: e.id, tool: e.tool, command: e.command, detail: e.detail, at: e.at }] }))
          break
        case 'permission_resolved':
          set((s) => ({ approvals: s.approvals.filter((a) => a.id !== e.id) }))
          break
        case 'error': push({ type: 'event', kind: 'error', text: e.message }); break
        case 'done':
          // 就算这一轮没存版本（比如只改了一个文件就结束），文件也可能变了
          useProject.getState().refreshTree()
          useProject.getState().filesChanged()
          set((s) => {
            const turns = [...s.turns]
            const last = turns[turns.length - 1]
            // 回合已经因为 send 建好了，把 blocks 落进去；意外没有就补一个
            if (last && !last.blocks.length) turns[turns.length - 1] = { ...last, blocks: s.blocks }
            else turns.push({ blocks: s.blocks })
            return { streaming: false, turns, blocks: [] }
          })
          break
      }
    }, () => set({ streaming: false }))

    set({ unsub })
  },

  send: async (text) => {
    const pid = useProject.getState().id!
    const cid = get().chatId!
    const { mode, context } = get()
    // 先把用户这句话放进回合列表，别等服务端回声
    set((s) => ({ ...empty, streaming: true, context: [], turns: [...s.turns, { user: { text, mode, context }, blocks: [] }] }))
    try {
      await api.sendMessage(pid, cid, { text, mode, context })
    } catch (e) {
      // 起回合就失败（最常见：公网部署未带 token）——把错误落进这一轮，别卡在 streaming
      set((s) => {
        const turns = [...s.turns]
        turns[turns.length - 1] = {
          ...turns[turns.length - 1],
          blocks: [{ type: 'event', kind: 'error', text: (e as Error).message }],
        }
        return { streaming: false, turns }
      })
      return
    }
    get().attach()
  },

  stop: async () => {
    const pid = useProject.getState().id!
    await api.abort(pid, get().chatId!)
    set({ streaming: false })
  },

  resolve: async (id, decision) => {
    await api.approve(id, decision)
    set((s) => ({ approvals: s.approvals.filter((a) => a.id !== id) }))
  },

  setMode: (m) => set({ mode: m }),
  addContext: (c) => set((s) => ({ context: [...s.context, c] })),
  dropContext: (i) => set((s) => ({ context: s.context.filter((_, k) => k !== i) })),
}))
