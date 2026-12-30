import { useCallback, useEffect, useRef, useState } from 'react'

export interface NeuralVoiceOption {
  id: string
  label: string
}

export const DEFAULT_NEURAL_VOICES: NeuralVoiceOption[] = [
  { id: 'en-US-AvaNeural', label: 'Ava (US, Warm)' },
  { id: 'en-US-AriaNeural', label: 'Aria (US, Clear)' },
  { id: 'en-US-JennyNeural', label: 'Jenny (US, Natural)' },
  { id: 'en-US-EmmaNeural', label: 'Emma (US, Crisp)' },
  { id: 'en-GB-SoniaNeural', label: 'Sonia (UK, Calm)' },
]

export interface MouthWeights {
  aa: number
  ih: number
  ou: number
  ee: number
  oh: number
  volume: number
}

export interface SpeechItem {
  id?: string
  text: string
  onStart?: () => void
}

interface QueuedEntry {
  id: string | null
  clean: string
  onStart?: () => void
  audioPromise: Promise<ArrayBuffer | null>
}

const MALE_VOICE_RE =
  /\b(david|mark|george|ryan|guy|andrew|brian|christopher|eric|roger|steffan|daniel|alex|fred|male)\b/i

const PREFERRED_FEMALE_PATTERNS: RegExp[] = [
  /aria.*online|jenny.*online|emma.*online|ava.*online|sonia.*online/i,
  /\b(aria|jenny|zira|samantha|victoria|karen|moira|tessa|fiona)\b/i,
  /google us english|google uk english female/i,
]

