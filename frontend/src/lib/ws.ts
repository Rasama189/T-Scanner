// Unica connessione con il programma locale: comandi (RPC) e aggiornamenti in tempo reale.
type Listener = (data: any) => void

class Link {
  private ws: WebSocket | null = null
  private seq = 0
  private pending = new Map<number, { res: (v: any) => void; rej: (e: Error) => void }>()
  private listeners = new Map<string, Set<Listener>>()
  private queue: string[] = []
  connected = false

  connect() {
    const proto = location.protocol === 'https:' ? 'wss' : 'ws'
    const ws = new WebSocket(`${proto}://${location.host}/ws`)
    this.ws = ws
    ws.onopen = () => {
      this.connected = true
      this.emit('_link', true)
      for (const m of this.queue.splice(0)) ws.send(m)
    }
    ws.onclose = () => {
      this.connected = false
      this.emit('_link', false)
      for (const p of this.pending.values()) p.rej(new Error('Programma non raggiungibile'))
      this.pending.clear()
      setTimeout(() => this.connect(), 1500)
    }
    ws.onmessage = (ev) => {
      const msg = JSON.parse(ev.data)
      if (msg.type === 'rpc') {
        const p = this.pending.get(msg.id)
        if (!p) return
        this.pending.delete(msg.id)
        msg.ok ? p.res(msg.result) : p.rej(new Error(msg.error))
        return
      }
      this.emit(msg.type, msg.data)
    }
  }

  call<T = any>(cmd: string, args: Record<string, any> = {}): Promise<T> {
    const id = ++this.seq
    const txt = JSON.stringify({ id, cmd, args })
    return new Promise<T>((res, rej) => {
      this.pending.set(id, { res, rej })
      if (this.ws && this.ws.readyState === WebSocket.OPEN) this.ws.send(txt)
      else this.queue.push(txt)
    })
  }

  on(type: string, fn: Listener) {
    if (!this.listeners.has(type)) this.listeners.set(type, new Set())
    this.listeners.get(type)!.add(fn)
    return () => {
      this.listeners.get(type)!.delete(fn)
    }
  }

  private emit(type: string, data: any) {
    this.listeners.get(type)?.forEach((fn) => fn(data))
  }
}

export const link = new Link()
