import { Link } from "react-router-dom";
import { useDashboardSession } from "../../app/DashboardSessionContext";
import { useSessionStatus } from "../status/useSessionStatus";

export default function OverviewPage() {
  const { sessionId, accessToken } = useDashboardSession();
  const status = useSessionStatus(sessionId, accessToken);

  return (
    <section aria-labelledby="overview-title">
      <h1 id="overview-title">Overview</h1>
      <p>Live session health and recent camera processing.</p>
      {!sessionId || !accessToken ? (
        <div className="ui-state">
          <h2>No dashboard session selected</h2>
          <p>Open Live Stream and sign in to your VISIONASSIST account. The dashboard will load the active phone session automatically.</p>
          <Link to="/live">Open Live Stream</Link>
        </div>
      ) : status.isLoading ? (
        <p role="status">Loading your session status…</p>
      ) : status.error ? (
        <div className="ui-state ui-state-error" role="alert">
          <h2>Session status unavailable</h2>
          <p>{status.error.message}</p>
          <Link to="/live">Reconnect to the phone</Link>
        </div>
      ) : status.data ? (
        <>
          <div className="overview-cards">
            <article><h2>Session</h2><strong>{status.data.status}</strong><code>{sessionId}</code></article>
            <article><h2>Phone stream</h2><strong>{status.data.stream.state}</strong><span>{status.data.stream.camera_publishing ? "Camera publishing" : "No camera video"}</span></article>
            <article><h2>Vision worker</h2><strong>{status.data.vision_worker.state}</strong><span>{status.data.vision_worker.processed_frame_count ?? 0} analysed / {status.data.vision_worker.saved_frame_count ?? 0} saved frames · models {status.data.vision_worker.analysis_state ?? "unknown"}</span></article>
            <article><h2>AI answer pipeline</h2><strong>{status.data.ai_service.state}</strong><span>Qwen visual answer and Piper speech readiness</span></article>
          </div>
          <p>Last processed frame: {status.data.vision_worker.last_processed_at ? new Date(status.data.vision_worker.last_processed_at).toLocaleString() : "Not available yet"}</p>
          <div className="data-page-links"><Link to="/frames">Open frame timeline</Link><Link to="/questions">Open Q&amp;A history</Link></div>
        </>
      ) : null}
    </section>
  );
}
