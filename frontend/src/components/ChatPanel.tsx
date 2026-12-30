import { Fragment, useEffect, useRef, useState } from 'react'
import {
  AlertCircle,
  ArrowUp,
  Check,
  CheckCircle2,
  Circle,
  FastForward,
  FileDiff,
  FlaskConical,
  Lightbulb,
  Loader2,
  MessageCircle,
  Mic,
  Square,
  Volume2,
  Wrench,
  X,
} from 'lucide-react'
import { usePushToTalk } from '../lib/stt'
import { cn } from '../lib/utils'
import type { StepAction } from '../lib/ws'
import type { DetectedIssue, Expression, Gesture, Highlight, Provenance } from '../types'
import type { EditorTab } from './CodeEditor'
import { Button } from './ui/button'
import { Tooltip, TooltipContent, TooltipTrigger } from './ui/tooltip'

export type MessageCategory =
  | 'bug'
  | 'hint'
  | 'fix'
  | 'test'
  | 'proof_pass'
  | 'proof_fail'
  | 'reply'
  | 'user'
  | 'error'

export interface ThreadMessage {
  id: string
  role: 'mentor' | 'user' | 'error'
  category: MessageCategory
  label: string
  text: string
  highlight?: Highlight | null
  expression?: Expression | null
  gesture?: Gesture | null
  targetTab?: EditorTab
  provenance?: Provenance[]
  formula?: { before?: string; after?: string }
}

interface Props {
  messages: ThreadMessage[]
  issues: DetectedIssue[]
  activeIssueId: string | null
  activeMessageId: string | null
  awaiting: 'fix' | 'verify' | null
  hasUserEdits: boolean
  connected: boolean
  busy: boolean
  speaking: boolean
  backendSttEnabled: boolean
  selectedLines: number[]
  onClearSelection: () => void
  onSelectIssue: (issue: DetectedIssue) => void
  onSendChat: (text: string, lines?: number[]) => void
  onRunStep: (action: StepAction) => void
  onOpenTab: (tab: EditorTab) => void
  onApplyFix: () => void
  onFocusMessage: (msg: ThreadMessage, replaySpeech: boolean) => void
  onHoverLines: (highlight: Highlight | null) => void
  onStopSpeech: () => void
}

