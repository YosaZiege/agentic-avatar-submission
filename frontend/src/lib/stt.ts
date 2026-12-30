import { useCallback, useRef, useState } from 'react'

interface Transcription {
  text: string
  language?: string | null
  duration?: number | null
  model?: string | null
}

interface SpeechRecognitionLike {
  lang: string
  interimResults: boolean
  continuous: boolean
  onresult: ((event: { results: ArrayLike<ArrayLike<{ transcript: string }> & { isFinal: boolean }> }) => void) | null
  onerror: ((event: { error: string }) => void) | null
  onend: (() => void) | null
  start: () => void
  stop: () => void
}

function getBrowserRecognition(): (new () => SpeechRecognitionLike) | null {
  const w = window as unknown as {
    SpeechRecognition?: new () => SpeechRecognitionLike
    webkitSpeechRecognition?: new () => SpeechRecognitionLike
  }
  return w.SpeechRecognition ?? w.webkitSpeechRecognition ?? null
}

export interface PushToTalk {
  recording: boolean
  transcribing: boolean
  interim: string | null
  error: string | null
  mode: 'whisper' | 'browser' | 'unavailable'
  toggle: () => Promise<void>
  clearError: () => void
}

/**
 * Push-to-talk voice input:
 * - Uses backend Faster-Whisper (/api/stt) when backendSttEnabled is true.
 * - Otherwise uses the browser's built-in Web Speech API so voice Q&A works
 *   immediately on Chrome/Edge with zero extra setup.
 */
export function usePushToTalk(
  onTranscript: (text: string) => void,
  backendSttEnabled = false,
): PushToTalk {
  const [recording, setRecording] = useState(false)
  const [transcribing, setTranscribing] = useState(false)
  const [interim, setInterim] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  const recorderRef = useRef<MediaRecorder | null>(null)
  const recognitionRef = useRef<SpeechRecognitionLike | null>(null)
  const chunksRef = useRef<Blob[]>([])
  const onTranscriptRef = useRef(onTranscript)
  onTranscriptRef.current = onTranscript

  const browserSupported = typeof window !== 'undefined' && getBrowserRecognition() !== null
  const mode: PushToTalk['mode'] = backendSttEnabled
    ? 'whisper'
    : browserSupported
      ? 'browser'
      : 'unavailable'

  const stop = useCallback(() => {
    if (recorderRef.current) {
      recorderRef.current.stop()
      recorderRef.current = null
    }
    if (recognitionRef.current) {
      recognitionRef.current.stop()
      recognitionRef.current = null
    }
    setRecording(false)
  }, [])

  const startWhisper = useCallback(async () => {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
    const recorder = new MediaRecorder(stream)
    chunksRef.current = []
    recorder.ondataavailable = (event) => {
      if (event.data.size > 0) chunksRef.current.push(event.data)
    }
    recorder.onstop = async () => {
      stream.getTracks().forEach((track) => track.stop())
      const blob = new Blob(chunksRef.current, { type: recorder.mimeType || 'audio/webm' })
      const form = new FormData()
      form.append('audio', blob, 'clip.webm')
      setTranscribing(true)
      try {
        const response = await fetch('/api/stt', { method: 'POST', body: form })
        const body = await response.json()
        if (!response.ok) throw new Error(body.detail ?? `HTTP ${response.status}`)
        const text = ((body as Transcription).text || '').trim()
        if (text) onTranscriptRef.current(text)
        else setError('Nothing heard — try speaking a little closer to the mic.')
      } catch (err) {
        setError(err instanceof Error ? err.message : String(err))
      } finally {
        setTranscribing(false)
      }
    }
    recorder.start()
    recorderRef.current = recorder
    setRecording(true)
  }, [])

  const startBrowserSpeech = useCallback(() => {
    const Ctor = getBrowserRecognition()
    if (!Ctor) {
      setError('Browser speech recognition is unavailable; enable STT_ENABLED=true on backend.')
      return
    }
    const rec = new Ctor()
    rec.lang = 'en-US'
    rec.interimResults = true
    rec.continuous = false
    let latest = ''

    rec.onresult = (event) => {
      let finalText = ''
      let interimText = ''
      for (let i = 0; i < event.results.length; i++) {
        const res = event.results[i]
        const text = res[0]?.transcript ?? ''
        if (res.isFinal) finalText += text
        else interimText += text
      }
      latest = (finalText || interimText).trim()
      setInterim(latest || null)
    }
    rec.onerror = (event) => {
      if (event.error !== 'no-speech' && event.error !== 'aborted') {
        setError(`Mic error: ${event.error}`)
      }
      setRecording(false)
      setInterim(null)
    }
    rec.onend = () => {
      recognitionRef.current = null
      setRecording(false)
      setInterim(null)
      if (latest) onTranscriptRef.current(latest)
    }

    recognitionRef.current = rec
    setRecording(true)
    rec.start()
  }, [])

  const toggle = useCallback(async () => {
    setError(null)
    if (recording) {
      stop()
      return
    }
    try {
      if (backendSttEnabled) await startWhisper()
      else startBrowserSpeech()
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
      setRecording(false)
    }
  }, [backendSttEnabled, recording, startBrowserSpeech, startWhisper, stop])

  const clearError = useCallback(() => setError(null), [])

  return { recording, transcribing, interim, error, mode, toggle, clearError }
}
