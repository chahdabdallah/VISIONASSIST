import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import { Room, RoomEvent, RemoteAudioTrack, RemoteVideoTrack, Track } from "livekit-client";
import { QRCodeSVG } from "qrcode.react";
import { apiRequest } from "../../api/client";
import { ApiRequestError } from "../../api/errors";
import type { CurrentSessionResponse, LoginResponse, PairingResponse, ServiceStatus, ViewerTokenResponse } from "../../types/api";
import SessionStatusPanel from "../status/SessionStatusPanel";
import { useSessionStatus } from "../status/useSessionStatus";
import { useDashboardSession } from "../../app/DashboardSessionContext";
import HelperCallPanel from "./HelperCallPanel";
import HelperMessages from "./HelperMessages";
import type { SentMessage } from "./HelperMessages";
import PhoneStatusBar from "./PhoneStatusBar";
import type { PhoneStatus, SignalQuality } from "./PhoneStatusBar";
import "./live-viewer.css";

// The browser watches the phone camera. It never uses a browser camera; it
// publishes the browser microphone only while the helper turns "Talk" on.
// Messages from the phone (e.g. "a question is being recorded") arrive on
// this topic.
const CALL_TOPIC = "visionassist.call";
type ViewerState = "disconnected" | "authorizing" | "connecting" | "live" | "reconnecting" | "waiting" | "failed";
const UUID_PATTERN = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

function errorText(error: unknown, fallback: string) {
  return error instanceof Error && error.message ? error.message : fallback;
}

function PairPhoneCard() {
  const [pairing, setPairing] = useState<PairingResponse>();
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    // Keep pairing separate from the authenticated viewer client: it has no
    // credentials and remains available before a user signs in.
    void fetch("/api/v1/pairing", { headers: { Accept: "application/json" }, cache: "no-store" })
      .then(async (response) => {
        if (!response.ok) throw new Error("Pairing unavailable");
        return response.json() as Promise<PairingResponse>;
      })
      .then((value) => { if (active) setPairing(value); })
      .catch(() => { if (active) setError("Pairing details are unavailable. Start the demo services first."); });
    return () => { active = false; };
  }, []);

  if (!pairing && !error) return <aside className="pair-phone-card" aria-busy="true">Loading phone pairing…</aside>;
  if (error) return <aside className="pair-phone-card"><strong>Pair phone</strong><p>{error}</p></aside>;
  if (!pairing) return null;
  const payload = `visionassist://pair?${new URLSearchParams({ backend: pairing.backend_url, livekit: pairing.livekit_url }).toString()}`;
  return <aside className="pair-phone-card" aria-label="Phone pairing">
    <div><h2>Pair phone</h2><p>On Android: Settings → Connection → Scan pairing QR.</p></div>
    <QRCodeSVG value={payload} size={148} level="M" includeMargin title="VISIONASSIST phone pairing code" />
    <details><summary>Manual connection addresses</summary><code>{pairing.backend_url}</code><code>{pairing.livekit_url}</code></details>
    <p className="pair-phone-note">This code contains only network addresses, never a password or access token.</p>
  </aside>;
}

