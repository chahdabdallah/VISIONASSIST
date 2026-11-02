import EmptyState from "../../components/EmptyState"; // Reuse the empty-state component.

export default function FramesPage() {
  return (
    <section aria-labelledby="frames-title">
      <h1 id="frames-title">Frame Timeline</h1>
      <p>Review frames captured during previous sessions.</p>

      <EmptyState
        title="No frames available"
        description="Saved frames and their timestamps will appear here after backend integration."
      />
    </section>
  );
}
