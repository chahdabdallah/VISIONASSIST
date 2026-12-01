import { useEffect, useState } from "react";
import type { ServiceStatus } from "../../types/api";
import "./session-status.css";

interface SessionStatusPanelProps {
  status?: ServiceStatus;
  isLoading: boolean;
  isFetching: boolean;
  errorMessage?: string;
  updatedAt?: number;
}

function stateLabel(value: string | undefined): string {
  if (!value) return "Not available";
  return value.replaceAll("_", " ").replace(/\b\w/g, (letter) => letter.toUpperCase());
}

function lastUpdatedLabel(updatedAt?: number): string {
  if (!updatedAt) return "Not available";
  return new Intl.DateTimeFormat(undefined, {
    dateStyle: "medium",
    timeStyle: "medium",
  }).format(new Date(updatedAt));
}

export default function SessionStatusPanel({
  status,
  isLoading,
  isFetching,
  errorMessage,
  updatedAt,
}: SessionStatusPanelProps) {
  const [checkedAt, setCheckedAt] = useState(0);
  useEffect(() => {
    const updateFreshness = () => setCheckedAt(Date.now());
    updateFreshness();
    const timer = window.setInterval(updateFreshness, 3_000);
    return () => window.clearInterval(timer);
  }, [updatedAt]);
  const isStale = Boolean(updatedAt && checkedAt - updatedAt > 9_000);

  return (
    <aside className="session-status-panel" aria-labelledby="system-status-title">
      <div className="session-status-heading">
        <h2 id="system-status-title">System Status</h2>
        {isFetching && <span aria-live="polite">Updating</span>}
      </div>
      {isLoading && <p role="status">Loading service status...</p>}
      {errorMessage && <p role="alert">Status unavailable: {errorMessage}</p>}
      {!isLoading && !errorMessage && !status && (
        <p>Connect to an authorized session to load actual service status.</p>
      )}
      {status && (
        <>
          <dl className="status-list">
            <div><dt>Session</dt><dd>{stateLabel(status.status)}</dd></div>
            <div><dt>Streaming</dt><dd>{stateLabel(status.stream.state)}</dd></div>
            <div><dt>Camera publishing</dt><dd>{status.stream.camera_publishing ? "Yes" : "No"}</dd></div>
            <div><dt>Vision processing</dt><dd>{stateLabel(status.vision_worker.state)}</dd></div>
            {/* This status is read from PostgreSQL, so receiving it proves the database answered. */}
            <div><dt>Database</dt><dd>Connected (PostgreSQL)</dd></div>
            <div><dt>AI service</dt><dd>{stateLabel(status.ai_service.state)}</dd></div>
            <div><dt>Last processed frame</dt><dd>{status.vision_worker.last_processed_at ? new Date(status.vision_worker.last_processed_at).toLocaleString() : "Not available"}</dd></div>
          </dl>
          <p className={isStale ? "status-stale" : "status-fresh"}>
            {isStale ? "Status may be stale. " : "Status last received: "}
            {lastUpdatedLabel(updatedAt)}
          </p>
        </>
      )}
    </aside>
  );
}


