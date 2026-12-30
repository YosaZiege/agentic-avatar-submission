import { useEffect, useState } from 'react'
import { CheckCircle2, Clock, MessageSquare, XCircle } from 'lucide-react'
import { cn } from '../lib/utils'
import type { AgentEvent, Panel } from '../types'
import { Badge } from './ui/badge'

interface Props {
  events: AgentEvent[]
  onJumpToLine: (line: number) => void
  onAskLine: (line: number, context: string) => void
}

interface TestEntry {
  name: string
  outcome: string
  message?: string | null
}

function SandboxColumn({ label, panel }: { label: string; panel: Panel }) {
  const payload = panel.payload
  const ok = Boolean(payload.ok)
  const timedOut = Boolean(payload.timed_out)
  const error = typeof payload.error === 'string' ? payload.error : null
  const passed = Number(payload.passed ?? 0)
  const failed = Number(payload.failed ?? 0)
  const errors = Number(payload.errors ?? 0)
  const duration = typeof payload.duration === 'number' ? payload.duration : null
  const stdoutTail = typeof payload.stdout_tail === 'string' ? payload.stdout_tail.trim() : ''
  const tests = Array.isArray(payload.tests) ? (payload.tests as TestEntry[]) : []

  const variant = timedOut ? 'warning' : ok ? 'success' : 'destructive'
  const summary = timedOut
    ? 'Timed out'
    : error
      ? 'Error'
      : ok
        ? `${passed} passed`
        : `${passed} passed · ${failed} failed${errors ? ` · ${errors} err` : ''}`

  return (
    <div className="flex flex-col gap-2 rounded-md border border-[#272723] bg-[#141412] p-2.5">
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-1.5 text-xs font-medium text-[#e2e1da]">
          {ok ? (
            <CheckCircle2 className="h-3.5 w-3.5 text-[#43a06e]" />
          ) : timedOut ? (
            <Clock className="h-3.5 w-3.5 text-[#d4a039]" />
          ) : (
            <XCircle className="h-3.5 w-3.5 text-[#d9534f]" />
          )}
          <span>{label}</span>
        </div>
        <div className="flex items-center gap-2">
          {duration !== null && (
            <span className="font-mono text-[10px] text-[#78776f]">{duration.toFixed(2)}s</span>
          )}
          <Badge variant={variant}>{summary}</Badge>
        </div>
      </div>

      {error && <p className="font-mono text-[11px] text-[#eb7b77]">{error}</p>}

      {tests.length > 0 && (
        <div className="flex flex-col gap-1.5">
          {tests.map((test, idx) => (
            <div key={`${test.name}-${idx}`} className="rounded border border-[#232320] bg-[#111110] p-2">
              <div className="flex items-center gap-2">
                <span
                  className={cn(
                    'font-mono text-[10px] uppercase',
                    test.outcome === 'passed' ? 'text-[#6cc694]' : 'text-[#eb7b77]',
                  )}
                >
                  {test.outcome}
                </span>
                <span className="truncate font-mono text-[11px] text-[#d5d4cc]">{test.name}</span>
              </div>
              {test.message && (
                <pre className="mt-1.5 max-h-28 overflow-auto font-mono text-[10.5px] leading-relaxed text-[#d99b98] whitespace-pre-wrap">
                  {test.message}
                </pre>
              )}
            </div>
          ))}
        </div>
      )}

      {tests.length === 0 && stdoutTail && (
        <pre className="max-h-28 overflow-auto rounded bg-[#111110] p-2 font-mono text-[10.5px] text-[#a5a49c] whitespace-pre-wrap">
          {stdoutTail}
        </pre>
      )}
    </div>
  )
}

export function Panels({ events, onJumpToLine, onAskLine }: Props) {
  const panels = events.flatMap((event) => (event.panel ? [event.panel] : []))
  const citations = events.flatMap((event) => event.citations ?? [])

  const rev = [...panels].reverse()
  const diagnosticsPanel = rev.find((p) => p.kind === 'diagnostics')
  const classifierPanel = rev.find((p) => p.kind === 'classifier')
  const beforePanel = rev.find((p) => p.kind === 'test_report' && p.payload.phase === 'before')
  const afterPanel = rev.find((p) => p.kind === 'test_report' && p.payload.phase === 'after')

  const diagnostics = Array.isArray(diagnosticsPanel?.payload.diagnostics)
    ? (diagnosticsPanel.payload.diagnostics as Record<string, unknown>[])
    : []

  const [tab, setTab] = useState<'sandbox' | 'diagnostics' | 'sources'>('sandbox')
  const [manual, setManual] = useState(false)

  useEffect(() => {
    if (events.length === 0) {
      setManual(false)
      setTab('diagnostics')
    }
  }, [events.length])

  useEffect(() => {
    if (manual) return
    if (beforePanel || afterPanel) setTab('sandbox')
    else if (diagnosticsPanel || classifierPanel) setTab('diagnostics')
  }, [beforePanel, afterPanel, diagnosticsPanel, classifierPanel, manual])

  const verified = Boolean(beforePanel && afterPanel && !beforePanel.payload.ok && afterPanel.payload.ok)

  return (
    <section className="flex h-[34%] min-h-[190px] shrink-0 flex-col border-t border-[#2a2a26] bg-[#161614]">
      {/* Flat underline tab header */}
      <div className="flex h-8 shrink-0 items-center justify-between border-b border-[#2a2a26] px-3">
        <div className="flex h-full items-center gap-1">
          <button
            type="button"
            onClick={() => {
              setTab('sandbox')
              setManual(true)
            }}
            className={cn(
              'flex h-full items-center gap-1.5 border-b-2 px-2.5 text-xs transition-colors cursor-pointer',
              tab === 'sandbox'
                ? 'border-[#d97736] text-[#ecebe4]'
                : 'border-transparent text-[#8e8d85] hover:text-[#d5d4cc]',
            )}
          >
            <span>Sandbox proof</span>
            {verified && <span className="h-1.5 w-1.5 rounded-full bg-[#43a06e]" />}
            {afterPanel && !afterPanel.payload.ok && (
              <span className="h-1.5 w-1.5 rounded-full bg-[#d9534f]" />
            )}
          </button>

          <button
            type="button"
            onClick={() => {
              setTab('diagnostics')
              setManual(true)
            }}
            className={cn(
              'flex h-full items-center gap-1.5 border-b-2 px-2.5 text-xs transition-colors cursor-pointer',
              tab === 'diagnostics'
                ? 'border-[#d97736] text-[#ecebe4]'
                : 'border-transparent text-[#8e8d85] hover:text-[#d5d4cc]',
            )}
          >
            <span>Diagnostics</span>
            {diagnostics.length > 0 && (
              <span className="font-mono text-[10px] text-[#e1b860]">{diagnostics.length}</span>
            )}
          </button>

          <button
            type="button"
            onClick={() => {
              setTab('sources')
              setManual(true)
            }}
            className={cn(
              'flex h-full items-center gap-1.5 border-b-2 px-2.5 text-xs transition-colors cursor-pointer',
              tab === 'sources'
                ? 'border-[#d97736] text-[#ecebe4]'
                : 'border-transparent text-[#8e8d85] hover:text-[#d5d4cc]',
            )}
          >
            <span>Sources</span>
            {citations.length > 0 && (
              <span className="font-mono text-[10px] text-[#8e8d85]">{citations.length}</span>
            )}
          </button>
        </div>

        {verified && <Badge variant="success">Verified fail → pass</Badge>}
      </div>

      {/* Tab content */}
      <div className="min-h-0 flex-1 overflow-y-auto p-3">
        {tab === 'sandbox' && (
          <>
            {beforePanel || afterPanel ? (
              <div className="grid grid-cols-1 gap-2.5 xl:grid-cols-2">
                {beforePanel && <SandboxColumn label="Before (original)" panel={beforePanel} />}
                {afterPanel && <SandboxColumn label="After (proposed fix)" panel={afterPanel} />}
              </div>
            ) : (
              <p className="py-4 text-xs text-[#78776f]">
                Run Analyze to execute generated pytest cases inside the isolated Docker sandbox.
              </p>
            )}
          </>
        )}

        {tab === 'diagnostics' && (
          <div className="flex flex-col gap-2.5">
            {classifierPanel && (
              <div className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-[#272723] bg-[#141412] px-3 py-2 text-xs">
                <div className="flex items-center gap-2">
                  <span className="text-[#8e8d85]">Classifier</span>
                  <span className="font-mono font-medium text-[#ecebe4]">
                    {String(classifierPanel.payload.label ?? 'unknown')}
                  </span>
                  <span className="text-[#78776f]">({String(classifierPanel.payload.source)})</span>
                </div>
                <div className="flex items-center gap-2">
                  <div className="h-1.5 w-24 overflow-hidden rounded-sm bg-[#242420]">
                    <div
                      className="h-full bg-[#d97736]"
                      style={{
                        width: `${Math.min(100, Math.round(Number(classifierPanel.payload.confidence ?? 0) * 100))}%`,
                      }}
                    />
                  </div>
                  <span className="font-mono text-[11px] text-[#b5b4ac]">
                    {Math.round(Number(classifierPanel.payload.confidence ?? 0) * 100)}%
                  </span>
                </div>
              </div>
            )}

            {diagnostics.length === 0 ? (
              <p className="text-xs text-[#78776f]">
                {diagnosticsPanel
                  ? 'No static analysis issues found.'
                  : 'No diagnostics yet.'}
              </p>
            ) : (
              <ul className="divide-y divide-[#232320] rounded-md border border-[#272723] bg-[#141412]">
                {diagnostics.map((d, idx) => {
                  const line = Number(d.line ?? 1)
                  const code = `${String(d.source)}:${String(d.code)}`
                  const message = String(d.message ?? '')
                  return (
                    <li
                      key={idx}
                      className="flex items-center justify-between gap-2 px-3 py-2 text-xs hover:bg-[#1a1a17]"
                    >
                      <button
                        type="button"
                        onClick={() => onJumpToLine(line)}
                        className="flex min-w-0 flex-1 items-baseline gap-2 text-left cursor-pointer"
                      >
                        <span className="shrink-0 font-mono text-[11px] text-[#e1b860]">{code}</span>
                        <span className="shrink-0 font-mono text-[11px] text-[#8e8d85]">L{line}</span>
                        <span className="truncate text-[#e2e1da]">{message}</span>
                      </button>
                      <button
                        type="button"
                        onClick={() => onAskLine(line, `Why is line ${line} flagged with "${message}"?`)}
                        className="inline-flex shrink-0 items-center gap-1 rounded border border-[#2f2f2a] px-2 py-0.5 text-[11px] text-[#b5b4ac] hover:border-[#d97736] hover:text-[#ecebe4] cursor-pointer"
                      >
                        <MessageSquare className="h-3 w-3" />
                        Ask
                      </button>
                    </li>
                  )
                })}
              </ul>
            )}
          </div>
        )}

        {tab === 'sources' && (
          <>
            {citations.length === 0 ? (
              <p className="py-4 text-xs text-[#78776f]">
                No documentation citations retrieved yet (ingest Python docs into Chroma to enable
                RAG).
              </p>
            ) : (
              <ul className="divide-y divide-[#232320] rounded-md border border-[#272723] bg-[#141412]">
                {citations.map((c) => (
                  <li key={c.chunk_id} className="flex flex-col gap-1 px-3 py-2 text-xs">
                    <div className="flex items-center justify-between gap-2">
                      <div className="min-w-0">
                        <span className="font-medium text-[#e2e1da]">{c.doc}</span>
                        {c.section && <span className="text-[#8e8d85]"> / {c.section}</span>}
                      </div>
                      <code className="shrink-0 text-[10.5px] text-[#78776f]">{c.chunk_id}</code>
                    </div>
                    {c.excerpt && (
                      <p className="line-clamp-2 text-[11px] leading-relaxed text-[#9b9a92]">
                        {c.excerpt}
                      </p>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </>
        )}
      </div>
    </section>
  )
}
