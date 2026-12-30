import { useEffect, useRef, useState } from 'react'
import * as THREE from 'three'
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js'
import { VRMLoaderPlugin, VRMUtils } from '@pixiv/three-vrm'
import type { VRM } from '@pixiv/three-vrm'
import { ChevronLeft, ChevronRight, RotateCcw } from 'lucide-react'
import type { MouthWeights } from '../lib/tts'
import type { Expression, Gesture } from '../types'

interface Props {
  expression: Expression
  gesture: Gesture
  speaking: boolean
  sampleMouth: () => MouthWeights
  focusLine?: number | null
  totalLines?: number
  caption?: string | null
  busy?: boolean
  beatIndex?: number
  beatCount?: number
  onPrevBeat?: () => void
  onNextBeat?: () => void
}

const EXPRESSION_PRESETS: Record<Expression, string> = {
  neutral: 'relaxed',
  thinking: 'relaxed',
  happy: 'happy',
  confused: 'surprised',
  concerned: 'sad',
}

const VOWELS: (keyof Omit<MouthWeights, 'volume'>)[] = ['aa', 'ih', 'ou', 'ee', 'oh']

/**
 * Interactive 3D VRM mentor stage:
 * - Real audio-amplitude + frequency-band lip-sync driven by Web Audio AnalyserNode.
 * - Dynamic VRM lookAt eye & head tracking that turns toward highlighted lines in
 *   the code editor on the right, and returns eye contact to the user when chatting.
 * - Natural eye blinking, subtle idle breathing, and drag-to-orbit camera yaw.
 */
