import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Loader2, Play, Volume2, VolumeX } from 'lucide-react'
import { AvatarView } from './components/AvatarView'
import { ChatPanel, type MessageCategory, type ThreadMessage } from './components/ChatPanel'
import { CodeEditor, type EditorTab } from './components/CodeEditor'
import { Panels } from './components/Panels'
import { PipelineBar } from './components/PipelineBar'
import { Button } from './components/ui/button'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from './components/ui/select'
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from './components/ui/tooltip'
import { CODE_PRESETS, SAMPLE_BUGGY } from './lib/sample'
import { DEFAULT_NEURAL_VOICES, useMentorSpeech, type NeuralVoiceOption } from './lib/tts'
import { cn } from './lib/utils'
import { MentorSocket, type ReviewMode, type StepAction } from './lib/ws'
import type { AgentEvent, DetectedIssue, Expression, Gesture, Highlight } from './types'

interface HealthInfo {
  llm_provider: string
  sandbox_ready: boolean
  stt_enabled: boolean
  tts_available?: boolean
  tts_default_voice?: string
  tts_voices?: NeuralVoiceOption[]
}

function classifyMentorEvent(event: AgentEvent): {
  label: string
  category: MessageCategory
  targetTab: EditorTab
} {
  if (event.kind === 'error') {
    return { label: 'Error', category: 'error', targetTab: 'code' }
  }
  const claims = (event.provenance ?? []).map((p) => p.claim_id)
  if (claims.includes('clean')) {
    return { label: 'All Clean', category: 'proof_pass', targetTab: 'code' }
  }
  if (claims.includes('design')) {
    return { label: 'Design / Style', category: 'hint', targetTab: 'code' }
  }
  const tools = (event.provenance ?? []).map((p) => p.tool)
  if (tools.includes('llm:hint')) {
    return { label: 'Hint', category: 'hint', targetTab: 'code' }
  }
  if (tools.includes('llm:chat')) {
    return { label: 'Mentor', category: 'reply', targetTab: 'code' }
  }
  if (tools.some((t) => t.startsWith('sandbox:'))) {
    const speech = event.speech ?? ''
    const verified =
      speech.startsWith('Verified.') ||
      speech.startsWith('Verified!') ||
      speech.startsWith('Refactor verified.')
    return {
      label: speech.startsWith('Refactor verified.')
        ? 'Refactor Verified'
        : verified
          ? 'Verified'
          : 'Sandbox Check',
      category: verified ? 'proof_pass' : 'proof_fail',
      targetTab: 'tests',
    }
  }
  if (tools.includes('llm:fix')) {
    return { label: 'Fix', category: 'fix', targetTab: 'diff' }
  }
  if (tools.includes('llm:testgen')) {
    return { label: 'Regression Test', category: 'test', targetTab: 'tests' }
  }
  return { label: 'Bug Found', category: 'bug', targetTab: 'code' }
}

