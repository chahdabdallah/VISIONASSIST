type ErrorStateProps = {
  message: string; // User-friendly error message.
  onRetry?: () => void; // Optional action to retry the operation.
};

export default function ErrorState({
  message,
  onRetry,
}: ErrorStateProps) {
  return (
    <div className="ui-state ui-state-error" role="alert">
      <h2>Something went wrong</h2>
      <p>{message}</p>

      {onRetry && (
        <button type="button" onClick={onRetry}>
          Try again
        </button>
      )}
    </div>
  );
}