export function sanitizeForSpeech(text: string): string {
  return text
    .replace(/```[\s\S]*?```/g, ' ')
    .replace(/`([^`]+)`/g, '$1')
    .replace(/\*\*([^*]+)\*\*/g, '$1')
    .replace(/\*([^*]+)\*/g, '$1')
    .replace(/^#{1,6}\s+/gm, '')
    .replace(/\s+/g, ' ')
    .trim()
}

function pickFallbackVoice(voices: SpeechSynthesisVoice[]): SpeechSynthesisVoice | undefined {
  if (voices.length === 0) return undefined
  const english = voices.filter((v) => v.lang.toLowerCase().startsWith('en'))
  const pool = english.length > 0 ? english : voices
  for (const pattern of PREFERRED_FEMALE_PATTERNS) {
    const match = pool.find((v) => pattern.test(v.name))
    if (match) return match
  }
  return pool.find((v) => !MALE_VOICE_RE.test(v.name)) ?? pool[0]
}

function waitForBrowserVoices(timeoutMs = 500): Promise<SpeechSynthesisVoice[]> {
  if (!('speechSynthesis' in window)) return Promise.resolve([])
  const now = window.speechSynthesis.getVoices()
  if (now.length > 0) return Promise.resolve(now)
  return new Promise((resolve) => {
    let done = false
    const finish = () => {
      if (done) return
      done = true
      window.speechSynthesis.removeEventListener('voiceschanged', onChange)
      window.clearTimeout(timer)
      resolve(window.speechSynthesis.getVoices())
    }
    const onChange = () => {
      if (window.speechSynthesis.getVoices().length > 0) finish()
    }
    window.speechSynthesis.addEventListener('voiceschanged', onChange)
    const timer = window.setTimeout(finish, timeoutMs)
  })
}

async function fetchNeuralAudio(text: string, voice: string): Promise<ArrayBuffer | null> {
  try {
    const resp = await fetch('/api/tts', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text, voice, rate: '+5%' }),
    })
    if (!resp.ok) return null
    return await resp.arrayBuffer()
  } catch {
    return null
  }
}

export interface MentorSpeech {
  speaking: boolean
  muted: boolean
  activeCaption: string | null
  activeId: string | null
  voices: NeuralVoiceOption[]
  selectedVoice: string
  engine: 'neural' | 'browser'
  setMuted: (muted: boolean) => void
  setSelectedVoice: (voiceId: string) => void
  previewVoice: (voiceId: string) => void
  enqueue: (item: SpeechItem) => void
  stop: () => void
  sampleMouth: () => MouthWeights
}

/**
 * Queued neural TTS engine backed by POST /api/tts (edge-tts) + Web Audio
 * AnalyserNode for real audio-amplitude lip-sync. Automatically prefetches the
 * next queued sentence and falls back to browser speechSynthesis if offline.
 */
export function useMentorSpeech(
  availableVoices: NeuralVoiceOption[] = DEFAULT_NEURAL_VOICES,
  defaultVoice = 'en-US-AvaNeural',
  initialSpeaking = false,
): MentorSpeech {
  const [speaking, setSpeaking] = useState(initialSpeaking)
  const [muted, setMutedState] = useState(false)
  const [activeCaption, setActiveCaption] = useState<string | null>(null)
  const [activeId, setActiveId] = useState<string | null>(null)
  const [selectedVoice, setSelectedVoiceState] = useState(defaultVoice)
  const [engine, setEngine] = useState<'neural' | 'browser'>('neural')

  const queueRef = useRef<QueuedEntry[]>([])
  const busyRef = useRef(false)
  const mutedRef = useRef(false)
  const voiceRef = useRef(defaultVoice)
  const runIdRef = useRef(0)
  const audioCtxRef = useRef<AudioContext | null>(null)
  const analyserRef = useRef<AnalyserNode | null>(null)
  const sourceRef = useRef<AudioBufferSourceNode | null>(null)
  const timeBufRef = useRef<Uint8Array<ArrayBuffer> | null>(null)
  const freqBufRef = useRef<Uint8Array<ArrayBuffer> | null>(null)
  const neuralActiveRef = useRef(false)
  const speakingRef = useRef(initialSpeaking)
  const watchdogRef = useRef<number | null>(null)

  useEffect(() => {
    speakingRef.current = speaking
  }, [speaking])

  useEffect(() => {
    if ('speechSynthesis' in window) {
      window.speechSynthesis.getVoices()
    }
  }, [])

  const ensureAudioGraph = useCallback(() => {
    if (!audioCtxRef.current) {
      const Ctx = window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext
      const ctx = new Ctx()
      const analyser = ctx.createAnalyser()
      analyser.fftSize = 256
      analyser.smoothingTimeConstant = 0.55
      analyser.connect(ctx.destination)
      audioCtxRef.current = ctx
      analyserRef.current = analyser
      timeBufRef.current = new Uint8Array(new ArrayBuffer(analyser.fftSize))
      freqBufRef.current = new Uint8Array(new ArrayBuffer(analyser.frequencyBinCount))
    }
    if (audioCtxRef.current.state === 'suspended') {
      void audioCtxRef.current.resume()
    }
    return { ctx: audioCtxRef.current, analyser: analyserRef.current! }
  }, [])

  const clearWatchdog = () => {
    if (watchdogRef.current !== null) {
      window.clearTimeout(watchdogRef.current)
      watchdogRef.current = null
    }
  }

  const playBrowserFallback = useCallback(
    (entry: QueuedEntry, currentRun: number): Promise<void> => {
      return new Promise((resolve) => {
        if (!('speechSynthesis' in window)) {
          resolve()
          return
        }
        setEngine('browser')
        neuralActiveRef.current = false
        void waitForBrowserVoices(500).then((browserVoices) => {
          if (currentRun !== runIdRef.current || mutedRef.current) {
            resolve()
            return
          }
          const voice = pickFallbackVoice(browserVoices)
          const utterance = new SpeechSynthesisUtterance(entry.clean)
          if (voice) {
            utterance.voice = voice
            utterance.lang = voice.lang
          }
          utterance.rate = 1.04
          const done = () => {
            clearWatchdog()
            resolve()
          }
          utterance.onend = done
          utterance.onerror = done
          clearWatchdog()
          watchdogRef.current = window.setTimeout(done, Math.max(15000, entry.clean.length * 120))
          window.speechSynthesis.speak(utterance)
          window.speechSynthesis.resume()
        })
      })
    },
    [],
  )

  const playNeuralBuffer = useCallback(
    async (raw: ArrayBuffer, currentRun: number): Promise<boolean> => {
      try {
        const { ctx, analyser } = ensureAudioGraph()
        const decoded = await ctx.decodeAudioData(raw.slice(0))
        if (currentRun !== runIdRef.current || mutedRef.current) return true

        setEngine('neural')
        neuralActiveRef.current = true
        await new Promise<void>((resolve) => {
          const source = ctx.createBufferSource()
          source.buffer = decoded
          source.connect(analyser)
          sourceRef.current = source
          source.onended = () => {
            if (sourceRef.current === source) sourceRef.current = null
            neuralActiveRef.current = false
            resolve()
          }
          source.start(0)
        })
        return true
      } catch {
        neuralActiveRef.current = false
        return false
      }
    },
    [ensureAudioGraph],
  )

  const pump = useCallback(async () => {
    if (busyRef.current || mutedRef.current) return
    const next = queueRef.current.shift()
    if (!next) {
      setSpeaking(false)
      setActiveCaption(null)
      setActiveId(null)
      return
    }

    busyRef.current = true
    const currentRun = runIdRef.current

    next.onStart?.()
    setSpeaking(true)
    setActiveCaption(next.clean)
    setActiveId(next.id)

    const raw = await next.audioPromise
    if (currentRun !== runIdRef.current || mutedRef.current) {
      busyRef.current = false
      return
    }

    let played = false
    if (raw) {
      played = await playNeuralBuffer(raw, currentRun)
    }
    if (!played && currentRun === runIdRef.current && !mutedRef.current) {
      await playBrowserFallback(next, currentRun)
    }

    if (currentRun === runIdRef.current) {
      busyRef.current = false
      void pump()
    }
  }, [playBrowserFallback, playNeuralBuffer])

  const stop = useCallback(() => {
    runIdRef.current += 1
    queueRef.current = []
    busyRef.current = false
    neuralActiveRef.current = false
    clearWatchdog()
    if (sourceRef.current) {
      try {
        sourceRef.current.stop()
      } catch {
        // already stopped
      }
      sourceRef.current = null
    }
    if ('speechSynthesis' in window) {
      window.speechSynthesis.cancel()
    }
    setSpeaking(false)
    setActiveCaption(null)
    setActiveId(null)
  }, [])

  const enqueue = useCallback(
    (item: SpeechItem) => {
      const clean = sanitizeForSpeech(item.text)
      if (!clean) return
      if (mutedRef.current) {
        item.onStart?.()
        return
      }
      // Start synthesizing neural audio immediately so queued sentences have zero gap.
      const audioPromise = fetchNeuralAudio(clean, voiceRef.current)
      queueRef.current.push({
        id: item.id ?? null,
        clean,
        onStart: item.onStart,
        audioPromise,
      })
      void pump()
    },
    [pump],
  )

  const setMuted = useCallback(
    (nextMuted: boolean) => {
      mutedRef.current = nextMuted
      setMutedState(nextMuted)
      if (nextMuted) stop()
    },
    [stop],
  )

  const setSelectedVoice = useCallback((voiceId: string) => {
    voiceRef.current = voiceId
    setSelectedVoiceState(voiceId)
  }, [])

  const previewVoice = useCallback(
    (voiceId: string) => {
      setSelectedVoice(voiceId)
      stop()
      if (!mutedRef.current) {
        enqueue({ text: 'Hi, I am your Python mentor. Highlight any lines and ask me anything.' })
      }
    },
    [enqueue, setSelectedVoice, stop],
  )

  /**
   * Called each animation frame by AvatarView.
   * Uses real Web Audio AnalyserNode energy & spectral bands during neural playback.
   */
  const sampleMouth = useCallback((): MouthWeights => {
    if (!speakingRef.current) {
      return { aa: 0, ih: 0, ou: 0, ee: 0, oh: 0, volume: 0 }
    }

    const analyser = analyserRef.current
    const timeBuf = timeBufRef.current
    const freqBuf = freqBufRef.current

    if (neuralActiveRef.current && analyser && timeBuf && freqBuf) {
      analyser.getByteTimeDomainData(timeBuf)
      analyser.getByteFrequencyData(freqBuf)

      let sumSq = 0
      for (let i = 0; i < timeBuf.length; i++) {
        const centered = (timeBuf[i] - 128) / 128
        sumSq += centered * centered
      }
      const rms = Math.sqrt(sumSq / timeBuf.length)
      const volume = Math.min(1, Math.max(0, (rms - 0.015) * 5.2))
      if (volume < 0.03) {
        return { aa: 0, ih: 0, ou: 0, ee: 0, oh: 0, volume: 0 }
      }

      const avgBand = (start: number, end: number) => {
        let total = 0
        const hi = Math.min(end, freqBuf.length)
        for (let i = start; i < hi; i++) total += freqBuf[i]
        return total / Math.max(1, hi - start) / 255
      }

      // Approximate vowel formants from low / mid / upper voice frequency bands
      const low = avgBand(2, 10)   // ~350-1700 Hz (oh / ou / aa)
      const mid = avgBand(10, 26)  // ~1700-4400 Hz (aa / ee)
      const high = avgBand(26, 52) // ~4400-8800 Hz (ih / ee sibilants)

      return {
        aa: Math.min(0.88, volume * (0.45 + mid * 0.9)),
        oh: Math.min(0.65, volume * low * 1.1),
        ou: Math.min(0.55, volume * low * 0.8),
        ee: Math.min(0.55, volume * (mid * 0.6 + high * 0.5)),
        ih: Math.min(0.5, volume * high * 1.1),
        volume,
      }
    }

    // Fallback envelope when using browser speechSynthesis or dev ?speaking=1
    const t = performance.now() / 1000
    const env = 0.25 + 0.4 * Math.abs(Math.sin(t * 9.5))
    return {
      aa: env * 0.7,
      oh: Math.max(0, Math.sin(t * 6.3)) * 0.3,
      ou: Math.max(0, Math.cos(t * 5.1)) * 0.22,
      ee: Math.max(0, Math.sin(t * 11.2 + 1)) * 0.25,
      ih: Math.max(0, Math.cos(t * 8.4)) * 0.2,
      volume: env,
    }
  }, [])

  useEffect(() => stop, [stop])

  return {
    speaking,
    muted,
    activeCaption,
    activeId,
    voices: availableVoices.length > 0 ? availableVoices : DEFAULT_NEURAL_VOICES,
    selectedVoice,
    engine,
    setMuted,
    setSelectedVoice,
    previewVoice,
    enqueue,
    stop,
    sampleMouth,
  }
}
