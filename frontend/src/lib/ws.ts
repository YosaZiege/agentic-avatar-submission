import type { AgentEvent } from '../types'

type Handler = (event: AgentEvent) => void

export type ReviewMode = 'guided' | 'auto'
export type StepAction = 'hint' | 'fix' | 'verify' | 'finish' | 'check_user_fix' | 'focus_issue'

export class MentorSocket {
  private ws: WebSocket | null = null
  private readonly sessionId: string
  private readonly onEvent: Handler
  private readonly onStatus: (connected: boolean) => void
  private retry: number | null = null
  private closed = false

  constructor(sessionId: string, onEvent: Handler, onStatus: (connected: boolean) => void) {
    this.sessionId = sessionId
    this.onEvent = onEvent
    this.onStatus = onStatus
  }

  connect(): void {
    const proto = window.location.protocol === 'https:' ? 'wss' : 'ws'
    this.ws = new WebSocket(`${proto}://${window.location.host}/ws/${this.sessionId}`)
    this.ws.onopen = () => this.onStatus(true)
    this.ws.onclose = () => {
      this.onStatus(false)
      if (!this.closed) this.retry = window.setTimeout(() => this.connect(), 2000)
    }
    this.ws.onerror = () => this.onStatus(false)
    this.ws.onmessage = (message) => {
      try {
        this.onEvent(JSON.parse(message.data) as AgentEvent)
      } catch (err) {
        console.error('bad event payload', err)
      }
    }
  }

  analyze(code: string, filename = 'main.py', mode: ReviewMode = 'guided'): void {
    this.send({ type: 'analyze', code, filename, mode })
  }

  step(
    action: StepAction,
    code: string,
    filename = 'main.py',
    issueId?: string | null,
  ): void {
    this.send({ type: 'step', action, code, filename, issue_id: issueId ?? null })
  }

  chat(message: string, code: string, selectedLines: number[] = [], filename = 'main.py'): void {
    this.send({
      type: 'chat',
      message,
      code,
      selected_lines: selectedLines,
      filename,
    })
  }

  ping(): void {
    this.send({ type: 'ping' })
  }

  private send(payload: unknown): void {
    if (this.ws?.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify(payload))
    } else {
      console.warn('socket not connected, dropping message')
    }
  }

  close(): void {
    this.closed = true
    if (this.retry !== null) window.clearTimeout(this.retry)
    this.ws?.close()
  }
}