export default function LivePage() {
  const dashboardSession = useDashboardSession();
  const [sessionId, setSessionId] = useState(dashboardSession.sessionId ?? "");
  const [backendToken, setBackendToken] = useState(dashboardSession.accessToken ?? "");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [viewingSessionId, setViewingSessionId] = useState<string>();
  const [viewerState, setViewerState] = useState<ViewerState>("disconnected");
  const [errorMessage, setErrorMessage] = useState("");
  const [cameraAvailable, setCameraAvailable] = useState(false);
  const roomRef = useRef<Room | null>(null);
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const requestNumberRef = useRef(0);
  const activeTrackRef = useRef<RemoteVideoTrack | null>(null);
  const manualDisconnectRef = useRef(false);
  // Helper voice call state. Both microphones start muted.
  const [micOn, setMicOn] = useState(false);
  const [micBusy, setMicBusy] = useState(false);
  const [userMicOn, setUserMicOn] = useState(false);
  const [userAsking, setUserAsking] = useState(false);
  const [audioBlocked, setAudioBlocked] = useState(false);
  const [callError, setCallError] = useState("");
  const [phoneStatus, setPhoneStatus] = useState<PhoneStatus>();
  const [signal, setSignal] = useState<SignalQuality>("unknown");
  const [sentMessages, setSentMessages] = useState<SentMessage[]>([]);
  const messageIdRef = useRef(0);
  const audioBoxRef = useRef<HTMLDivElement | null>(null);
  const userAudioRef = useRef<RemoteAudioTrack | null>(null);
  // True while the helper has "Talk" switched on.
  const wantTalkRef = useRef(false);
  const applyingMicRef = useRef(false);
  const talkSignalRef = useRef(false);
  const status = useSessionStatus(viewingSessionId, backendToken.trim() || undefined);

  function clearVideo() {
    const video = videoRef.current;
    const oldTrack = activeTrackRef.current;
    if (oldTrack && video) oldTrack.detach(video);
    activeTrackRef.current = null;
    if (video) video.srcObject = null;
    setCameraAvailable(false);
  }

  function attachCameraTrack(track: RemoteVideoTrack) {
    const video = videoRef.current;
    if (!video) return;
    clearVideo();
    activeTrackRef.current = track;
    track.attach(video);
    setCameraAvailable(true);
    setViewerState("live");
  }

  function detachUserAudio() {
    const track = userAudioRef.current;
    if (track) track.detach().forEach((element) => element.remove());
    userAudioRef.current = null;
  }

  function clearCall() {
    detachUserAudio();
    wantTalkRef.current = false;
    talkSignalRef.current = false;
    setMicOn(false); setMicBusy(false); setUserMicOn(false);
    setUserAsking(false); setAudioBlocked(false); setCallError("");
    setPhoneStatus(undefined); setSignal("unknown"); setSentMessages([]);
  }

  function attachUserAudio(track: RemoteAudioTrack, muted: boolean) {
    if (userAudioRef.current !== track) {
      detachUserAudio();
      userAudioRef.current = track;
      const element = track.attach();
      // Walkie-talkie: stay silent while the helper is talking.
      element.muted = talkSignalRef.current;
      audioBoxRef.current?.appendChild(element);
    }
    setUserMicOn(!muted);
  }

  async function setLocalMic(enabled: boolean): Promise<boolean> {
    const room = roomRef.current;
    if (!room) return false;
    let ok = true;
    try {
      // Automatic gain keeps the helper's voice at a clear level. Echo is
      // prevented by the walkie-talkie rule: while this microphone is on, the
      // phone's microphone is off and the phone's sound is not played here.
      await room.localParticipant.setMicrophoneEnabled(
        enabled,
        enabled ? { echoCancellation: true, noiseSuppression: true, autoGainControl: true } : undefined,
      );
      setCallError("");
    } catch {
      ok = false;
      setCallError(enabled
        ? "The browser blocked the microphone. Allow microphone access for this page, then try again."
        : "The microphone could not be muted. Try again.");
    }
    if (roomRef.current === room) setMicOn(room.localParticipant.isMicrophoneEnabled);
    return ok;
  }

  // Walkie-talkie: while the helper talks, the phone's speaker sound is not
  // played here and the phone switches its own microphone off, so the two
  // devices cannot feed each other's sound back in a loop.
  function signalHelperTalking(active: boolean) {
    const room = roomRef.current;
    if (!room || talkSignalRef.current === active) return;
    talkSignalRef.current = active;
    const track = userAudioRef.current;
    if (track) for (const element of track.attachedElements) element.muted = active;
    const payload = new TextEncoder().encode(JSON.stringify({ type: "helperTalking", active }));
    void room.localParticipant.publishData(payload, { reliable: true, topic: CALL_TOPIC }).catch(() => undefined);
  }

  // Brings the microphone to what the Talk button wants, one change at a time.
  async function applyMic() {
    if (applyingMicRef.current) return;
    applyingMicRef.current = true;
    setMicBusy(true);
    try {
      for (;;) {
        const room = roomRef.current;
        if (!room) return;
        const want = wantTalkRef.current;
        if (room.localParticipant.isMicrophoneEnabled === want) break;
        if (want) signalHelperTalking(true);
        if (!(await setLocalMic(want))) { wantTalkRef.current = false; if (!want) break; }
      }
      if (!wantTalkRef.current) signalHelperTalking(false);
    } finally {
      applyingMicRef.current = false;
      setMicBusy(false);
    }
  }

  function startTalking() {
    const room = roomRef.current;
    if (!room || userAsking || wantTalkRef.current) return;
    wantTalkRef.current = true;
    // A click is a user gesture, so the browser also allows sound playback.
    if (room.canPlaybackAudio === false) void room.startAudio().catch(() => undefined);
    void applyMic();
  }

  function stopTalking() {
    if (!wantTalkRef.current) return;
    wantTalkRef.current = false;
    void applyMic();
  }

  // Typed message: the phone reads it aloud and shows it on screen.
  async function sendHelperMessage(text: string, language: "en" | "fr") {
    const room = roomRef.current;
    if (!room) return false;
    try {
      const payload = new TextEncoder().encode(JSON.stringify({ type: "helperMessage", text, language }));
      await room.localParticipant.publishData(payload, { reliable: true, topic: CALL_TOPIC });
    } catch {
      return false;
    }
    messageIdRef.current += 1;
    const sent: SentMessage = { id: messageIdRef.current, text, language, at: new Date() };
    setSentMessages((previous) => [sent, ...previous].slice(0, 5));
    return true;
  }

  function toggleTalk() {
    if (wantTalkRef.current) stopTalking();
    else startTalking();
  }

  async function enableSound() {
    const room = roomRef.current;
    if (!room) return;
    await room.startAudio().catch(() => undefined);
    setAudioBlocked(room.canPlaybackAudio === false);
  }

  // While the phone records a voice question, the helper's voice would be
  // recorded into it, so talking is paused until the question is recorded.
  function handleUserAsking(active: boolean) {
    setUserAsking(active);
    if (active) stopTalking();
  }

  async function disconnectViewer() {
    manualDisconnectRef.current = true;
    requestNumberRef.current += 1;
    const room = roomRef.current;
    roomRef.current = null;
    clearVideo();
    clearCall();
    setViewingSessionId(undefined);
    if (room) {
      room.removeAllListeners();
      try { await room.disconnect(); } catch { /* local cleanup still succeeds */ }
    }
    setViewerState("disconnected");
  }

  useEffect(() => () => {
    manualDisconnectRef.current = true;
    requestNumberRef.current += 1;
    const room = roomRef.current;
    roomRef.current = null;
    if (activeTrackRef.current && videoRef.current) activeTrackRef.current.detach(videoRef.current);
    activeTrackRef.current = null;
    if (userAudioRef.current) userAudioRef.current.detach().forEach((element) => element.remove());
    userAudioRef.current = null;
    room?.removeAllListeners();
    if (room) void room.disconnect().catch(() => undefined);
  }, []);

  async function startViewer() {
    let requestedSessionId = sessionId.trim();
    if (requestedSessionId && !UUID_PATTERN.test(requestedSessionId)) {
      setErrorMessage("Enter a valid session UUID."); setViewerState("failed"); return;
    }
    await disconnectViewer();
    manualDisconnectRef.current = false;
    const requestNumber = ++requestNumberRef.current;
    setErrorMessage(""); setViewerState("authorizing");
    try {
      let accessToken = backendToken.trim();
      if (!accessToken) {
        if (!email.trim() || !password) {
          throw new Error("Sign in with your VISIONASSIST email and password.");
        }
        const login = await apiRequest<LoginResponse>("/auth/login", {
          method: "POST",
          body: JSON.stringify({ email: email.trim(), password }),
        });
        if (login.token_type !== "bearer" || !login.access_token) {
          throw new Error("The backend returned an invalid sign-in response.");
        }
        accessToken = login.access_token;
        setBackendToken(accessToken);
        setPassword("");
      }
      // A phone creates a new session after the previous one is stopped.  Keep
      // the dashboard sign-in in memory, but never reconnect its viewer to the
      // old terminal session: resolve the owner's current live session first.
      if (requestedSessionId) {
        const requestedStatus = await apiRequest<ServiceStatus>(`/sessions/${requestedSessionId}/status`, {
          headers: { Authorization: `Bearer ${accessToken}` },
        });
        if (requestedStatus.status === "stopped" || requestedStatus.status === "failed") {
          requestedSessionId = "";
          setSessionId("");
        }
      }
      if (!requestedSessionId) {
        const currentSession = await apiRequest<CurrentSessionResponse>("/sessions/current", {
          headers: { Authorization: `Bearer ${accessToken}` },
        });
        requestedSessionId = currentSession.session_id;
        setSessionId(requestedSessionId);
      }
      const response = await apiRequest<ViewerTokenResponse>(`/sessions/${requestedSessionId}/viewer-token`, {
        method: "POST", headers: { Authorization: `Bearer ${accessToken}` },
      });
      if (requestNumber !== requestNumberRef.current) return;
      const { url, access_token: viewerToken } = response.livekit;
      if (!/^wss?:\/\//i.test(url) || !viewerToken) throw new Error("Backend returned incomplete LiveKit viewer credentials.");
      const room = new Room({ adaptiveStream: true, dynacast: false });
      roomRef.current = room;
      room.on(RoomEvent.TrackSubscribed, (track, publication) => {
        if (requestNumber !== requestNumberRef.current) return;
        if (track instanceof RemoteVideoTrack && publication.source === Track.Source.Camera) attachCameraTrack(track);
        else if (track instanceof RemoteAudioTrack && publication.source === Track.Source.Microphone) attachUserAudio(track, publication.isMuted);
      });
      room.on(RoomEvent.TrackUnsubscribed, (track) => {
        if (requestNumber !== requestNumberRef.current) return;
        if (track === activeTrackRef.current) { clearVideo(); setViewerState("waiting"); }
        else if (track === userAudioRef.current) { detachUserAudio(); setUserMicOn(false); }
      });
      room.on(RoomEvent.TrackMuted, (publication, participant) => {
        if (requestNumber === requestNumberRef.current && !participant.isLocal && publication.source === Track.Source.Microphone) setUserMicOn(false);
      });
      room.on(RoomEvent.TrackUnmuted, (publication, participant) => {
        if (requestNumber === requestNumberRef.current && !participant.isLocal && publication.source === Track.Source.Microphone) setUserMicOn(true);
      });
      room.on(RoomEvent.ConnectionQualityChanged, (quality, participant) => {
        if (requestNumber === requestNumberRef.current && !participant.isLocal) setSignal(quality as SignalQuality);
      });
      room.on(RoomEvent.AudioPlaybackStatusChanged, () => {
        if (requestNumber === requestNumberRef.current) setAudioBlocked(room.canPlaybackAudio === false);
      });
      room.on(RoomEvent.DataReceived, (payload, _participant, _kind, topic) => {
        if (requestNumber !== requestNumberRef.current || topic !== CALL_TOPIC) return;
        try {
          const message = JSON.parse(new TextDecoder().decode(payload)) as { type?: string; active?: boolean; battery?: unknown; charging?: unknown; network?: unknown };
          if (message.type === "asking") handleUserAsking(message.active === true);
          if (message.type === "phoneStatus") {
            setPhoneStatus({
              battery: typeof message.battery === "number" ? Math.max(0, Math.min(100, Math.round(message.battery))) : null,
              charging: message.charging === true,
              network: typeof message.network === "string" ? message.network : "other",
            });
          }
        } catch { /* ignore malformed messages */ }
      });
      room.on(RoomEvent.Reconnecting, () => {
        if (requestNumber === requestNumberRef.current) { clearVideo(); setViewerState("reconnecting"); }
      });
      room.on(RoomEvent.Reconnected, () => {
        if (requestNumber === requestNumberRef.current) setViewerState(activeTrackRef.current ? "live" : "waiting");
      });
      room.on(RoomEvent.Disconnected, () => {
        if (requestNumber !== requestNumberRef.current || manualDisconnectRef.current) return;
        clearVideo(); clearCall(); roomRef.current = null; setViewerState("disconnected");
        setErrorMessage("The live viewer disconnected. Request a new viewer token and reconnect.");
      });
      setViewerState("connecting");
      await room.connect(url, viewerToken, { autoSubscribe: true });
      if (requestNumber !== requestNumberRef.current) { await room.disconnect(); return; }
      setViewingSessionId(requestedSessionId); setViewerState("waiting");
      dashboardSession.setSession(requestedSessionId, accessToken);
      setAudioBlocked(room.canPlaybackAudio === false);
      for (const participant of room.remoteParticipants.values()) {
        for (const publication of participant.audioTrackPublications.values()) {
          if (publication.source === Track.Source.Microphone && publication.track instanceof RemoteAudioTrack) {
            attachUserAudio(publication.track, publication.isMuted);
          }
        }
      }
      for (const participant of room.remoteParticipants.values()) {
        for (const publication of participant.videoTrackPublications.values()) {
          if (publication.source === Track.Source.Camera && publication.track instanceof RemoteVideoTrack) {
            attachCameraTrack(publication.track); return;
          }
        }
      }
    } catch (error) {
      if (requestNumber !== requestNumberRef.current) return;
      const room = roomRef.current; roomRef.current = null; room?.removeAllListeners();
      if (room) await room.disconnect().catch(() => undefined);
      clearVideo();
      clearCall();
      if (error instanceof ApiRequestError && error.status === 401) {
        // Expired or invalid sign-in: unlock the email and password fields.
        setBackendToken("");
        setErrorMessage("Your sign-in has expired. Enter your email and password, then connect again.");
      } else {
        setErrorMessage(errorText(error, "Unable to open the authorized live viewer."));
      }
      setViewerState("failed");
    }
  }

  async function connectViewer(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    await startViewer();
  }

  // Coming back to this tab after visiting another one: the dashboard still
  // holds the signed-in session, so reconnect the viewer automatically
  // instead of leaving an empty video area and a locked form.
  useEffect(() => {
    if (!dashboardSession.sessionId || !dashboardSession.accessToken) return;
    // Started from a timer so it runs after the first render, and is
    // cancelled if the tab is left again before it fires.
    const timer = window.setTimeout(() => void startViewer(), 0);
    return () => window.clearTimeout(timer);
    // Runs once per visit to the tab; startViewer reads the saved session.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const busy = viewerState === "authorizing" || viewerState === "connecting" || viewerState === "reconnecting";
  const connected = viewerState === "waiting" || viewerState === "live" || viewerState === "reconnecting";
  const stateText: Record<ViewerState, string> = {
    disconnected: "Disconnected", authorizing: "Checking session authorization", connecting: "Connecting", live: "Live", reconnecting: "Reconnecting", waiting: "Connected. Waiting for the phone camera track", failed: "Failed",
  };

  return <section aria-labelledby="live-title" className="live-viewer">
    <h1 id="live-title">Live Stream and Monitoring</h1>
    <p>Watch the phone camera live, and talk with the user when they need help.</p>
    <PairPhoneCard />
    <div className="live-dashboard-grid"><div>
      <form className="live-viewer-form" onSubmit={(event) => void connectViewer(event)}>
        <label htmlFor="live-session-id">Session ID (UUID)</label>
        <input id="live-session-id" value={sessionId} onChange={(event) => setSessionId(event.target.value)} autoComplete="off" placeholder="Leave blank to use your current phone session" disabled={connected || busy} />
        <label htmlFor="live-email">VISIONASSIST email</label>
        <input id="live-email" type="email" value={email} onChange={(event) => setEmail(event.target.value)} autoComplete="email" disabled={connected || busy || !!backendToken} />
        <label htmlFor="live-password">VISIONASSIST password</label>
        <input id="live-password" type="password" value={password} onChange={(event) => setPassword(event.target.value)} autoComplete="current-password" disabled={connected || busy || !!backendToken} />
        <details className="developer-token"><summary>Developer access token (optional)</summary><label htmlFor="live-backend-token">Backend login access token</label><input id="live-backend-token" type="password" value={backendToken} onChange={(event) => setBackendToken(event.target.value)} autoComplete="off" spellCheck={false} placeholder="Only for API debugging" disabled={connected || busy} /></details>
        <div className="live-viewer-actions"><button type="submit" disabled={connected || busy}>Connect viewer</button><button type="button" onClick={() => void disconnectViewer()} disabled={!connected && !busy}>Disconnect</button></div>
      </form>
      <p role="status" aria-live="polite">Stream state: {stateText[viewerState]}</p>
      {viewingSessionId && <p className="session-identifier">Viewing session: {viewingSessionId}</p>}
      {errorMessage && <p role="alert" className="live-viewer-error">{errorMessage}</p>}
      <div className="live-viewer-video" role="region" aria-label="Camera video area"><video ref={videoRef} autoPlay playsInline muted aria-label="Live Android camera" />{!cameraAvailable && <p>{viewerState === "reconnecting" ? "Reconnecting to the live camera..." : "No live camera video is available yet."}</p>}</div>
      {connected && <PhoneStatusBar status={phoneStatus} signal={signal} />}
      {connected && <HelperCallPanel micOn={micOn} micBusy={micBusy} userMicOn={userMicOn} userAsking={userAsking} audioBlocked={audioBlocked} error={callError} onToggleTalk={toggleTalk} onEnableSound={() => void enableSound()} />}
      {connected && <HelperMessages onSend={sendHelperMessage} sent={sentMessages} disabled={viewerState !== "live" && viewerState !== "waiting"} />}
      <div ref={audioBoxRef} hidden />
      <p className="live-viewer-help">This dashboard never uses a browser camera. Your microphone is used only while "Talk to the user" is on. Viewer and login credentials are kept only in page memory.</p>
    </div><SessionStatusPanel status={status.data} isLoading={status.isLoading} isFetching={status.isFetching} errorMessage={status.error ? errorText(status.error, "Unable to reach the backend.") : undefined} updatedAt={status.dataUpdatedAt || undefined} /></div>
  </section>;
}


