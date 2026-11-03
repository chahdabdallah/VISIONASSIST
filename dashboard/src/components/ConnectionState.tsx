export type ConnectionStatus =
  | "connected"
  | "connecting"
  | "reconnecting"
  | "disconnected"
  | "failed";

type ConnectionStateProps = {
  status: ConnectionStatus; // Current connection state.
};

const statusLabels: Record<ConnectionStatus, string> = {
  connected: "Connected",
  connecting: "Connecting...",
  reconnecting: "Reconnecting...",
  disconnected: "Not connected",
  failed: "Connection failed",
};

export default function ConnectionState({
  status,
}: ConnectionStateProps) {
  return (
    <div
      className={`connection-status connection-status-${status}`}
      role="status"
    >
      <span>Stream status: {statusLabels[status]}</span>
    </div>
  );
}
