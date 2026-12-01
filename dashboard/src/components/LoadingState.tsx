type LoadingStateProps = {
  message?: string; // Optional loading message.
};

export default function LoadingState({
  message = "Loading information...",
}: LoadingStateProps) {
  return (
    <div className="ui-state" role="status">
      <p>{message}</p>
    </div>
  );
}
