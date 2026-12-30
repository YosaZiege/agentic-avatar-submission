import Editor, { DiffEditor } from '@monaco-editor/react'
import type { BeforeMount, OnMount } from '@monaco-editor/react'
import { Check, Copy, MessageSquare, RotateCcw, Upload } from 'lucide-react'
import { useEffect, useRef, useState, type ChangeEvent, type DragEvent } from 'react'
import { cn } from '../lib/utils'
import type { Highlight } from '../types'
import { Button } from './ui/button'

type EditorInstance = Parameters<OnMount>[0]
type Monaco = Parameters<OnMount>[1]
type Decorations = ReturnType<EditorInstance['createDecorationsCollection']>

export type EditorTab = 'code' | 'diff' | 'tests'

interface Props {
  code: string
  filename?: string
  onChange: (value: string) => void
  onUploadFile?: (content: string, filename: string) => void
  highlight: Highlight | null
  activeTab: EditorTab
  onTabChange: (tab: EditorTab) => void
  proposedFix: string | null
  beforeCode: string | null
  testCode: string | null
  selectedLines: number[]
  onSelectionChange: (lines: number[]) => void
  onAskSelection: (lines: number[]) => void
  onApplyFix: () => void
  onReset: () => void
}

const HIGHLIGHT_CLASS: Record<Highlight['kind'], string> = {
  error: 'monaco-line-error',
  warning: 'monaco-line-warning',
  info: 'monaco-line-info',
  fix: 'monaco-line-fix',
}

const defineGraphiteTheme: BeforeMount = (monaco) => {
  monaco.editor.defineTheme('mentor-graphite', {
    base: 'vs-dark',
    inherit: true,
    rules: [],
    colors: {
      'editor.background': '#111110',
      'editor.foreground': '#ecebe4',
      'editor.lineHighlightBackground': '#1a1a17',
      'editor.selectionBackground': '#d9773638',
      'editorLineNumber.foreground': '#55544e',
      'editorLineNumber.activeForeground': '#c4c3bb',
      'editorGutter.background': '#111110',
      'diffEditor.insertedTextBackground': '#43a06e22',
      'diffEditor.removedTextBackground': '#d9534f22',
      'diffEditor.insertedLineBackground': '#43a06e14',
      'diffEditor.removedLineBackground': '#d9534f14',
    },
  })
}

