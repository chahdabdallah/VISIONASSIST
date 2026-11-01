import EmptyState from "../../components/EmptyState"; // Reuse the empty-state component.

export default function OverviewPage() {
  return (
    <section aria-labelledby="overview-title">
      <h1 id="overview-title">Overview</h1>
      <p>Welcome to the VISIONASSIST dashboard.</p>

      <EmptyState
        title="No active session"
        description="Device and processing information will appear when a session is connected."
      />
    </section>
  );
}
