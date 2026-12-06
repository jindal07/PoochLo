import { useEffect, useRef, useState } from 'react'
import { sendCameraFrame } from '../session/controller'
import { useSession } from '../session/store'
import { Icon } from './Icon'

const FRAME_WIDTH = 768
const FRAME_INTERVAL_MS = 1000

/**
 * Picture-in-picture camera preview. While it is on, one 768 px-wide JPEG a
 * second goes to the gateway (spec §8.1; more would cost tokens and latency).
 * When the agent reads a tag from a frame, the reading is shown over the
 * preview for the technician to confirm aloud.
 */
export function CameraPreview() {
  const cameraOn = useSession((s) => s.cameraOn)
  const cameraRead = useSession((s) => s.cameraRead)
  const videoRef = useRef<HTMLVideoElement>(null)
  const [error, setError] = useState<string | null>(null)
  const [frames, setFrames] = useState(0)

  useEffect(() => {
    if (!cameraOn) return
    let stream: MediaStream | null = null
    let cancelled = false
    setError(null)
    setFrames(0)

    const canvas = document.createElement('canvas')
    const grab = window.setInterval(() => {
      const v = videoRef.current
      if (!v || v.videoWidth === 0) return
      canvas.width = FRAME_WIDTH
      canvas.height = Math.round((v.videoHeight / v.videoWidth) * FRAME_WIDTH)
      canvas.getContext('2d')?.drawImage(v, 0, 0, canvas.width, canvas.height)
      sendCameraFrame(canvas.toDataURL('image/jpeg', 0.7).split(',')[1])
      setFrames((n) => n + 1)
    }, FRAME_INTERVAL_MS)

    navigator.mediaDevices
      ?.getUserMedia({ video: { facingMode: { ideal: 'environment' }, width: { ideal: 768 } }, audio: false })
      .then((s) => {
        if (cancelled) {
          s.getTracks().forEach((t) => t.stop())
          return
        }
        stream = s
        if (videoRef.current) videoRef.current.srcObject = s
      })
      .catch(() => setError('Camera unavailable'))

    return () => {
      cancelled = true
      window.clearInterval(grab)
      stream?.getTracks().forEach((t) => t.stop())
    }
  }, [cameraOn])

  if (!cameraOn) return null

  return (
    <div className="cam">
      {error ? (
        <div className="cam__error">
          <Icon name="videocam_off" />
          <span className="t-body-s">{error}</span>
        </div>
      ) : (
        <video ref={videoRef} autoPlay playsInline muted />
      )}
      {!error && frames > 0 && <span className="cam__fps">1 fps · {frames}</span>}
      {cameraRead && (
        <span className="cam__read">
          <Icon name="photo_camera" size={16} filled />
          {cameraRead.assetId}
          {cameraRead.faultCode ? ` · ${cameraRead.faultCode}` : ''}?
        </span>
      )}
    </div>
  )
}
