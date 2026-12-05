// Camera check: while a call is live, the worker can turn on the back camera. About once a
// second a frame goes over the voice socket, so Gemini sees what the phone sees and can
// count cartons or describe damage. Off by default; it stops when the call ends.
import { useCallback, useEffect, useRef, useState, type RefObject } from 'react'

const EVERY_MS = 1000
const WIDTH = 768
const QUALITY = 0.6

export interface Camera {
  on: boolean
  problem: string | null
  toggle: () => void
  video: RefObject<HTMLVideoElement | null>
}

export function useCamera(live: boolean, send: (msg: Record<string, unknown>) => void): Camera {
  const [on, setOn] = useState(false)
  const [problem, setProblem] = useState<string | null>(null)
  const video = useRef<HTMLVideoElement | null>(null)
  const stream = useRef<MediaStream | null>(null)

  const off = useCallback(() => {
    stream.current?.getTracks().forEach((t) => t.stop())
    stream.current = null
    setOn(false)
  }, [])

  const toggle = useCallback(async () => {
    if (stream.current) {
      off()
      send({ type: 'camera', on: false })
      return
    }
    setProblem(null)
    try {
      stream.current = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: { ideal: 'environment' }, width: { ideal: 1280 } },
        audio: false,
      })
      setOn(true)
    } catch {
      setProblem('The camera could not start. Allow camera access for this site and try again.')
    }
  }, [off, send])

  // Attach the stream once the preview is on screen.
  useEffect(() => {
    if (on && video.current && stream.current) {
      video.current.srcObject = stream.current
      void video.current.play().catch(() => {})
    }
  }, [on])

  // Send a frame every second while on.
  useEffect(() => {
    if (!on) return
    const canvas = document.createElement('canvas')
    const timer = window.setInterval(() => {
      const v = video.current
      if (!v || v.readyState < 2 || !v.videoWidth) return
      const scale = Math.min(1, WIDTH / v.videoWidth)
      canvas.width = Math.round(v.videoWidth * scale)
      canvas.height = Math.round(v.videoHeight * scale)
      canvas.getContext('2d')?.drawImage(v, 0, 0, canvas.width, canvas.height)
      const url = canvas.toDataURL('image/jpeg', QUALITY)
      send({ type: 'frame', jpeg: url.slice(url.indexOf(',') + 1) })
    }, EVERY_MS)
    return () => window.clearInterval(timer)
  }, [on, send])

  // The call ended: the camera goes off with it.
  useEffect(() => {
    if (!live) off()
  }, [live, off])
  useEffect(() => off, [off])

  return { on, problem, toggle, video }
}

export function CameraButton({ camera, live, compact }: { camera: Camera; live: boolean; compact?: boolean }) {
  return (
    <button
      onClick={camera.toggle}
      disabled={!live}
      aria-pressed={camera.on}
      title={live ? (camera.on ? 'Turn the camera off' : 'Show KaamAI the goods') : 'Start talking first'}
      className={`flex items-center gap-1.5 rounded-full font-semibold disabled:opacity-40 ${
        compact ? 'size-11 justify-center' : 'px-3 py-1.5 text-[14px]'
      } ${camera.on ? 'bg-ink text-paper' : 'bg-floor-deep text-ink'}`}
    >
      <svg viewBox="0 0 24 24" className="size-5" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden>
        <path d="M4 8h3l2-3h6l2 3h3v11H4z" strokeLinejoin="round" />
        <circle cx="12" cy="13" r="3.5" />
      </svg>
      {!compact && (camera.on ? 'Camera on' : 'Camera')}
      {compact && <span className="sr-only">{camera.on ? 'Camera on' : 'Camera'}</span>}
    </button>
  )
}

/** What KaamAI sees, with the words to say. */
export function CameraPreview({ camera }: { camera: Camera }) {
  if (camera.problem) return <p className="rounded-xl bg-hold/10 px-4 py-3 text-[15px] text-hold">{camera.problem}</p>
  if (!camera.on) return null
  return (
    <figure className="overflow-hidden rounded-2xl bg-ink">
      <video ref={camera.video} muted playsInline className="aspect-[4/3] w-full object-cover" />
      <figcaption className="flex items-center gap-2 px-4 py-2.5 text-[15px] text-paper">
        <span className="size-2 animate-pulse rounded-full bg-hold" aria-hidden />
        KaamAI can see this. Say “dekh ke gino” to count.
      </figcaption>
    </figure>
  )
}
