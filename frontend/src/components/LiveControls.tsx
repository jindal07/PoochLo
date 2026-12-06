import { t } from '../i18n'
import type { Lang } from '../protocol'
import { endSession, interrupt, toggleCamera, toggleMute } from '../session/controller'
import { useSession } from '../session/store'
import { Icon } from './Icon'

/**
 * The floating toolbar: camera, microphone, end. Sized for gloves (72 px, with
 * a 96 px centre control). While the agent is speaking the centre control
 * becomes the touch fallback for a spoken interruption.
 */
export function LiveControls({ lang }: { lang: Lang | 'auto' | undefined }) {
  const orb = useSession((s) => s.orb)
  const muted = useSession((s) => s.muted)
  const cameraOn = useSession((s) => s.cameraOn)
  const speaking = orb === 'speaking'

  return (
    <div className="controls" role="toolbar" aria-label="Session controls">
      <button
        className="ctl"
        data-on={cameraOn || undefined}
        onClick={toggleCamera}
        aria-pressed={cameraOn}
        aria-label={cameraOn ? 'Turn camera off' : 'Turn camera on'}
      >
        <Icon name={cameraOn ? 'videocam' : 'videocam_off'} size={30} filled={cameraOn} />
      </button>

      {speaking ? (
        <button className="ctl ctl--hero" data-mode="interrupt" onClick={interrupt} aria-label={t('tapToInterrupt', lang)}>
          <Icon name="front_hand" size={40} filled />
        </button>
      ) : (
        <button
          className="ctl ctl--hero"
          data-mode={muted ? 'muted' : 'mic'}
          onClick={toggleMute}
          aria-pressed={muted}
          aria-label={muted ? 'Unmute microphone' : 'Mute microphone'}
        >
          <Icon name={muted ? 'mic_off' : 'mic'} size={40} filled />
        </button>
      )}

      <button className="ctl ctl--end" onClick={endSession} aria-label="End session">
        <Icon name="call_end" size={30} filled />
      </button>
    </div>
  )
}
