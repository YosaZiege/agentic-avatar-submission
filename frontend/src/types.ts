/** Mirror of backend/app/schemas/events.py - keep both sides in sync. */

export type EventKind =
  | 'status'
  | 'speech'
  | 'highlight'
  | 'expression'
  | 'gesture'
  | 'panel'
  | 'citations'
  | 'provenance'
  | 'error'

export type Expression = 'neutral' | 'thinking' | 'happy' | 'confused' | 'concerned'
export type Gesture = 'idle' | 'point_screen' | 'nod' | 'shrug'

export interface Highlight {
  file: string
  lines: number[]
  kind: 'error' | 'warning' | 'info' | 'fix'
  label?: string | null
}

export interface Citation {
  doc: string
  section?: string | null
  chunk_id: string
  score?: number | null
  excerpt?: string | null
}

export interface Provenance {
  claim_id: string
  tool: string
  run_id: string
  summary?: string | null
}

export interface DetectedIssue {
  id: string
  title: string
  symbol?: string | null
  lines: number[]
  codes: string[]
  kind: 'bug' | 'design'
  summary: string
  status: 'open' | 'fixed'
}

export interface Panel {
  kind: 'diagnostics' | 'diff' | 'test_report' | 'classifier' | 'citations' | 'issues'
  title: string
  payload: Record<string, unknown>
}

export interface AgentEvent {
  id: string
  ts: string
  kind: EventKind
  speech?: string | null
  highlight?: Highlight | null
  expression?: Expression | null
  gesture?: Gesture | null
  panel?: Panel | null
  citations?: Citation[]
  provenance?: Provenance[]
  status?: string | null
  error?: string | null
}

export interface SandboxTest {
  name: string
  outcome: string
  message?: string | null
}
