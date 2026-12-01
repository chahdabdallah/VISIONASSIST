type EmptyStateProps = {
  title: string; // Main empty-state heading.
  description: string; // Explains why the page is empty.
};

export default function EmptyState({
  title,
  description,
}: EmptyStateProps) {
  return (
    <section className="ui-state" aria-label={title}>
      <h2>{title}</h2>
      <p>{description}</p>
    </section>
  );
}
