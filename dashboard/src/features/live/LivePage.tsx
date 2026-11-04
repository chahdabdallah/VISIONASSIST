import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import "./live-viewer.css";
import { Room, RoomEvent, RemoteVideoTrack, Track } from "livekit-client";
import { apiRequest } from "../../api/client";
import type { ViewerTokenResponse } from "../../types/api";

// The dashboard is a subscribe-only consumer. The camera keeps publishing from
// the Android phone, and the vision worker can subscribe independently.
type ViewerState =
  | "disconnected"
  | "authorizing"
  | "connecting"
  | "waiting"
  | "playing"
  | "failed";

const UUID_PATTERN =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export default function LivePage() {
  const [sessionId, setSessionId] = useState("");
  const [backendToken, setBackendToken] = useState("");
  const [viewerState, setViewerState] = useState<ViewerState>("disconnected");
  const [errorMessage, setErrorMessage] = useState("");
  const [cameraAvailable, setCameraAvailable] = useState(false);
  const roomRef = useRef<Room | null>(null);
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const requestNumberRef = useRef(0);
  const activeTrackRef = useRef<RemoteVideoTrack | null>(null);

  function clearVideo() {
    const video = videoRef.current;
    const oldTrack = activeTrackRef.current;
    if (oldTrack && video) oldTrack.detach(video);
    activeTrackRef.current = null;
    if (video) video.srcObject = null;
    setCameraAvailable(false);
  }

  function onCameraTrack(track: RemoteVideoTrack) {
    const video = videoRef.current;
    if (!video) return;
    clearVideo();
    activeTrackRef.current = track;
    track.attach(video);
    setCameraAvailable(true);
    setViewerState("playing");
  }

  async function disconnectViewer() {
    // Invalidate an in-flight token request or LiveKit connection first.
    requestNumberRef.current += 1;
    const room = roomRef.current;
    roomRef.current = null;
    clearVideo();
    if (room) {
      room.removeAllListeners();
      try {
        await room.disconnect();
      } catch {
        // The network may already be gone. Local resources are still released.
      }
    }
    setViewerState("disconnected");
  }

  useEffect(() => {
    const video = videoRef.current;

    return () => {
      requestNumberRef.current += 1;
      const room = roomRef.current;
      roomRef.current = null;

      if (activeTrackRef.current && video) {
        activeTrackRef.current.detach(video);
      }

      activeTrackRef.current = null;
      room?.removeAllListeners();

      if (room) void room.disconnect().catch(() => undefined);
    };
  }, []);

  async function connectViewer(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!UUID_PATTERN.test(sessionId.trim())) {
      setErrorMessage("Enter a valid session UUID.");
      setViewerState("failed");
      return;
    }
    if (!backendToken.trim()) {
      setErrorMessage("Enter your backend login access token.");
      setViewerState("failed");
      return;
    }

    await disconnectViewer();
    const requestNumber = ++requestNumberRef.current;
    setErrorMessage("");
    setViewerState("authorizing");

    try {
      // Backend enforces user ownership and issues a short-lived viewer-only JWT.
      // Do not sign LiveKit tokens or store backend credentials in browser storage.
      const response = await apiRequest<ViewerTokenResponse>(
        `/sessions/${sessionId.trim()}/viewer-token`,
        {
          method: "POST",
          headers: { Authorization: `Bearer ${backendToken.trim()}` },
        },
      );
      if (requestNumber !== requestNumberRef.current) return;
      const { url, access_token: viewerToken } = response.livekit;
      if (!/^wss?:\/\//i.test(url) || !viewerToken) {
        throw new Error(
          "Backend returned incomplete LiveKit viewer credentials.",
        );
      }

      const room = new Room({ adaptiveStream: true, dynacast: false });
      roomRef.current = room;

      room.on(RoomEvent.TrackSubscribed, (track, publication) => {
        if (requestNumber !== requestNumberRef.current) return;
        if (
          track instanceof RemoteVideoTrack &&
          publication.source === Track.Source.Camera
        ) {
          onCameraTrack(track);
        }
      });
      room.on(RoomEvent.TrackUnsubscribed, (track) => {
        if (requestNumber !== requestNumberRef.current) return;
        if (track === activeTrackRef.current) {
          clearVideo();
          setViewerState("waiting");
        }
      });
      room.on(RoomEvent.Disconnected, () => {
        if (requestNumber !== requestNumberRef.current) return;
        clearVideo();
        roomRef.current = null;
        setViewerState("disconnected");
      });

      setViewerState("connecting");
      await room.connect(url, viewerToken, { autoSubscribe: true });
      if (requestNumber !== requestNumberRef.current) {
        await room.disconnect();
        return;
      }
      setViewerState("waiting");
      // Handle the case where the phone was publishing before the viewer joined.
      for (const participant of room.remoteParticipants.values()) {
        for (const publication of participant.videoTrackPublications.values()) {
          if (
            publication.source === Track.Source.Camera &&
            publication.track instanceof RemoteVideoTrack
          ) {
            onCameraTrack(publication.track);
            return;
          }
        }
      }
    } catch (error) {
      if (requestNumber !== requestNumberRef.current) return;
      const room = roomRef.current;
      roomRef.current = null;
      room?.removeAllListeners();
      if (room) await room.disconnect().catch(() => undefined);
      clearVideo();
      setErrorMessage(
        error instanceof Error
          ? error.message
          : "Unable to open the authorized live viewer.",
      );
      setViewerState("failed");
    }
  }

  const busy = viewerState === "authorizing" || viewerState === "connecting";
  const connected = viewerState === "waiting" || viewerState === "playing";

  return (
    <section aria-labelledby="live-title" className="live-viewer">
      <h1 id="live-title">Live Stream</h1>
      <p>
        View the Android camera through an authorized, subscribe-only LiveKit
        session.
      </p>

      <form
        className="live-viewer-form"
        onSubmit={(event) => void connectViewer(event)}
      >
        <label htmlFor="live-session-id">Session ID (UUID)</label>
        <input
          id="live-session-id"
          value={sessionId}
          onChange={(event) => setSessionId(event.target.value)}
          autoComplete="off"
          placeholder="xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx"
          required
          disabled={connected || busy}
        />
        <label htmlFor="live-backend-token">Backend login access token</label>
        <input
          id="live-backend-token"
          type="password"
          value={backendToken}
          onChange={(event) => setBackendToken(event.target.value)}
          autoComplete="off"
          spellCheck={false}
          placeholder="Paste a token from POST /api/v1/auth/login"
          required
          disabled={connected || busy}
        />
        <div className="live-viewer-actions">
          <button type="submit" disabled={connected || busy}>
            Connect viewer
          </button>
          <button
            type="button"
            onClick={() => void disconnectViewer()}
            disabled={!connected && !busy}
          >
            Disconnect
          </button>
        </div>
      </form>

      <p role="status" aria-live="polite">
        {viewerState === "disconnected" && "Viewer disconnected."}
        {viewerState === "authorizing" && "Checking session authorization…"}
        {viewerState === "connecting" && "Connecting to LiveKit…"}
        {viewerState === "waiting" &&
          "Connected. Waiting for the phone camera track…"}
        {viewerState === "playing" && "Connected. Receiving live camera video."}
        {viewerState === "failed" && "Viewer connection failed."}
      </p>
      {errorMessage && (
        <p role="alert" className="live-viewer-error">
          {errorMessage}
        </p>
      )}
      <div
        className="live-viewer-video"
        role="region"
        aria-label="Camera video area"
      >
        <video
          ref={videoRef}
          autoPlay
          playsInline
          muted
          aria-label="Live Android camera"
        />
        {!cameraAvailable && <p>No live camera video is available yet.</p>}
      </div>
      <p className="live-viewer-help">
        This viewer does not publish audio or video. Keep the Android camera and
        LiveKit server running while testing. Credentials are kept only in this
        page's memory; disconnect or close the tab when finished.
      </p>
    </section>
  );
}
