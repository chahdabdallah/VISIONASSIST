import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import QuestionsPage from "../features/questions/QuestionsPage";
import type { Frame, Question } from "../types/api";

const { apiRequest } = vi.hoisted(() => ({ apiRequest: vi.fn() }));
vi.mock("../api/client", () => ({ apiRequest }));
vi.mock("../app/DashboardSessionContext", () => ({
  useDashboardSession: () => ({
    sessionId: "f93bc1fa-e1d1-43d9-bf0a-3779bd744abc",
    accessToken: "test-token",
  }),
}));

const sessionId = "f93bc1fa-e1d1-43d9-bf0a-3779bd744abc";
const frameId = "e1111111-1111-4111-8111-111111111111";

function question(overrides: Partial<Question> = {}): Question {
  return {
    question_id: "a1111111-1111-4111-8111-111111111111",
    session_id: sessionId,
    status: "completed",
    language: "en",
    transcript: "What does the sign say?",
    answer_text: "The sign says Room 204.",
    uncertain: false,
    evidence_frame_ids: [frameId],
    created_at: "2026-11-15T11:00:00Z",
    completed_at: "2026-11-15T11:00:04Z",
    ...overrides,
  };
}

function frame(): Frame {
  return {
    frame_id: frameId,
    session_id: sessionId,
    captured_at: "2026-11-15T10:59:58Z",
    processing_status: "completed",
    width: 1280,
    height: 720,
    image_url: `/api/v1/frames/${frameId}/image`,
    ocr: [{ text: "Room 204", confidence: 0.96, bounding_box: [0, 0, 12, 12] }],
    objects: [],
  };
}

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}><QuestionsPage /></QueryClientProvider>);
}

describe("Question and evidence history", () => {
  beforeEach(() => {
    apiRequest.mockReset();
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: false }));
  });

  it("shows the authorized empty state", async () => {
    apiRequest.mockResolvedValueOnce({ items: [], next_cursor: null });
    renderPage();
    expect(await screen.findByText("No questions have been saved for this session.")).toBeInTheDocument();
  });

  it("shows a completed answer and only its backend-linked evidence", async () => {
    apiRequest.mockResolvedValueOnce({ items: [question()], next_cursor: null }).mockResolvedValueOnce(frame());
    const user = userEvent.setup();
    renderPage();
    await user.click(await screen.findByRole("button", { name: "View details and evidence" }));
    expect(screen.getAllByText("The sign says Room 204.")).not.toHaveLength(0);
    expect(screen.getByText("Answered")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: `Open supporting frame ${frameId}` }));
    expect(await screen.findByRole("heading", { name: "Supporting frame" })).toBeInTheDocument();
    expect(screen.getByText("Room 204 (96%)")).toBeInTheDocument();
    expect(screen.queryByText(/unrelated frame/i)).not.toBeInTheDocument();
  });

  it("clearly identifies an uncertain answer", async () => {
    apiRequest.mockResolvedValueOnce({ items: [question({ language: "fr", uncertain: true, answer_text: "Il peut indiquer la salle 204." })], next_cursor: null });
    const user = userEvent.setup();
    renderPage();
    await user.selectOptions(await screen.findByLabelText("Answer status"), "uncertain");
    expect(await screen.findAllByText("Uncertain")).not.toHaveLength(0);
    expect(screen.getByText(/French/)).toBeInTheDocument();
    expect(screen.getByText("Uncertain answer: visual evidence may be incomplete.")).toBeInTheDocument();
  });

  it("represents processing and failed records without inventing answers", async () => {
    apiRequest.mockResolvedValueOnce({
      items: [
        question({ question_id: "b2222222-2222-4222-8222-222222222222", status: "generating", answer_text: null, evidence_frame_ids: [], completed_at: null }),
        question({ question_id: "c3333333-3333-4333-8333-333333333333", status: "failed", answer_text: null, evidence_frame_ids: [], completed_at: null }),
      ],
      next_cursor: null,
    });
    renderPage();
    expect(await screen.findByText("Still processing")).toBeInTheDocument();
    expect(screen.getByText("No backend answer is available.")).toBeInTheDocument();
  });

  it("deduplicates paginated history", async () => {
    const first = question();
    const second = question({ question_id: "d4444444-4444-4444-8444-444444444444", created_at: "2026-11-15T10:00:00Z" });
    apiRequest.mockResolvedValueOnce({ items: [first], next_cursor: "next" }).mockResolvedValueOnce({ items: [first, second], next_cursor: null });
    const user = userEvent.setup();
    renderPage();
    await user.click(await screen.findByRole("button", { name: "Load older questions" }));
    await waitFor(() => expect(screen.getAllByRole("button", { name: "View details and evidence" })).toHaveLength(2));
  });

  it("keeps a missing evidence reference visible and reports it as unavailable", async () => {
    apiRequest.mockResolvedValueOnce({ items: [question()], next_cursor: null }).mockRejectedValueOnce(new Error("Frame not found."));
    const user = userEvent.setup();
    renderPage();
    await user.click(await screen.findByRole("button", { name: "View details and evidence" }));
    await user.click(screen.getByRole("button", { name: `Open supporting frame ${frameId}` }));
    expect(await screen.findByRole("alert")).toHaveTextContent("The referenced frame is unavailable: Frame not found.");
  });
});
