import { once } from 'node:events'

interface Target {
  type: string
  url: string
  webSocketDebuggerUrl: string
}

interface Reply {
  error?: { message: string }
  id: number
  result: unknown
}

export class CoverageSession extends EventTarget {
  private readonly closed = new AbortController()
  private id = 0
  private readonly socket: WebSocket

  private constructor(socket: WebSocket) {
    super()
    this.socket = socket
    socket.addEventListener('close', () => this.closed.abort())
    socket.addEventListener('message', ({ data }) => {
      const reply: Reply = JSON.parse(data)
      this.dispatchEvent(new CustomEvent(String(reply.id), { detail: reply }))
    })
  }

  static async connect(endpoint: string, orchestrator: string): Promise<CoverageSession> {
    const url = new URL('/json/list', endpoint)
    url.protocol = 'http:'
    const response = await fetch(url)
    if (!response.ok) throw new Error(`Chrome target listing failed with ${response.status}`)
    const targets: Target[] = await response.json()
    const page = targets.find((target) => target.type === 'page' && target.url === orchestrator)
    if (!page) throw new Error(`No canvas page matches ${orchestrator}`)
    const socket = new WebSocket(page.webSocketDebuggerUrl)
    await new Promise<void>((resolve, reject) => {
      socket.addEventListener('open', () => resolve(), { once: true })
      socket.addEventListener('error', () => reject(new Error('Could not connect to Chrome')), { once: true })
    })
    return new CoverageSession(socket)
  }

  close(): void {
    this.socket.close()
  }

  async send(method: string, params: unknown): Promise<unknown> {
    const id = ++this.id
    this.socket.send(JSON.stringify({ id, method, params }))
    const [event] = await once(this, String(id), { signal: this.closed.signal })
    const reply: Reply = event.detail
    if (reply.error) throw new Error(reply.error.message)
    return reply.result
  }
}
