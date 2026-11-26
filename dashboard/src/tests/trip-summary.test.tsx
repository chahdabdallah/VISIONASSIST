import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { buildSummary, reportFileName } from "../features/summary/buildSummary";
import SummaryPage from "../features/summary/SummaryPage";
import { DashboardSessionProvider, useDashboardSession } from "../app/DashboardSessionContext";
import { apiRequest } from "../api/client";
import type { Frame, Question } from "../types/api";
import { useEffect } from "react";

vi.mock("../api/client", () => ({ apiRequest: vi.fn() }));

const SESSION_ID = "c206d211-4081-418d-af7e-fe7613a41b21";

function frame(id: string, at: string, ocr: [string, number][], objects: string[] = []): Frame {
  return {
    frame_id: id, session_id: SESSION_ID, captured_at: at, processing_status: "completed",
    width: 1280, height: 720, image_url: `/api/v1/frames/${id}/image`,
    ocr: ocr.map(([text, confidence]) => ({ text, confidence, bounding_box: [0, 0, 1, 1] })),
    objects: objects.map((label) => ({ label, confidence: 0.9, bounding_box: [0, 0, 1, 1] })),
  };
}

function question(id: string, at: string, transcript: string, answer: string, uncertain = false): Question {
  return {
    question_id: id, session_id: SESSION_ID, status: "completed", language: "en",
    transcript, answer_text: answer, uncertain, created_at: at,
  };
}

const frames = [
  frame("f3", "2026-11-26T10:05:00Z", [["SCHOOL", 0.95]], ["person", "car"]),
  frame("f1", "2026-11-26T10:00:00Z", [["EXIT", 0.92], ["blurry", 0.4]], ["door"]),
  frame("f2", "2026-11-26T10:02:00Z", [["exit", 0.97]], ["door", "door", "person"]),
];
const questions = [question("q1", "2026-11-26T10:03:00Z", "What does the sign say?", "The sign says EXIT.")];

describe("buildSummary", () => {
  it("keeps clearly read signs once, in order, and counts objects per frame", () => {
    const summary = buildSummary(frames, questions);
    expect(summary.signs.map((sign) => sign.text)).toEqual(["EXIT", "SCHOOL"]);
    expect(summary.signs[0].count).toBe(2);
    expect(summary.signs[0].frame.frame_id).toBe("f2"); // Clearest reading.
    expect(summary.objects).toEqual([
      { label: "door", frames: 2 },
      { label: "person", frames: 2 },
      { label: "car", frames: 1 },
    ]);
    expect(summary.start).toBe("2026-11-26T10:00:00Z");
    expect(summary.end).toBe("2026-11-26T10:05:00Z");
    expect(summary.frameCount).toBe(3);
    expect(summary.questions).toHaveLength(1);
  });

  it("names the PDF after the session's date, time and ID", () => {
    const start = new Date(2026, 10, 26, 20, 50).toISOString();
    expect(reportFileName(SESSION_ID, start)).toBe("VISIONASSIST Trip Report 2026-11-26 20-50 (c206d211)");
  });

  it("ignores unfinished questions and low-confidence text", () => {
    const pending: Question = { ...questions[0], question_id: "q2", status: "generating" };
    const summary = buildSummary([frame("f9", "2026-11-26T11:00:00Z", [["ab?", 0.5]])], [pending]);
    expect(summary.signs).toEqual([]);
    expect(summary.questions).toEqual([]);
  });
});

describe("Trip Summary page", () => {
  afterEach(() => vi.clearAllMocks());

  it("shows the stats and the timeline for the connected session", async () => {
    vi.mocked(apiRequest).mockImplementation(async (path: string) => (
      path.startsWith("/frames")
        ? { items: frames, next_cursor: null }
        : { items: questions, next_cursor: null }
    ) as never);
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("no images in tests")));
    function Connected() {
      const session = useDashboardSession();
      useEffect(() => { session.setSession(SESSION_ID, "jwt"); }, [session]);
      return session.sessionId ? <SummaryPage /> : null;
    }
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <DashboardSessionProvider><MemoryRouter><Connected /></MemoryRouter></DashboardSessionProvider>
      </QueryClientProvider>,
    );
    // Each appears on screen and in the (print-only) report.
    await waitFor(() => expect(screen.getAllByText("“EXIT”")).toHaveLength(2));
    expect(screen.getAllByText("“SCHOOL”")).toHaveLength(2);
    expect(screen.getAllByText("What does the sign say?")).toHaveLength(2);
    expect(screen.getByText("Trip report")).toBeInTheDocument();
    const save = screen.getByRole("button", { name: "Save report as PDF" });
    expect(save).toBeEnabled();
    // Printing uses a session-specific title (the PDF file name), then restores it.
    const print = vi.fn(() => {
      expect(document.title).toBe(reportFileName(SESSION_ID, "2026-11-26T10:00:00Z"));
    });
    vi.stubGlobal("print", print);
    document.title = "VISIONASSIST Dashboard";
    save.click();
    expect(print).toHaveBeenCalledOnce();
    window.dispatchEvent(new Event("afterprint"));
    expect(document.title).toBe("VISIONASSIST Dashboard");
    expect(apiRequest).toHaveBeenCalledWith(
      `/frames?session_id=${SESSION_ID}&limit=100`,
      { headers: { Authorization: "Bearer jwt" } },
    );
    vi.unstubAllGlobals();
  });
});
