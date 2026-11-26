// Helper voice call controls shown under the live camera. The dashboard only
// draws them; LivePage owns the LiveKit room and does the muting.
// Tap to open the microphone, tap again to close it. While it is open the
// phone stays quiet (walkie-talkie), which keeps echo from building up.

interface HelperCallPanelProps {
  micOn: boolean;
  micBusy: boolean;
  userMicOn: boolean;
  userAsking: boolean;
  audioBlocked: boolean;
  error: string;
  onToggleTalk: () => void;
  onEnableSound: () => void;
}

function MicIcon({ off }: { off: boolean }) {
  return <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <rect x="9" y="3" width="6" height="11" rx="3" />
    <path d="M5 11a7 7 0 0 0 14 0M12 18v3" />
    {off && <path d="M3 3l18 18" />}
  </svg>;
}

export default function HelperCallPanel({ micOn, micBusy, userMicOn, userAsking, audioBlocked, error, onToggleTalk, onEnableSound }: HelperCallPanelProps) {
  const talking = micOn;
  return <section className="helper-call" aria-labelledby="helper-call-title">
    <div className="helper-call-head">
      <h2 id="helper-call-title">Talk to the user</h2>
      <span className={talking ? "call-pill call-pill-on" : "call-pill"}>{talking ? "On air" : "Muted"}</span>
    </div>
    {userAsking && <p className="call-banner" aria-live="assertive">The user is asking a question. Talking is paused until they finish recording.</p>}
    <div className="helper-call-row">
      <button
        type="button"
        className={talking ? "call-mic call-mic-on" : "call-mic"}
        aria-pressed={talking}
        aria-busy={micBusy}
        disabled={userAsking}
        onClick={onToggleTalk}
      >
        <MicIcon off={!talking} />{talking ? "Mute my mic" : "Talk to the user"}
      </button>
      <p className="call-user" aria-live="polite">
        <span className={userMicOn ? "call-dot call-dot-on" : "call-dot"} aria-hidden="true" />
        {talking ? "The user's microphone is off while you talk." : userMicOn ? "The user's mic is on: you can hear them." : "The user's mic is muted."}
      </p>
    </div>
    {audioBlocked && <button type="button" className="call-sound" onClick={onEnableSound}>Allow sound from the phone</button>}
    {error && <p role="alert" className="live-viewer-error">{error}</p>}
    <p className="helper-call-note">Tap to talk, tap again to mute and listen. While your mic is on, the user's mic is paused so the sound cannot loop. Without headphones, keep the phone away from the laptop and the volume moderate. The call is never recorded.</p>
  </section>;
}
