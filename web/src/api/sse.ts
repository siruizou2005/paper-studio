import type { SSEEvent } from '../types'

/**
 * 订阅后台任务的事件流。
 *
 * 后端的运行中心会先回放已有事件再转直播，所以刷新页面重连后能拿到完整过程 ——
 * 这也是为什么这里不做本地缓存：真相在服务端。
 */
export function subscribe(
  url: string,
  onEvent: (e: SSEEvent) => void,
  onEnd?: (err?: Error) => void,
): () => void {
  const ctrl = new AbortController()

  ;(async () => {
    try {
      const token = localStorage.getItem('ps.token') || ''
      const r = await fetch(url, {
        signal: ctrl.signal,
        headers: token ? { 'x-access-token': token } : undefined,
      })
      if (!r.ok || !r.body) throw new Error(`SSE ${r.status}`)

      const reader = r.body.getReader()
      const dec = new TextDecoder()
      let buf = ''
      for (;;) {
        const { done, value } = await reader.read()
        if (done) break
        buf += dec.decode(value, { stream: true })
        // 事件之间用空行分隔
        let idx: number
        while ((idx = buf.indexOf('\n\n')) >= 0) {
          const frame = buf.slice(0, idx)
          buf = buf.slice(idx + 2)
          for (const line of frame.split('\n')) {
            if (!line.startsWith('data: ')) continue
            try { onEvent(JSON.parse(line.slice(6)) as SSEEvent) } catch { /* 跳过坏帧 */ }
          }
        }
      }
      onEnd?.()
    } catch (e) {
      if ((e as Error).name !== 'AbortError') onEnd?.(e as Error)
      else onEnd?.()
    }
  })()

  return () => ctrl.abort()
}