export function CodeEditor({
  code,
  filename = 'main.py',
  onChange,
  onUploadFile,
  highlight,
  activeTab,
  onTabChange,
  proposedFix,
  beforeCode,
  testCode,
  selectedLines,
  onSelectionChange,
  onAskSelection,
  onApplyFix,
  onReset,
}: Props) {
  const editorRef = useRef<EditorInstance | null>(null)
  const monacoRef = useRef<Monaco | null>(null)
  const decorationsRef = useRef<Decorations | null>(null)
  const fontCleanupRef = useRef<(() => void) | null>(null)
  const fileInputRef = useRef<HTMLInputElement | null>(null)
  const onSelectionRef = useRef(onSelectionChange)
  onSelectionRef.current = onSelectionChange

  const [applied, setApplied] = useState(false)
  const [copied, setCopied] = useState(false)
  const [dragging, setDragging] = useState(false)

  const loadFile = (file: File) => {
    if (!file.name.endsWith('.py') && !file.type.startsWith('text/')) return
    const reader = new FileReader()
    reader.onload = () => {
      const text = typeof reader.result === 'string' ? reader.result : ''
      if (!text.trim()) return
      if (onUploadFile) onUploadFile(text, file.name)
      else onChange(text)
    }
    reader.readAsText(file)
  }

  const handleFileChange = (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0]
    if (file) loadFile(file)
    event.target.value = ''
  }

  const handleDragOver = (event: DragEvent<HTMLDivElement>) => {
    if (event.dataTransfer.types.includes('Files')) {
      event.preventDefault()
      setDragging(true)
    }
  }

  const handleDrop = (event: DragEvent<HTMLDivElement>) => {
    event.preventDefault()
    setDragging(false)
    const file = event.dataTransfer.files?.[0]
    if (file) loadFile(file)
  }

  const handleMount: OnMount = (editor, monaco) => {
    editorRef.current = editor
    monacoRef.current = monaco
    decorationsRef.current = editor.createDecorationsCollection([])
    monaco.editor.setTheme('mentor-graphite')

    // Monaco caches character widths on first render. If the JetBrains Mono webfont
    // finishes loading afterwards, the caret stays positioned with the fallback font
    // metrics and lags behind the end of the line. Re-measure whenever fonts load.
    fontCleanupRef.current?.()
    const remeasure = () => monaco.editor.remeasureFonts()
    let disposed = false
    void document.fonts?.ready.then(() => {
      if (!disposed) remeasure()
    })
    document.fonts?.addEventListener('loadingdone', remeasure)
    fontCleanupRef.current = () => {
      disposed = true
      document.fonts?.removeEventListener('loadingdone', remeasure)
    }

    editor.onDidChangeCursorSelection((event) => {
      const sel = event.selection
      if (sel.isEmpty()) {
        onSelectionRef.current([])
        return
      }
      const start = Math.min(sel.startLineNumber, sel.endLineNumber)
      const end = Math.max(sel.startLineNumber, sel.endLineNumber)
      const lines: number[] = []
      for (let line = start; line <= end && lines.length < 20; line++) {
        lines.push(line)
      }
      onSelectionRef.current(lines)
    })
  }

  useEffect(() => () => fontCleanupRef.current?.(), [])

  useEffect(() => {
    const editor = editorRef.current
    const monaco = monacoRef.current
    const decorations = decorationsRef.current
    if (!editor || !monaco || !decorations) return
    if (!highlight || highlight.lines.length === 0) {
      decorations.set([])
      return
    }
    decorations.set(
      highlight.lines.map((line) => ({
        range: new monaco.Range(line, 1, line, 1),
        options: {
          isWholeLine: true,
          className: HIGHLIGHT_CLASS[highlight.kind],
          hoverMessage: { value: highlight.label ?? highlight.kind },
        },
      })),
    )
    editor.revealLineInCenterIfOutsideViewport(highlight.lines[0])
  }, [highlight, activeTab])

  const selectionLabel =
    selectedLines.length === 1
      ? `L${selectedLines[0]}`
      : selectedLines.length > 1
        ? `L${selectedLines[0]}–${selectedLines[selectedLines.length - 1]}`
        : null

  const handleApply = () => {
    onApplyFix()
    setApplied(true)
    window.setTimeout(() => setApplied(false), 1600)
  }

  const handleCopyFix = async () => {
    if (!proposedFix) return
    await navigator.clipboard.writeText(proposedFix)
    setCopied(true)
    window.setTimeout(() => setCopied(false), 1600)
  }

  return (
    <div
      className={cn(
        'relative flex min-h-0 flex-1 flex-col bg-[#111110]',
        dragging && 'ring-1 ring-inset ring-[#d97736]',
      )}
      onDragOver={handleDragOver}
      onDragLeave={() => setDragging(false)}
      onDrop={handleDrop}
    >
      <input
        ref={fileInputRef}
        type="file"
        accept=".py,text/x-python,text/plain"
        onChange={handleFileChange}
        className="hidden"
      />
      {/* Flat IDE tab bar */}
      <div className="flex h-9 shrink-0 items-center justify-between gap-2 border-b border-[#2a2a26] bg-[#161614] px-3">
        <div className="flex h-full items-center gap-1">
          <button
            type="button"
            onClick={() => onTabChange('code')}
            className={cn(
              'flex h-full items-center gap-1.5 border-b-2 px-2.5 font-mono text-xs transition-colors cursor-pointer',
              activeTab === 'code'
                ? 'border-[#d97736] text-[#ecebe4]'
                : 'border-transparent text-[#8e8d85] hover:text-[#d5d4cc]',
            )}
          >
            {filename}
          </button>
          <button
            type="button"
            onClick={() => onTabChange('diff')}
            disabled={!proposedFix}
            className={cn(
              'flex h-full items-center gap-1.5 border-b-2 px-2.5 text-xs transition-colors cursor-pointer disabled:cursor-not-allowed disabled:opacity-35',
              activeTab === 'diff'
                ? 'border-[#d97736] text-[#ecebe4]'
                : 'border-transparent text-[#8e8d85] hover:text-[#d5d4cc]',
            )}
          >
            <span>Proposed diff</span>
            {proposedFix && <span className="h-1.5 w-1.5 rounded-full bg-[#43a06e]" />}
          </button>
          <button
            type="button"
            onClick={() => onTabChange('tests')}
            disabled={!testCode}
            className={cn(
              'flex h-full items-center gap-1.5 border-b-2 px-2.5 font-mono text-xs transition-colors cursor-pointer disabled:cursor-not-allowed disabled:opacity-35',
              activeTab === 'tests'
                ? 'border-[#d97736] text-[#ecebe4]'
                : 'border-transparent text-[#8e8d85] hover:text-[#d5d4cc]',
            )}
          >
            test_main.py
          </button>
        </div>

        <div className="flex items-center gap-1.5">
          {activeTab === 'code' && selectionLabel && (
            <Button
              variant="secondary"
              size="xs"
              onClick={() => onAskSelection(selectedLines)}
              className="border-[#4a3424] bg-[#241d17] text-[#eb9a63] hover:bg-[#2d241c]"
            >
              <MessageSquare className="h-3 w-3" />
              Ask about {selectionLabel}
            </Button>
          )}

          {proposedFix && activeTab === 'diff' && (
            <Button variant="outline" size="xs" onClick={handleCopyFix}>
              {copied ? <Check className="h-3 w-3 text-[#43a06e]" /> : <Copy className="h-3 w-3" />}
              {copied ? 'Copied' : 'Copy'}
            </Button>
          )}

          {proposedFix && (
            <Button variant="success" size="xs" onClick={handleApply}>
              {applied ? <Check className="h-3 w-3" /> : null}
              {applied ? 'Applied' : 'Apply fix'}
            </Button>
          )}

          <Button
            variant="ghost"
            size="icon"
            onClick={() => fileInputRef.current?.click()}
            title="Upload a .py file (or drag and drop)"
            className="h-6 w-6"
          >
            <Upload className="h-3.5 w-3.5" />
          </Button>

          <Button
            variant="ghost"
            size="icon"
            onClick={onReset}
            title="Reset code to preset"
            className="h-6 w-6"
          >
            <RotateCcw className="h-3.5 w-3.5" />
          </Button>
        </div>
      </div>

      {/* Editor surface */}
      <div className="min-h-0 flex-1">
        {activeTab === 'code' && (
          <Editor
            height="100%"
            defaultLanguage="python"
            theme="mentor-graphite"
            beforeMount={defineGraphiteTheme}
            value={code}
            onChange={(value) => onChange(value ?? '')}
            onMount={handleMount}
            options={{
              minimap: { enabled: false },
              fontSize: 13.5,
              lineHeight: 22,
              lineNumbers: 'on',
              scrollBeyondLastLine: false,
              padding: { top: 14, bottom: 14 },
              glyphMargin: false,
              renderLineHighlight: 'all',
              fontFamily: "'JetBrains Mono', 'Cascadia Code', ui-monospace, monospace",
            }}
          />
        )}

        {activeTab === 'diff' && proposedFix && (
          <DiffEditor
            height="100%"
            language="python"
            theme="mentor-graphite"
            beforeMount={defineGraphiteTheme}
            original={beforeCode ?? code}
            modified={proposedFix}
            options={{
              readOnly: true,
              renderSideBySide: true,
              minimap: { enabled: false },
              fontSize: 13,
              lineHeight: 21,
              scrollBeyondLastLine: false,
              fontFamily: "'JetBrains Mono', 'Cascadia Code', ui-monospace, monospace",
            }}
          />
        )}

        {activeTab === 'tests' && testCode && (
          <Editor
            height="100%"
            defaultLanguage="python"
            theme="mentor-graphite"
            beforeMount={defineGraphiteTheme}
            value={testCode}
            options={{
              readOnly: true,
              minimap: { enabled: false },
              fontSize: 13,
              lineHeight: 21,
              scrollBeyondLastLine: false,
              padding: { top: 14, bottom: 14 },
              fontFamily: "'JetBrains Mono', 'Cascadia Code', ui-monospace, monospace",
            }}
          />
        )}
      </div>
    </div>
  )
}
