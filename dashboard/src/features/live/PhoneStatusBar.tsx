// Phone health shown next to the live camera: battery, network and how well
// the phone's video connection is doing. Values come from the phone itself
// (battery, network) and from LiveKit (signal quality).

export interface PhoneStatus {
  battery: number | null;
  charging: boolean;
  network: string;
}

export type SignalQuality = "excellent" | "good" | "poor" | "lost" | "unknown";

const NETWORK_LABELS: Record<string, string> = {
  wifi: "Wi-Fi",
  mobile: "Mobile data",
  ethernet: "Ethernet",
  none: "No network",
  other: "Other network",
};

const SIGNAL_LABELS: Record<SignalQuality, string> = {
  excellent: "Excellent",
  good: "Good",
  poor: "Poor",
  lost: "Lost",
  unknown: "Checking…",
};

export default function PhoneStatusBar({ status, signal }: { status?: PhoneStatus; signal: SignalQuality }) {
  const battery = status?.battery;
  const low = typeof battery === "number" && battery <= 20 && !status?.charging;
  const batteryText = typeof battery === "number"
    ? `${battery}%${status?.charging ? " (charging)" : ""}`
    : "Unknown";
  return <section className="phone-status" aria-label="Phone status">
    <div className={low ? "phone-stat phone-stat-warn" : "phone-stat"}>
      <span className="phone-stat-label">Battery</span>
      <strong>{batteryText}</strong>
    </div>
    <div className="phone-stat">
      <span className="phone-stat-label">Network</span>
      <strong>{status ? NETWORK_LABELS[status.network] ?? "Unknown" : "Unknown"}</strong>
    </div>
    <div className={signal === "poor" || signal === "lost" ? "phone-stat phone-stat-warn" : "phone-stat"}>
      <span className="phone-stat-label">Video signal</span>
      <strong>{SIGNAL_LABELS[signal]}</strong>
    </div>
    {low && <p className="phone-status-alert" role="status">The phone battery is low.</p>}
  </section>;
}