export function AvatarView({
  expression,
  gesture,
  speaking,
  sampleMouth,
  focusLine = null,
  totalLines = 12,
  caption,
  busy = false,
  beatIndex = -1,
  beatCount = 0,
  onPrevBeat,
  onNextBeat,
}: Props) {
  const containerRef = useRef<HTMLDivElement>(null)
  const expressionRef = useRef(expression)
  const gestureRef = useRef(gesture)
  const speakingRef = useRef(speaking)
  const sampleMouthRef = useRef(sampleMouth)
  const focusLineRef = useRef(focusLine)
  const totalLinesRef = useRef(totalLines)
  const targetYawRef = useRef(0)
  const currentYawRef = useRef(0)
  const draggingRef = useRef(false)
  const lastXRef = useRef(0)
  const pointerRef = useRef({ x: 0, y: 0 })
  const [loadedModel, setLoadedModel] = useState(false)

  expressionRef.current = expression
  gestureRef.current = gesture
  speakingRef.current = speaking
  sampleMouthRef.current = sampleMouth
  focusLineRef.current = focusLine
  totalLinesRef.current = Math.max(1, totalLines)

  useEffect(() => {
    const onWindowMove = (e: MouseEvent) => {
      pointerRef.current = {
        x: (e.clientX / Math.max(1, window.innerWidth)) * 2 - 1,
        y: -((e.clientY / Math.max(1, window.innerHeight)) * 2 - 1),
      }
    }
    window.addEventListener('mousemove', onWindowMove, { passive: true })
    return () => window.removeEventListener('mousemove', onWindowMove)
  }, [])

  useEffect(() => {
    const container = containerRef.current
    if (!container) return
    let disposed = false

    const scene = new THREE.Scene()
    const camera = new THREE.PerspectiveCamera(25, 1, 0.1, 20)
    camera.position.set(0, 1.4, 1.75)
    camera.lookAt(0, 1.32, 0)

    const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true })
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2))
    renderer.outputColorSpace = THREE.SRGBColorSpace
    renderer.toneMapping = THREE.ACESFilmicToneMapping
    renderer.toneMappingExposure = 1.02
    renderer.domElement.style.display = 'block'
    renderer.domElement.style.width = '100%'
    renderer.domElement.style.height = '100%'
    container.appendChild(renderer.domElement)

    // Warm daylight-calibrated studio lighting (no neon purple/cyan)
    scene.add(new THREE.HemisphereLight(0xf6f1e7, 0x1e1d1a, 1.35))
    const key = new THREE.DirectionalLight(0xfff7eb, 1.6)
    key.position.set(1.6, 2.1, 2.2)
    scene.add(key)
    const rimWarm = new THREE.DirectionalLight(0xe08a4b, 0.85)
    rimWarm.position.set(-1.9, 1.5, -1.2)
    scene.add(rimWarm)
    const fill = new THREE.DirectionalLight(0xd9e1e8, 0.45)
    fill.position.set(-1.4, 1.2, 1.8)
    scene.add(fill)

    const lookAtTarget = new THREE.Object3D()
    lookAtTarget.position.set(0, 1.4, 2.0)
    scene.add(lookAtTarget)

    let vrm: VRM | null = null
    let headWorldY = 1.4
    const avatarRoot = new THREE.Group()
    scene.add(avatarRoot)

    const loader = new GLTFLoader()
    loader.register((parser) => new VRMLoaderPlugin(parser))
    loader.load(
      '/models/avatar.vrm',
      (gltf) => {
        const loaded = gltf.userData.vrm as VRM | undefined
        if (!loaded) return
        if (disposed) {
          VRMUtils.deepDispose(loaded.scene)
          return
        }
        vrm = loaded
        VRMUtils.removeUnnecessaryJoints(vrm.scene)
        VRMUtils.rotateVRM0(vrm)
        avatarRoot.add(vrm.scene)

        if (vrm.lookAt) {
          vrm.lookAt.target = lookAtTarget
        }

        vrm.scene.updateMatrixWorld(true)
        const box = new THREE.Box3().setFromObject(vrm.scene)
        const headBone = vrm.humanoid?.getNormalizedBoneNode('head')
        if (headBone) {
          const headPos = new THREE.Vector3()
          headBone.getWorldPosition(headPos)
          headWorldY = headPos.y
        } else {
          headWorldY = box.max.y - 0.16
        }
        // Frame with comfortable headroom above the top of hair (box.max.y) down to chest
        const topY = Number.isFinite(box.max.y) ? box.max.y : headWorldY + 0.22
        const centerY = topY - 0.34
        camera.fov = 26
        camera.position.set(0, centerY + 0.05, 2.05)
        camera.lookAt(0, centerY, 0)
        camera.updateProjectionMatrix()
        lookAtTarget.position.set(0, headWorldY, 2.0)
        setLoadedModel(true)
      },
      undefined,
      () => {
        // Avatar model missing; stage stays clean
      },
    )

    const resize = () => {
      const width = Math.max(1, container.clientWidth)
      const height = Math.max(1, container.clientHeight)
      renderer.setSize(width, height, false)
      camera.aspect = width / height
      camera.updateProjectionMatrix()
    }
    resize()
    const observer = new ResizeObserver(resize)
    observer.observe(container)

    const clock = new THREE.Clock()
    const weights: Record<string, number> = {}
    let nextBlink = 2.2
    let blinkProgress = -1
    let frame = 0

    const animate = () => {
      frame = requestAnimationFrame(animate)
      const delta = Math.min(clock.getDelta(), 0.1)
      const t = clock.elapsedTime

      currentYawRef.current +=
        (targetYawRef.current - currentYawRef.current) * Math.min(1, delta * 8)

      if (vrm) {
        avatarRoot.rotation.y = currentYawRef.current + Math.sin(t * 0.45) * 0.018

        // Dynamic gaze: look toward the code editor (right side) when pointing/referencing lines
        const pointingAtCode =
          gestureRef.current === 'point_screen' || focusLineRef.current !== null
        let targetLookX = pointerRef.current.x * 0.65
        let targetLookY = headWorldY + pointerRef.current.y * 0.35
        const targetLookZ = 2.0

        if (pointingAtCode && focusLineRef.current !== null) {
          // Angle vertically according to line position in the editor (top -> slightly higher)
          const ratio = Math.min(1, Math.max(0, (focusLineRef.current - 1) / totalLinesRef.current))
          targetLookX = 1.35
          targetLookY = headWorldY + 0.18 - ratio * 0.45
        } else if (gestureRef.current === 'point_screen') {
          targetLookX = 1.2
          targetLookY = headWorldY - 0.05
        } else if (speakingRef.current) {
          // Make warm eye contact with the student while talking
          targetLookX = Math.sin(t * 0.8) * 0.12
          targetLookY = headWorldY + 0.02
        }

        const lookLerp = Math.min(1, delta * 5.5)
        lookAtTarget.position.x += (targetLookX - lookAtTarget.position.x) * lookLerp
        lookAtTarget.position.y += (targetLookY - lookAtTarget.position.y) * lookLerp
        lookAtTarget.position.z += (targetLookZ - lookAtTarget.position.z) * lookLerp

        const manager = vrm.expressionManager
        if (manager) {
          const targetPreset = EXPRESSION_PRESETS[expressionRef.current]
          const allPresets = Array.from(new Set(Object.values(EXPRESSION_PRESETS)))

          for (const preset of allPresets) {
            let target = preset === targetPreset ? 0.68 : 0
            if (expressionRef.current === 'thinking' && preset === 'relaxed') target = 0.38
            if (expressionRef.current === 'neutral' && preset === 'relaxed') target = 0.22
            const prev = weights[preset] ?? 0
            const next = prev + (target - prev) * Math.min(1, delta * 6.5)
            weights[preset] = next
            manager.setValue(preset, next)
          }

          // Natural blinking
          if (t >= nextBlink && blinkProgress < 0) {
            blinkProgress = 0
            nextBlink = t + 2.6 + Math.random() * 3.4
          }
          if (blinkProgress >= 0) {
            blinkProgress += delta * 8.0
            const blinkVal = blinkProgress < 1 ? Math.sin(blinkProgress * Math.PI) : 0
            manager.setValue('blink', Math.max(0, blinkVal))
            if (blinkProgress >= 1) blinkProgress = -1
          } else {
            manager.setValue('blink', 0)
          }

          // Real audio-driven viseme lip-sync
          const mouth = sampleMouthRef.current()
          for (const vowel of VOWELS) {
            const target = mouth[vowel]
            const prev = weights[vowel] ?? 0
            const rate = target > prev ? 24 : 15
            const next = prev + (target - prev) * Math.min(1, delta * rate)
            weights[vowel] = next
            manager.setValue(vowel, next)
          }
        }

        // Expressive head + neck movement synced to gaze and gesture
        const headBone = vrm.humanoid?.getNormalizedBoneNode('head')
        if (headBone) {
          const g = gestureRef.current
          let tx = Math.sin(t * 1.0) * 0.015
          let ty = pointingAtCode ? 0.22 : pointerRef.current.x * 0.06
          let tz = Math.sin(t * 0.45) * 0.015

          if (g === 'nod') {
            tx = Math.sin(t * 7.2) * 0.11
            ty = 0
          } else if (g === 'shrug') {
            tz = Math.sin(t * 3.0) * 0.08
          } else if (speakingRef.current) {
            const mouthVol = sampleMouthRef.current().volume
            tx += Math.sin(t * 3.4) * (0.015 + mouthVol * 0.03)
          }

          const hLerp = Math.min(1, delta * 5.5)
          headBone.rotation.x += (tx - headBone.rotation.x) * hLerp
          headBone.rotation.y += (ty - headBone.rotation.y) * hLerp
          headBone.rotation.z += (tz - headBone.rotation.z) * hLerp
        }

        const spine = vrm.humanoid?.getNormalizedBoneNode('spine')
        if (spine) {
          spine.rotation.x = Math.sin(t * 1.5) * 0.012
        }

        // Natural relaxed arm posture, lifting right arm gently toward the code editor when pointing
        const leftArm = vrm.humanoid?.getNormalizedBoneNode('leftUpperArm')
        const rightArm = vrm.humanoid?.getNormalizedBoneNode('rightUpperArm')
        const leftForearm = vrm.humanoid?.getNormalizedBoneNode('leftLowerArm')
        const rightForearm = vrm.humanoid?.getNormalizedBoneNode('rightLowerArm')
        const armLerp = Math.min(1, delta * 5)

        if (leftArm) {
          const targetZ = -1.2 + Math.sin(t * 1.1) * 0.015
          leftArm.rotation.z += (targetZ - leftArm.rotation.z) * armLerp
        }
        if (rightArm) {
          const targetZ = pointingAtCode ? 0.72 : 1.2 - Math.sin(t * 1.1) * 0.015
          const targetX = pointingAtCode ? -0.32 : 0
          rightArm.rotation.z += (targetZ - rightArm.rotation.z) * armLerp
          rightArm.rotation.x += (targetX - rightArm.rotation.x) * armLerp
        }
        if (leftForearm) leftForearm.rotation.y = 0.12
        if (rightForearm) {
          const targetY = pointingAtCode ? -0.32 : -0.12
          rightForearm.rotation.y += (targetY - rightForearm.rotation.y) * armLerp
        }

        vrm.update(delta)
      }

      renderer.render(scene, camera)
    }
    animate()

    return () => {
      disposed = true
      cancelAnimationFrame(frame)
      observer.disconnect()
      renderer.dispose()
      if (renderer.domElement.parentNode === container) {
        container.removeChild(renderer.domElement)
      }
      if (vrm) VRMUtils.deepDispose(vrm.scene)
    }
  }, [])

  return (
    <div className="avatar-view relative h-[280px] w-full shrink-0 overflow-hidden select-none border-b border-[#2a2a26] bg-[radial-gradient(ellipse_at_55%_25%,#23211d_0%,#141412_72%)]">
      <div
        ref={containerRef}
        aria-label="3D mentor avatar"
        className="h-full w-full overflow-hidden cursor-grab active:cursor-grabbing"
        onPointerDown={(e) => {
          draggingRef.current = true
          lastXRef.current = e.clientX
          ;(e.currentTarget as HTMLDivElement).setPointerCapture(e.pointerId)
        }}
        onPointerMove={(e) => {
          if (!draggingRef.current) return
          const dx = e.clientX - lastXRef.current
          lastXRef.current = e.clientX
          targetYawRef.current = Math.max(-1.0, Math.min(1.0, targetYawRef.current + dx * 0.008))
        }}
        onPointerUp={() => {
          draggingRef.current = false
        }}
        onDoubleClick={() => {
          targetYawRef.current = 0
        }}
      />

      {/* Minimal top bar: current line focus & camera reset */}
      <div className="pointer-events-none absolute inset-x-3 top-2.5 flex items-center justify-between text-[11px] text-[#9b9a92]">
        <div className="flex items-center gap-2">
          {busy ? (
            <span className="text-[#d97736]">Thinking…</span>
          ) : focusLine !== null ? (
            <span className="font-mono text-[#e1b860]">Looking at L{focusLine}</span>
          ) : speaking ? (
            <span className="text-[#ecebe4]">Speaking</span>
          ) : (
            <span>Idle</span>
          )}
        </div>

        <div className="pointer-events-auto flex items-center gap-1">
          {beatCount > 1 && (
            <div className="flex items-center gap-0.5 rounded border border-[#2f2f2a] bg-[#161614]/90 px-1 py-0.5 text-[11px] text-[#b5b4ac]">
              <button
                type="button"
                onClick={onPrevBeat}
                disabled={beatIndex <= 0}
                className="p-0.5 hover:text-[#ecebe4] disabled:opacity-30 cursor-pointer"
                title="Previous walkthrough step"
              >
                <ChevronLeft className="h-3 w-3" />
              </button>
              <span className="px-1 font-mono text-[10px]">
                {Math.max(1, beatIndex + 1)}/{beatCount}
              </span>
              <button
                type="button"
                onClick={onNextBeat}
                disabled={beatIndex >= beatCount - 1}
                className="p-0.5 hover:text-[#ecebe4] disabled:opacity-30 cursor-pointer"
                title="Next walkthrough step"
              >
                <ChevronRight className="h-3 w-3" />
              </button>
            </div>
          )}
          {loadedModel && (
            <button
              type="button"
              onClick={() => {
                targetYawRef.current = 0
              }}
              title="Reset view (or double-click)"
              className="inline-flex h-6 w-6 items-center justify-center rounded border border-[#2f2f2a] bg-[#161614]/85 text-[#8e8d85] transition-colors hover:text-[#ecebe4] cursor-pointer"
            >
              <RotateCcw className="h-3 w-3" />
            </button>
          )}
        </div>
      </div>

      {/* Subtle subtitle caption directly over bottom gradient (no boxed card) */}
      {caption && (
        <div className="pointer-events-none absolute inset-x-0 bottom-0 bg-gradient-to-t from-[#111110] via-[#111110]/85 to-transparent px-4 pb-2.5 pt-8">
          <p className="text-xs leading-relaxed text-[#ecebe4] line-clamp-2">{caption}</p>
        </div>
      )}
    </div>
  )
}
