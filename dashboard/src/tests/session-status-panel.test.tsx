import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import SessionStatusPanel from "../features/status/SessionStatusPanel";

describe("SessionStatusPanel", () => {
  it("renders backend-owned health values and the database answering the status request", () => {
    render(<SessionStatusPanel
      isLoading={false}
      isFetching={false}
      updatedAt={Date.now()}
      status={{
        session_id: "c206d211-4081-418d-af7e-fe7613a41b21",
        status: "active",
        stream: { state: "connected", camera_publishing: true },
        vision_worker: { state: "processing", last_processed_at: "2026-11-08T10:00:00Z" },
        ai_service: { state: "ready" },
      }}
    />);
    expect(screen.getByText("Streaming")).toBeInTheDocument();
    expect(screen.getByText("Database")).toBeInTheDocument();
    expect(screen.getByText("Connected (PostgreSQL)")).toBeInTheDocument();
    expect(screen.getByText("Processing")).toBeInTheDocument();
  });

  it("shows an understandable backend failure", () => {
    render(<SessionStatusPanel isLoading={false} isFetching={false} errorMessage="Unable to reach the backend." />);
    expect(screen.getByRole("alert")).toHaveTextContent("Status unavailable");
  });
});