function FormattedText({ text }: { text: string }) {
  const parts = text.split(/(`[^`]+`)/g)
  return (
    <>
      {parts.map((part, idx) =>
        part.startsWith('`') && part.endsWith('`') && part.length > 2 ? (
          <code
            key={idx}
            className="mx-0.5 rounded bg-[#23221f] px-1 py-0.5 font-mono text-[11px] text-[#e1b860]"
          >
            {part.slice(1, -1)}
          </code>
        ) : (
          <Fragment key={idx}>{part}</Fragment>
        ),
      )}
    </>
  )
}

/** Collapse only contiguous runs: [1, 8] -> "L1, L8", [1, 2, 3, 8] -> "L1–3, L8". */
function formatLineRange(lines: number[]): string {
  if (lines.length === 0) return ''
  const sorted = [...new Set(lines)].sort((a, b) => a - b)
  const ranges: string[] = []
  let start = sorted[0]
  let end = sorted[0]
  for (let i = 1; i < sorted.length; i++) {
    if (sorted[i] === end + 1) {
      end = sorted[i]
    } else {
      ranges.push(start === end ? `L${start}` : `L${start}–${end}`)
      start = sorted[i]
      end = sorted[i]
    }
  }
  ranges.push(start === end ? `L${start}` : `L${start}–${end}`)
  return ranges.join(', ')
}

/** Distinct visual shape, border geometry, icon, and accent per teaching category. */
const CATEGORY_STYLE: Record<
  MessageCategory,
  {
    container: string
    tag: string
    icon: typeof AlertCircle
  }
> = {
  bug: {
    container: 'rounded-r-md border border-[#3d2524] border-l-[3px] border-l-[#d9534f] bg-[#1c1515]',
    tag: 'text-[#eb7b77]',
    icon: AlertCircle,
  },
  hint: {
    container: 'rounded-lg border border-dashed border-[#69532b] bg-[#1b1812]',
    tag: 'text-[#e1b860]',
    icon: Lightbulb,
  },
  fix: {
    container: 'rounded-md border border-[#243942] border-l-[3px] border-l-[#4ea3bd] bg-[#141a1d]',
    tag: 'text-[#74bfd6]',
    icon: Wrench,
  },
  test: {
    container: 'rounded-sm border border-[#31343b] bg-[#16171a]',
    tag: 'text-[#a5b0c2]',
    icon: FlaskConical,
  },
  proof_pass: {
    container: 'rounded-md border border-[#2c5d41] bg-[#121f17]',
    tag: 'text-[#6cc694]',
    icon: CheckCircle2,
  },
  proof_fail: {
    container: 'rounded-md border border-[#5c2b29] bg-[#201414]',
    tag: 'text-[#eb7b77]',
    icon: AlertCircle,
  },
  reply: {
    container: 'rounded-xl rounded-tl-sm border border-[#2e2d29] bg-[#1b1a18]',
    tag: 'text-[#d97736]',
    icon: MessageCircle,
  },
  user: {
    container: 'ml-8 rounded-xl rounded-br-sm border border-[#34332d] bg-[#24231f]',
    tag: 'text-[#9b9a92]',
    icon: MessageCircle,
  },
  error: {
    container: 'rounded-sm border border-[#5c2b29] bg-[#221414]',
    tag: 'text-[#eb7b77]',
    icon: AlertCircle,
  },
}

export function ChatPanel({
  messages,
  issues,
  activeIssueId,
  activeMessageId,
  awaiting,
  hasUserEdits,
  connected,
  busy,
  speaking,
  backendSttEnabled,
  selectedLines,
  onClearSelection,
  onSelectIssue,
  onSendChat,
  onRunStep,
  onOpenTab,
  onApplyFix,
  onFocusMessage,
  onHoverLines,
  onStopSpeech,
}: Props) {
  const [draft, setDraft] = useState('')
  const bottomRef = useRef<HTMLDivElement>(null)

  const voice = usePushToTalk((spokenText) => {
    onSendChat(spokenText, selectedLines)
  }, backendSttEnabled)

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages.length, awaiting])

  const submit = (text?: string) => {
    const clean = (text ?? draft).trim()
    if (!clean || !connected || busy) return
    onSendChat(clean, selectedLines)
    if (!text) setDraft('')
  }

  const selectionSpan = formatLineRange(selectedLines)
  const openIssues = issues.filter((i) => i.status === 'open')
  const fixedCount = issues.length - openIssues.length
  const activeIssue =
    openIssues.find((i) => i.id === activeIssueId) ?? openIssues[0] ?? null

  return (
    <section className="flex min-h-0 flex-1 flex-col bg-[#161614]">
      {/* Section header */}
      <div className="flex h-8 shrink-0 items-center justify-between border-b border-[#2a2a26] px-3.5 text-[11px] text-[#8e8d85]">
        <span>Walkthrough</span>
        <div className="flex items-center gap-2">
          {speaking && (
            <button
              type="button"
              onClick={onStopSpeech}
              className="inline-flex items-center gap-1 text-[#d97736] hover:text-[#eb9a63] cursor-pointer"
            >
              <Square className="h-2.5 w-2.5 fill-current" />
              Stop
            </button>
          )}
          <span className={connected ? 'text-[#6cc694]' : 'text-[#eb7b77]'}>
            {connected ? 'Connected' : 'Reconnecting…'}
          </span>
        </div>
      </div>

      {/* Per-issue checklist strip (shown whenever 1+ issues are detected) */}
      {issues.length > 0 && (
        <div className="shrink-0 border-b border-[#2a2a26] bg-[#141412] px-3 py-2">
          <div className="mb-1.5 flex items-center justify-between text-[10.5px] text-[#8e8d85]">
            <span>
              Issues ({fixedCount}/{issues.length} resolved)
            </span>
            {openIssues.length > 1 && (
              <span className="text-[#78776f]">Click an issue to focus</span>
            )}
          </div>
          <div className="flex flex-col gap-1">
            {issues.map((issue, idx) => {
              const isFixed = issue.status === 'fixed'
              const isSelected = !isFixed && activeIssue?.id === issue.id
              return (
                <button
                  key={issue.id}
                  type="button"
                  onClick={() => onSelectIssue(issue)}
                  className={cn(
                    'flex items-center justify-between gap-2 rounded px-2 py-1 text-left text-[11.5px] transition-colors cursor-pointer',
                    isFixed
                      ? 'text-[#6cc694]/80 hover:bg-[#191d19]'
                      : isSelected
                        ? 'bg-[#241d17] text-[#ecebe4] border border-[#4a3424]'
                        : 'text-[#b5b4ac] hover:bg-[#1b1b18] border border-transparent',
                  )}
                >
                  <span className="flex min-w-0 items-center gap-1.5">
                    {isFixed ? (
                      <Check className="h-3 w-3 shrink-0 text-[#43a06e]" />
                    ) : (
                      <Circle
                        className={cn(
                          'h-2.5 w-2.5 shrink-0',
                          isSelected ? 'fill-[#d97736] text-[#d97736]' : 'text-[#6f6e67]',
                        )}
                      />
                    )}
                    <span className={cn('truncate', isFixed && 'line-through opacity-75')}>
                      {idx + 1}. {issue.title}
                    </span>
                  </span>
                  {issue.lines.length > 0 && (
                    <span className="shrink-0 font-mono text-[10px] text-[#8e8d85]">
                      {formatLineRange(issue.lines)}
                    </span>
                  )}
                </button>
              )
            })}
          </div>
        </div>
      )}

      {/* Categorized message cards */}
      <div className="flex min-h-0 flex-1 flex-col gap-2 overflow-y-auto p-3">
        {messages.length === 0 && (
          <div className="rounded-md border border-dashed border-[#2f2f2a] px-3.5 py-5 text-xs leading-relaxed text-[#8e8d85]">
            <p className="font-medium text-[#d5d4cc]">Interactive review ready.</p>
            <p className="mt-1">
              Click <span className="text-[#ecebe4] font-medium">Analyze</span> for a quick 1-line
              diagnosis, then pick a hint, fix it yourself, or step through with Docker proof.
            </p>
          </div>
        )}

        {messages.map((msg) => {
          const isActive = activeMessageId === msg.id
          const lines = msg.highlight?.lines ?? []
          const style = CATEGORY_STYLE[msg.category]
          const Icon = style.icon

          return (
            <article
              key={msg.id}
              onMouseEnter={() => {
                if (msg.highlight) onHoverLines(msg.highlight)
              }}
              onMouseLeave={() => {
                if (msg.highlight) onHoverLines(null)
              }}
              onClick={() => {
                if (msg.role === 'mentor') onFocusMessage(msg, false)
              }}
              className={cn(
                'px-3 py-2.5 transition-colors',
                style.container,
                msg.role === 'mentor' && 'cursor-pointer hover:brightness-110',
                isActive && 'ring-1 ring-[#d97736]/80',
              )}
            >
              {/* Formula header: Category icon + label + exact line chip + voice replay */}
              <div className="mb-1 flex items-center justify-between gap-2 text-[11px]">
                <div className="flex items-center gap-1.5">
                  <Icon className={cn('h-3.5 w-3.5 shrink-0', style.tag)} />
                  <span className={cn('font-semibold', style.tag)}>{msg.label}</span>
                  {lines.length > 0 && (
                    <span className="rounded bg-black/35 px-1.5 py-0.5 font-mono text-[10px] text-[#e2e1da]">
                      {formatLineRange(lines)}
                    </span>
                  )}
                </div>

                <div className="flex items-center gap-1">
                  {msg.category === 'fix' && (
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation()
                        onOpenTab('diff')
                      }}
                      className="inline-flex items-center gap-1 rounded bg-black/30 px-1.5 py-0.5 text-[10px] text-[#74bfd6] hover:bg-black/50 cursor-pointer"
                    >
                      <FileDiff className="h-2.5 w-2.5" />
                      Diff
                    </button>
                  )}
                  {msg.category === 'test' && (
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation()
                        onOpenTab('tests')
                      }}
                      className="inline-flex items-center gap-1 rounded bg-black/30 px-1.5 py-0.5 text-[10px] text-[#a5b0c2] hover:bg-black/50 cursor-pointer"
                    >
                      Test
                    </button>
                  )}
                  {msg.role === 'mentor' && (
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation()
                        onFocusMessage(msg, true)
                      }}
                      title="Speak this card"
                      className="inline-flex h-5 w-5 items-center justify-center rounded text-[#8e8d85] hover:bg-black/30 hover:text-[#ecebe4] cursor-pointer"
                    >
                      <Volume2 className="h-3 w-3" />
                    </button>
                  )}
                </div>
              </div>

              {/* Concise spoken message body */}
              <p className="text-[12.5px] leading-relaxed text-[#ecebe4]">
                <FormattedText text={msg.text} />
              </p>

              {/* Proof formula strip (Before -> After) */}
              {msg.formula && (msg.formula.before || msg.formula.after) && (
                <div className="mt-2 flex flex-wrap items-center gap-1.5 font-mono text-[10.5px]">
                  {msg.formula.before && (
                    <span className="rounded bg-black/35 px-1.5 py-0.5 text-[#eb7b77]">
                      Before: {msg.formula.before}
                    </span>
                  )}
                  <span className="text-[#78776f]">→</span>
                  {msg.formula.after && (
                    <span className="rounded bg-black/35 px-1.5 py-0.5 text-[#6cc694]">
                      After: {msg.formula.after}
                    </span>
                  )}
                </div>
              )}

              {/* Compact provenance tag on hover */}
              {msg.provenance && msg.provenance.length > 0 && (
                <div className="mt-1.5 flex flex-wrap gap-2">
                  {msg.provenance.map((p) => (
                    <Tooltip key={`${p.claim_id}-${p.run_id}`}>
                      <TooltipTrigger asChild>
                        <span className="font-mono text-[10px] text-[#78776f] hover:text-[#b5b4ac]">
                          {p.tool}
                        </span>
                      </TooltipTrigger>
                      <TooltipContent>
                        run {p.run_id}
                        {p.summary ? ` · ${p.summary}` : ''}
                      </TooltipContent>
                    </Tooltip>
                  ))}
                </div>
              )}
            </article>
          )
        })}

        {/* Interactive Guided Next-Step Choices */}
        {!busy && connected && awaiting === 'fix' && (
          <div className="rounded-md border border-[#32312c] bg-[#1a1916] p-2.5">
            <p className="mb-2 text-[11px] font-medium text-[#a5a49c]">
              {activeIssue && openIssues.length > 1
                ? `Focus: ${activeIssue.symbol ?? formatLineRange(activeIssue.lines)} — how do you want to proceed?`
                : 'Your turn — how do you want to proceed?'}
            </p>
            <div className="flex flex-wrap gap-1.5">
              <Button
                variant="outline"
                size="xs"
                onClick={() => onRunStep('hint')}
                className="border-[#5a4724] text-[#e1b860] hover:bg-[#241f14]"
              >
                <Lightbulb className="h-3 w-3" />
                {activeIssue && openIssues.length > 1 && activeIssue.symbol
                  ? `Hint (${activeIssue.symbol})`
                  : 'Give me a hint'}
              </Button>
              <Button
                variant={hasUserEdits ? 'success' : 'outline'}
                size="xs"
                onClick={() => onRunStep('check_user_fix')}
                title="Edit main.py yourself, then check your fix with static analysis + Docker tests"
              >
                <CheckCircle2 className="h-3 w-3" />
                Check my edit
              </Button>
              <Button
                variant="secondary"
                size="xs"
                onClick={() => onRunStep('fix')}
                className="border-[#2a4550] text-[#74bfd6] hover:bg-[#19262b]"
              >
                <Wrench className="h-3 w-3" />
                {activeIssue && openIssues.length > 1 && activeIssue.symbol
                  ? `Fix ${activeIssue.symbol}`
                  : 'Show fix'}
              </Button>
              <Button variant="default" size="xs" onClick={() => onRunStep('finish')}>
                <FastForward className="h-3 w-3" />
                {openIssues.length > 1 ? 'Fix & prove all' : 'Do all steps'}
              </Button>
            </div>
          </div>
        )}

        {!busy && connected && awaiting === 'verify' && (
          <div className="rounded-md border border-[#32312c] bg-[#1a1916] p-2.5">
            <p className="mb-2 text-[11px] font-medium text-[#a5a49c]">
              Fix ready — prove it in Docker?
            </p>
            <div className="flex flex-wrap gap-1.5">
              <Button variant="default" size="xs" onClick={() => onRunStep('verify')}>
                <FlaskConical className="h-3 w-3" />
                Generate &amp; run tests
              </Button>
              <Button variant="outline" size="xs" onClick={() => onOpenTab('diff')}>
                <FileDiff className="h-3 w-3" />
                Inspect diff
              </Button>
              <Button variant="success" size="xs" onClick={onApplyFix}>
                Apply fix
              </Button>
            </div>
          </div>
        )}

        <div ref={bottomRef} />
      </div>

      {/* Chat + Voice Composer */}
      <div className="shrink-0 border-t border-[#2a2a26] bg-[#141412] p-2.5">
        {selectionSpan && (
          <div className="mb-2 flex flex-wrap items-center justify-between gap-1.5 rounded border border-[#3a2d22] bg-[#1d1915] px-2 py-1 text-[11px]">
            <div className="flex items-center gap-1.5">
              <span className="font-mono text-[#eb9a63]">{selectionSpan}</span>
              <button
                type="button"
                onClick={() => submit(`Explain ${selectionSpan} briefly.`)}
                disabled={busy || !connected}
                className="rounded bg-[#29221c] px-1.5 py-0.5 text-[#ecebe4] hover:bg-[#352b22] cursor-pointer disabled:opacity-40"
              >
                Explain
              </button>
              <button
                type="button"
                onClick={() => submit(`Give me a hint for ${selectionSpan}.`)}
                disabled={busy || !connected}
                className="rounded bg-[#29221c] px-1.5 py-0.5 text-[#ecebe4] hover:bg-[#352b22] cursor-pointer disabled:opacity-40"
              >
                Hint
              </button>
            </div>
            <button
              type="button"
              onClick={onClearSelection}
              className="text-[#8e8d85] hover:text-[#ecebe4] cursor-pointer"
              aria-label="Clear selected lines"
            >
              <X className="h-3 w-3" />
            </button>
          </div>
        )}

        {(voice.interim || voice.error) && (
          <div className="mb-2 flex items-center justify-between gap-2 rounded border border-[#2a2a26] bg-[#1a1a17] px-2.5 py-1 text-[11px]">
            {voice.error ? (
              <span className="text-[#eb7b77]">{voice.error}</span>
            ) : (
              <span className="text-[#d97736]">Listening: {voice.interim}</span>
            )}
            {voice.error && (
              <button
                type="button"
                onClick={voice.clearError}
                className="text-[#8e8d85] hover:text-[#ecebe4] cursor-pointer"
              >
                <X className="h-3 w-3" />
              </button>
            )}
          </div>
        )}

        <form
          onSubmit={(e) => {
            e.preventDefault()
            submit()
          }}
          className="flex items-center gap-1.5"
        >
          <Tooltip>
            <TooltipTrigger asChild>
              <Button
                type="button"
                variant={voice.recording ? 'destructive' : 'secondary'}
                size="icon"
                onClick={voice.toggle}
                disabled={voice.transcribing || voice.mode === 'unavailable' || !connected}
                aria-label={voice.recording ? 'Stop listening' : 'Speak to mentor'}
              >
                {voice.transcribing ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                ) : voice.recording ? (
                  <Square className="h-3 w-3 fill-current" />
                ) : (
                  <Mic className="h-3.5 w-3.5" />
                )}
              </Button>
            </TooltipTrigger>
            <TooltipContent>
              {voice.mode === 'whisper'
                ? 'Voice input (Faster-Whisper)'
                : voice.mode === 'browser'
                  ? 'Talk to mentor (Web Speech)'
                  : 'Voice input unavailable'}
            </TooltipContent>
          </Tooltip>

          <input
            type="text"
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            placeholder={
              selectionSpan ? `Ask about ${selectionSpan}…` : 'Ask a question or reply…'
            }
            disabled={!connected || busy}
            className="h-7 flex-1 rounded-md border border-[#2a2a26] bg-[#1a1a17] px-2.5 text-xs text-[#ecebe4] placeholder-[#6f6e67] focus:border-[#d97736] focus:outline-none disabled:opacity-50"
          />

          <Button
            type="submit"
            variant="default"
            size="icon"
            disabled={!connected || busy || !draft.trim()}
            aria-label="Send message"
          >
            {busy ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <ArrowUp className="h-3.5 w-3.5" />
            )}
          </Button>
        </form>
      </div>
    </section>
  )
}
