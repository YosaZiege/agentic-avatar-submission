import { Check, Loader2, X } from 'lucide-react'
import { cn } from '../lib/utils'
import type { AgentEvent } from '../types'

const STAGES = [
  { id: 'parse', label: 'Parse' },
  { id: 'analyze', label: 'Lint' },
  { id: 'classify', label: 'Classify' },
  { id: 'explain', label: 'Explain' },
  { id: 'fix', label: 'Fix' },
  { id: 'testgen', label: 'Tests' },
  { id: 'run_before', label: 'Before' },
  { id: 'run_after', label: 'After' },
  { id: 'verify', label: 'Verify' },
] as const

type StageState = 'idle' | 'active' | 'done' | 'error'

interface Props {
  events: AgentEvent[]
  busy: boolean
}

export function PipelineBar({ events, busy }: Props) {
  const started = events.some((e) => e.kind === 'status' && e.status === 'started')
  const finished = events.some((e) => e.kind === 'status' && e.status === 'done')
  const hasError = events.some((e) => e.kind === 'error')
  const syntaxHalt = events.some(
    (e) => e.kind === 'speech' && (e.speech ?? '').includes("can't parse"),
  )

  let lastRunningIdx = -1
  for (const event of events) {
    if (event.kind === 'status' && event.status?.startsWith('running:')) {
      const node = event.status.slice('running:'.length)
      const idx = STAGES.findIndex((s) => s.id === node)
      if (idx >= 0) lastRunningIdx = idx
    }
  }

  const stateFor = (index: number): StageState => {
    if (!started && !busy) return 'idle'
    if (lastRunningIdx < 0) return index === 0 && busy ? 'active' : 'idle'
    if (index < lastRunningIdx) return 'done'
    if (index === lastRunningIdx) {
      if (hasError || (syntaxHalt && index === 0)) return 'error'
      if (finished || !busy) return 'done'
      return 'active'
    }
    return 'idle'
  }

  return (
    <nav
      aria-label="Analysis pipeline"
      className="hidden items-center gap-3 overflow-x-auto text-[11px] xl:flex"
    >
      {STAGES.map((stage, index) => {
        const state = stateFor(index)
        return (
          <div
            key={stage.id}
            className={cn(
              'inline-flex items-center gap-1 transition-colors',
              state === 'idle' && 'text-[#61605a]',
              state === 'active' && 'text-[#d97736] font-medium',
              state === 'done' && 'text-[#a5a49c]',
              state === 'error' && 'text-[#d9534f]',
            )}
          >
            {state === 'active' && <Loader2 className="h-3 w-3 animate-spin" />}
            {state === 'done' && <Check className="h-3 w-3 text-[#43a06e]" />}
            {state === 'error' && <X className="h-3 w-3 text-[#d9534f]" />}
            <span>{stage.label}</span>
          </div>
        )
      })}
    </nav>
  )
}