export default function App() {
  const [sessionId] = useState(() => crypto.randomUUID().replace(/-/g, '').slice(0, 16))
  const [selectedPreset, setSelectedPreset] = useState(CODE_PRESETS[0].id)
  const [mode, setMode] = useState<ReviewMode>('guided')
  const [code, setCode] = useState(SAMPLE_BUGGY)
  const [filename, setFilename] = useState('main.py')
  const [submittedCode, setSubmittedCode] = useState<string | null>(null)
  const [events, setEvents] = useState<AgentEvent[]>([])
  const [messages, setMessages] = useState<ThreadMessage[]>([])
  const [issues, setIssues] = useState<DetectedIssue[]>([])
  const [activeIssueId, setActiveIssueId] = useState<string | null>(null)
  const [awaiting, setAwaiting] = useState<'fix' | 'verify' | null>(null)
  const [connected, setConnected] = useState(false)
  const [busy, setBusy] = useState(false)
  const [activeTab, setActiveTab] = useState<EditorTab>('code')
  const [highlight, setHighlight] = useState<Highlight | null>(null)
  const [hoverHighlight, setHoverHighlight] = useState<Highlight | null>(null)
  const [selectedLines, setSelectedLines] = useState<number[]>([])
  const [health, setHealth] = useState<HealthInfo | null>(null)

  const [expression, setExpression] = useState<Expression>(
    () => (new URLSearchParams(window.location.search).get('expression') as Expression) || 'neutral',
  )
  const [gesture, setGesture] = useState<Gesture>(
    () => (new URLSearchParams(window.location.search).get('gesture') as Gesture) || 'idle',
  )
  const initialSpeaking = useMemo(
    () => new URLSearchParams(window.location.search).get('speaking') === '1',
    [],
  )

  const voiceList = health?.tts_voices ?? DEFAULT_NEURAL_VOICES
  const defaultVoice = health?.tts_default_voice ?? 'en-US-AvaNeural'
  const speech = useMentorSpeech(voiceList, defaultVoice, initialSpeaking)
  const socketRef = useRef<MentorSocket | null>(null)
  const codeRef = useRef(code)
  codeRef.current = code
  const filenameRef = useRef(filename)
  filenameRef.current = filename
  const modeRef = useRef(mode)
  modeRef.current = mode
  const activeIssueRef = useRef<string | null>(activeIssueId)
  activeIssueRef.current = activeIssueId
  const sandboxSummariesRef = useRef<{ before?: string; after?: string }>({})

  useEffect(() => {
    fetch('/api/health')
      .then((r) => (r.ok ? r.json() : null))
      .then((data) => {
        if (data) setHealth(data as HealthInfo)
      })
      .catch(() => {
        // Backend may still be starting
      })
  }, [connected])

  const handleEvent = useCallback(
    (event: AgentEvent) => {
      setEvents((prev) => [...prev, event])

      if (event.panel?.kind === 'issues') {
        const list = Array.isArray(event.panel.payload.issues)
          ? (event.panel.payload.issues as DetectedIssue[])
          : []
        setIssues(list)
        const nextActive =
          typeof event.panel.payload.active_id === 'string'
            ? event.panel.payload.active_id
            : null
        setActiveIssueId(nextActive)
        if (typeof event.panel.payload.synced_code === 'string') {
          setCode(event.panel.payload.synced_code)
          setSubmittedCode(event.panel.payload.synced_code)
        }
      }

      if (event.panel?.kind === 'test_report') {
        const phase = event.panel.payload.phase
        const p = Number(event.panel.payload.passed ?? 0)
        const f = Number(event.panel.payload.failed ?? 0)
        const e = Number(event.panel.payload.errors ?? 0)
        const label = event.panel.payload.timed_out
          ? 'timed out'
          : `${p} pass, ${f} fail${e ? `, ${e} err` : ''}`
        if (phase === 'before') sandboxSummariesRef.current.before = label
        if (phase === 'after') sandboxSummariesRef.current.after = label
      }

      if (event.kind === 'status') {
        if (event.status === 'awaiting:fix') setAwaiting('fix')
        else if (event.status === 'awaiting:verify') setAwaiting('verify')
        else if (event.status === 'done') setBusy(false)
        return
      }

      if (event.kind === 'speech' && event.speech) {
        const meta = classifyMentorEvent(event)
        const isSandboxProof =
          (meta.category === 'proof_pass' || meta.category === 'proof_fail') &&
          meta.label !== 'All Clean'
        const msg: ThreadMessage = {
          id: event.id,
          role: 'mentor',
          category: meta.category,
          label: meta.label,
          text: event.speech,
          highlight: event.highlight,
          expression: event.expression,
          gesture: event.gesture,
          targetTab: meta.targetTab,
          provenance: event.provenance,
          formula: isSandboxProof ? { ...sandboxSummariesRef.current } : undefined,
        }
        setMessages((prev) => [...prev, msg])

        speech.enqueue({
          id: event.id,
          text: event.speech,
          onStart: () => {
            if (event.expression) setExpression(event.expression)
            if (event.gesture) setGesture(event.gesture)
            if (event.highlight) setHighlight(event.highlight)
            if (meta.targetTab === 'diff') setActiveTab('diff')
          },
        })
      } else if (event.kind === 'error') {
        setMessages((prev) => [
          ...prev,
          {
            id: event.id,
            role: 'error',
            category: 'error',
            label: 'Error',
            text: event.error ?? event.speech ?? 'Unexpected error',
          },
        ])
        setBusy(false)
      } else {
        if (event.highlight) setHighlight(event.highlight)
        if (event.expression) setExpression(event.expression)
        if (event.gesture) setGesture(event.gesture)
      }
    },
    [speech.enqueue],
  )

  const handleSocketStatus = useCallback((isConnected: boolean) => {
    setConnected(isConnected)
    if (!isConnected) setBusy(false)
  }, [])

  useEffect(() => {
    const socket = new MentorSocket(sessionId, handleEvent, handleSocketStatus)
    socket.connect()
    socketRef.current = socket
    return () => socket.close()
  }, [sessionId, handleEvent, handleSocketStatus])

  const analyze = useCallback(() => {
    if (!socketRef.current || !connected || busy) return
    speech.stop()
    sandboxSummariesRef.current = {}
    setSubmittedCode(codeRef.current)
    setEvents([])
    setMessages([])
    setIssues([])
    setActiveIssueId(null)
    setAwaiting(null)
    setHighlight(null)
    setHoverHighlight(null)
    setActiveTab('code')
    setExpression('thinking')
    setGesture('idle')
    setBusy(true)
    socketRef.current.analyze(codeRef.current, filenameRef.current, modeRef.current)
  }, [busy, connected, speech])

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') {
        e.preventDefault()
        analyze()
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [analyze])

  const runStep = useCallback(
    (action: StepAction) => {
      if (!socketRef.current || !connected || busy) return
      speech.stop()
      setAwaiting(null)
      setExpression('thinking')
      setBusy(true)
      if (action === 'check_user_fix') {
        setSubmittedCode(codeRef.current)
        setMessages((prev) => [
          ...prev,
          {
            id: crypto.randomUUID(),
            role: 'user',
            category: 'user',
            label: 'You',
            text: 'Check my edited fix in the sandbox.',
          },
        ])
      }
      socketRef.current.step(action, codeRef.current, filenameRef.current, activeIssueRef.current)
    },
    [busy, connected, speech],
  )

  const selectIssue = useCallback(
    (issue: DetectedIssue) => {
      setActiveIssueId(issue.id)
      setActiveTab('code')
      if (issue.lines.length > 0) {
        setHighlight({
          file: 'main.py',
          lines: issue.lines,
          kind: issue.status === 'fixed' ? 'fix' : issue.kind === 'design' ? 'warning' : 'error',
          label: issue.symbol ?? issue.kind,
        })
        setGesture('point_screen')
      }
      if (socketRef.current && connected && !busy && issue.status === 'open') {
        socketRef.current.step('focus_issue', codeRef.current, filenameRef.current, issue.id)
      }
    },
    [busy, connected],
  )

  const sendChat = useCallback(
    (question: string, lines: number[] = []) => {
      if (!socketRef.current || !connected || busy) return
      speech.stop()
      const userMsg: ThreadMessage = {
        id: crypto.randomUUID(),
        role: 'user',
        category: 'user',
        label: 'You',
        text: question,
        highlight:
          lines.length > 0
            ? { file: 'main.py', lines, kind: 'info', label: 'selected' }
            : null,
      }
      setMessages((prev) => [...prev, userMsg])
      setExpression('thinking')
      setGesture(lines.length > 0 ? 'point_screen' : 'idle')
      if (lines.length > 0) {
        setHighlight({ file: 'main.py', lines, kind: 'info', label: 'question' })
      }
      setBusy(true)
      socketRef.current.chat(question, codeRef.current, lines, filenameRef.current)
    },
    [busy, connected, speech],
  )

  const { proposedFix, beforeCode, testCode } = useMemo(() => {
    let fix: string | null = null
    let before: string | null = null
    let tests: string | null = null
    for (const event of events) {
      if (event.panel?.kind === 'diff') {
        if (typeof event.panel.payload.after === 'string') fix = event.panel.payload.after
        if (typeof event.panel.payload.before === 'string') before = event.panel.payload.before
      }
      if (
        event.panel?.kind === 'test_report' &&
        event.panel.payload.phase === 'generated' &&
        typeof event.panel.payload.test_code === 'string'
      ) {
        tests = event.panel.payload.test_code
      }
    }
    return { proposedFix: fix, beforeCode: before, testCode: tests }
  }, [events])

  const mentorBeats = useMemo(() => messages.filter((m) => m.role === 'mentor'), [messages])
  const [selectedBeatId, setSelectedBeatId] = useState<string | null>(null)
  const currentBeatId = speech.activeId ?? selectedBeatId
  const currentBeatIndex = mentorBeats.findIndex((b) => b.id === currentBeatId)

  const focusMessage = useCallback(
    (msg: ThreadMessage, replaySpeech: boolean) => {
      setSelectedBeatId(msg.id)
      if (msg.highlight) {
        setHighlight(msg.highlight)
        setActiveTab('code')
      } else if (msg.targetTab === 'diff' && proposedFix) {
        setActiveTab('diff')
      } else if (msg.targetTab === 'tests' && testCode) {
        setActiveTab('tests')
      }
      if (msg.expression) setExpression(msg.expression)
      if (msg.gesture) setGesture(msg.gesture)
      if (replaySpeech) {
        speech.stop()
        speech.enqueue({ id: msg.id, text: msg.text })
      }
    },
    [proposedFix, speech, testCode],
  )

  const stepBeat = (delta: number) => {
    if (mentorBeats.length === 0) return
    const nextIdx = Math.max(
      0,
      Math.min(mentorBeats.length - 1, (currentBeatIndex < 0 ? 0 : currentBeatIndex) + delta),
    )
    focusMessage(mentorBeats[nextIdx], true)
  }

  const effectiveHighlight = hoverHighlight ?? highlight
  const focusLine = effectiveHighlight?.lines[0] ?? null
  const totalLines = useMemo(() => Math.max(1, code.split('\n').length), [code])
  const hasUserEdits = submittedCode !== null && code.trim() !== submittedCode.trim()

  const selectPreset = (presetId: string) => {
    const preset = CODE_PRESETS.find((p) => p.id === presetId)
    if (!preset) return
    setSelectedPreset(presetId)
    setFilename('main.py')
    setCode(preset.code)
    setSubmittedCode(null)
    setIssues([])
    setActiveIssueId(null)
    setAwaiting(null)
    setHighlight(null)
    setSelectedLines([])
    setActiveTab('code')
  }

  const handleUploadFile = (content: string, uploadedName: string) => {
    setFilename(uploadedName || 'main.py')
    setCode(content)
    setSubmittedCode(null)
    setIssues([])
    setActiveIssueId(null)
    setAwaiting(null)
    setHighlight(null)
    setSelectedLines([])
    setActiveTab('code')
  }

  const resetCode = () => {
    const preset = CODE_PRESETS.find((p) => p.id === selectedPreset) ?? CODE_PRESETS[0]
    setFilename('main.py')
    setCode(preset.code)
    setHighlight(null)
    setActiveTab('code')
  }

  const applyFix = () => {
    if (!proposedFix) return
    setCode(proposedFix)
    setSubmittedCode(proposedFix)
    setHighlight(null)
    setActiveTab('code')
  }

  const jumpToLine = (line: number) => {
    setActiveTab('code')
    setHighlight({ file: 'main.py', lines: [line], kind: 'warning', label: `line ${line}` })
    setGesture('point_screen')
  }

  return (
    <TooltipProvider delayDuration={250}>
      <div className="flex h-screen flex-col overflow-hidden bg-[#111110] text-[#ecebe4]">
        {/* Compact flat studio utility bar */}
        <header className="flex h-11 shrink-0 items-center justify-between gap-3 border-b border-[#2a2a26] bg-[#161614] px-4">
          <div className="flex items-center gap-3">
            <span className="font-editorial text-lg italic tracking-tight text-[#ecebe4]">
              Mentor
            </span>
            <span className="text-[#3d3d37]">/</span>
            <Select value={selectedPreset} onValueChange={selectPreset}>
              <SelectTrigger className="w-[210px]">
                <SelectValue placeholder="Choose snippet" />
              </SelectTrigger>
              <SelectContent>
                {CODE_PRESETS.map((preset) => (
                  <SelectItem key={preset.id} value={preset.id}>
                    {preset.label}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>

          <PipelineBar events={events} busy={busy} />

          <div className="flex items-center gap-2">
            {/* Guided vs Auto mode switch */}
            <div
              className="inline-flex h-7 items-center rounded-md border border-[#2a2a26] bg-[#121210] p-0.5 text-[11px]"
              title="Guided pauses so you can ask for hints or try fixing it; Auto runs all steps"
            >
              <button
                type="button"
                onClick={() => setMode('guided')}
                className={cn(
                  'rounded px-2 py-0.5 transition-colors cursor-pointer',
                  mode === 'guided'
                    ? 'bg-[#262521] text-[#ecebe4] font-medium'
                    : 'text-[#8e8d85] hover:text-[#d5d4cc]',
                )}
              >
                Guided
              </button>
              <button
                type="button"
                onClick={() => setMode('auto')}
                className={cn(
                  'rounded px-2 py-0.5 transition-colors cursor-pointer',
                  mode === 'auto'
                    ? 'bg-[#262521] text-[#ecebe4] font-medium'
                    : 'text-[#8e8d85] hover:text-[#d5d4cc]',
                )}
              >
                Auto
              </button>
            </div>

            <Select
              value={speech.selectedVoice}
              onValueChange={(id) => speech.previewVoice(id)}
            >
              <SelectTrigger className="w-[145px]" title="Mentor neural voice">
                <SelectValue placeholder="Voice" />
              </SelectTrigger>
              <SelectContent>
                {speech.voices.map((v) => (
                  <SelectItem key={v.id} value={v.id}>
                    {v.label}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>

            <Tooltip>
              <TooltipTrigger asChild>
                <Button
                  variant="outline"
                  size="icon"
                  onClick={() => speech.setMuted(!speech.muted)}
                  aria-label={speech.muted ? 'Unmute voice' : 'Mute voice'}
                >
                  {speech.muted ? (
                    <VolumeX className="h-3.5 w-3.5 text-[#8e8d85]" />
                  ) : (
                    <Volume2 className="h-3.5 w-3.5 text-[#ecebe4]" />
                  )}
                </Button>
              </TooltipTrigger>
              <TooltipContent>
                {speech.muted
                  ? 'Unmute voice'
                  : `Mute (${speech.engine === 'neural' ? 'Neural voice' : 'Browser fallback'})`}
              </TooltipContent>
            </Tooltip>

            <Button
              type="button"
              variant="default"
              size="sm"
              onClick={analyze}
              disabled={!connected || busy}
              title="Start review (Ctrl+Enter)"
            >
              {busy ? (
                <>
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  Working
                </>
              ) : (
                <>
                  <Play className="h-3 w-3 fill-current" />
                  Analyze
                </>
              )}
            </Button>
          </div>
        </header>

        {/* Edge-to-edge precision split workbench */}
        <main className="flex min-h-0 flex-1 flex-col overflow-y-auto lg:flex-row lg:overflow-hidden">
          <aside className="flex min-h-0 w-full shrink-0 flex-col border-b border-[#2a2a26] lg:w-[410px] lg:border-b-0 lg:border-r xl:w-[450px]">
            <AvatarView
              expression={expression}
              gesture={gesture}
              speaking={speech.speaking}
              sampleMouth={speech.sampleMouth}
              focusLine={focusLine}
              totalLines={totalLines}
              caption={speech.activeCaption}
              busy={busy}
              beatIndex={currentBeatIndex}
              beatCount={mentorBeats.length}
              onPrevBeat={() => stepBeat(-1)}
              onNextBeat={() => stepBeat(1)}
            />
            <ChatPanel
              messages={messages}
              issues={issues}
              activeIssueId={activeIssueId}
              activeMessageId={currentBeatId}
              awaiting={awaiting}
              hasUserEdits={hasUserEdits}
              connected={connected}
              busy={busy}
              speaking={speech.speaking}
              backendSttEnabled={Boolean(health?.stt_enabled)}
              selectedLines={selectedLines}
              onClearSelection={() => setSelectedLines([])}
              onSelectIssue={selectIssue}
              onSendChat={sendChat}
              onRunStep={runStep}
              onOpenTab={setActiveTab}
              onApplyFix={applyFix}
              onFocusMessage={focusMessage}
              onHoverLines={setHoverHighlight}
              onStopSpeech={speech.stop}
            />
          </aside>

          <section className="flex min-h-0 flex-1 flex-col">
            <CodeEditor
              code={code}
              filename={filename}
              onChange={setCode}
              onUploadFile={handleUploadFile}
              highlight={effectiveHighlight}
              activeTab={activeTab}
              onTabChange={setActiveTab}
              proposedFix={proposedFix}
              beforeCode={beforeCode}
              testCode={testCode}
              selectedLines={selectedLines}
              onSelectionChange={setSelectedLines}
              onAskSelection={(lines) => {
                const span =
                  lines.length === 1
                    ? `line ${lines[0]}`
                    : `lines ${lines[0]} to ${lines[lines.length - 1]}`
                sendChat(`Explain ${span} briefly.`, lines)
              }}
              onApplyFix={applyFix}
              onReset={resetCode}
            />
            <Panels
              events={events}
              onJumpToLine={jumpToLine}
              onAskLine={(line, prompt) => sendChat(prompt, [line])}
            />
          </section>
        </main>
      </div>
    </TooltipProvider>
  )
}
