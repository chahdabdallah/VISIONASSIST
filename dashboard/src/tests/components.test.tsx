import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import LoadingState from "../components/LoadingState";
import EmptyState from "../components/EmptyState";
import ErrorState from "../components/ErrorState";
import ConnectionState from "../components/ConnectionState";

describe("Shared UI state components", () => {
  it("displays a loading message", () => {
    render(<LoadingState message="Loading sessions..." />);

    expect(screen.getByRole("status")).toHaveTextContent(
      "Loading sessions..."
    );
  });

  it("displays an empty state", () => {
    render(
      <EmptyState
        title="No saved frames"
        description="There are no available records."
      />
    );

    expect(screen.getByText("No saved frames")).toBeInTheDocument();
    expect(
      screen.getByText("There are no available records.")
    ).toBeInTheDocument();
  });

  it("displays an error and allows retrying", async () => {
    const user = userEvent.setup();
    const onRetry = vi.fn();

    render(
      <ErrorState
        message="Unable to load information."
        onRetry={onRetry}
      />
    );

    expect(screen.getByRole("alert")).toHaveTextContent(
      "Unable to load information."
    );

    await user.click(screen.getByRole("button", { name: "Try again" }));

    expect(onRetry).toHaveBeenCalledOnce();
  });

  it("displays the correct connection status", () => {
    render(<ConnectionState status="disconnected" />);

    expect(screen.getByRole("status")).toHaveTextContent(
      "Not connected"
    );
  });
});
