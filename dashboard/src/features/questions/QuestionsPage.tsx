import EmptyState from "../../components/EmptyState"; // Reuse the empty-state component.

export default function QuestionsPage() {
  return (
    <section aria-labelledby="questions-title">
      <h1 id="questions-title">Q&amp;A History</h1>
      <p>Review previous voice questions, AI answers, and supporting evidence.</p>

      <EmptyState
        title="No questions available"
        description="Question history will appear here when the backend is connected."
      />
    </section>
  );
}
