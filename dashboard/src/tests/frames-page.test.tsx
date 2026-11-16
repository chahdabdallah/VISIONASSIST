import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import FramesPage from "../features/frames/FramesPage";
import type { Frame } from "../types/api";

const { apiRequest } = vi.hoisted(() => ({ apiRequest: vi.fn() }));
vi.mock("../api/client", () => ({ apiRequest }));
vi.mock("../app/DashboardSessionContext", () => ({
  useDashboardSession: () => ({
    sessionId: "6ef3575f-927d-49de-ac51-18edc363dd67",
    accessToken: "test-token",
  }),
}));

const sessionId = "6ef3575f-927d-49de-ac51-18edc363dd67";
const frame = (id = "a1111111-1111-4111-8111-111111111111"): Frame => ({
  frame_id: id,
  session_id: sessionId,
  captured_at: "2026-11-13T01:00:00Z",
  processing_status: "completed",
  width: 1280,
  height: 720,
  image_url: `/api/v1/frames/${id}/image`,
  ocr: [],
  objects: [],
});

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}><FramesPage /></QueryClientProvider>);
}

describe("Frame timeline", () => {
  beforeEach(() => {
    apiRequest.mockReset();
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: false }));
  });

  it("shows an accurate empty state", async () => {
    apiRequest.mockResolvedValueOnce({ items: [], next_cursor: null });
    renderPage();
    expect(await screen.findByText(/No retained frames/)).toBeInTheDocument();
  });

  it("renders backend frame evidence and opens matching details", async () => {
    const selected = frame();
    apiRequest.mockResolvedValueOnce({ items: [selected], next_cursor: null }).mockResolvedValueOnce(selected);
    const user = userEvent.setup();
    renderPage();
    await user.click(await screen.findByRole("button", { name: /Open details for frame/ }));
    expect(await screen.findByText("Frame details")).toBeInTheDocument();
    expect(screen.getByText(selected.frame_id)).toBeInTheDocument();
    expect(screen.getAllByText("No readable text detected.")).not.toHaveLength(0);
  });

  it("does not duplicate frames across pagination", async () => {
    const first = frame();
    const second = frame("b2222222-2222-4222-8222-222222222222");
    apiRequest.mockResolvedValueOnce({ items: [first], next_cursor: "next" }).mockResolvedValueOnce({ items: [first, second], next_cursor: null });
    const user = userEvent.setup();
    renderPage();
    await user.click(await screen.findByRole("button", { name: "Load older frames" }));
    await waitFor(() => expect(screen.getAllByRole("button", { name: /Open details for frame/ })).toHaveLength(2));
  });

  it("shows a backend error without inventing records", async () => {
    apiRequest.mockRejectedValueOnce(new Error("Frame access was denied."));
    renderPage();
    expect(await screen.findByRole("alert")).toHaveTextContent("Frame access was denied.");
  });
});
