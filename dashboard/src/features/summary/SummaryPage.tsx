import { useMemo } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { apiRequest } from "../../api/client";
import { useDashboardSession } from "../../app/DashboardSessionContext";
import type { Frame, PaginatedResponse, Question } from "../../types/api";
import { buildSummary, clock, duration, reportFileName } from "./buildSummary";
import type { SignSighting } from "./buildSummary";
import ProtectedThumbnail from "./ProtectedThumbnail";
import TripReport from "./TripReport";
import "./summary.css";

// One-page trip summary built from what the session already stored: the
// signs that were read, the objects that were seen, and the questions asked.
// It can be printed or saved as a PDF from the browser.

const MAX_FRAME_PAGES = 6; // Up to 600 stored frames.
const MAX_QUESTION_PAGES = 3; // Up to 300 questions.
const MAX_THUMBNAILS = 12;

async function loadAll<T extends { session_id: string }>(path: string, sessionId: string, token: string, maxPages: number) {
  const items: T[] = [];
  let cursor: string | undefined;
  for (let page = 0; page < maxPages; page += 1) {
    const params = new URLSearchParams({ session_id: sessionId, limit: "100" });
    if (cursor) params.set("cursor", cursor);
    const response = await apiRequest<PaginatedResponse<T>>(`${path}?${params.toString()}`, {
      headers: { Authorization: `Bearer ${token}` },
    });
    if (response.items.some((item) => item.session_id !== sessionId)) {
      throw new Error("The backend returned data for a different session.");
    }
    items.push(...response.items);
    if (!response.next_cursor) return { items, complete: true };
    cursor = response.next_cursor;
  }
  return { items, complete: false };
}

type TimelineItem =
  | { kind: "sign"; at: string; sign: SignSighting; thumbnail: boolean }
  | { kind: "question"; at: string; question: Question };

export default function SummaryPage() {
  const { sessionId, accessToken } = useDashboardSession();
  const data = useQuery({
    queryKey: ["trip-summary", sessionId],
    enabled: Boolean(sessionId && accessToken),
    queryFn: async () => {
      const [frames, questions] = await Promise.all([
        loadAll<Frame>("/frames", sessionId!, accessToken!, MAX_FRAME_PAGES),
        loadAll<Question>("/questions", sessionId!, accessToken!, MAX_QUESTION_PAGES),
      ]);
      return { summary: buildSummary(frames.items, questions.items), complete: frames.complete && questions.complete };
    },
    staleTime: 30_000,
  });

  const timeline = useMemo<TimelineItem[]>(() => {
    const summary = data.data?.summary;
    if (!summary) return [];
    const items: TimelineItem[] = [
      ...summary.signs.map((sign, index) => ({ kind: "sign" as const, at: sign.firstSeen, sign, thumbnail: index < MAX_THUMBNAILS })),
      ...summary.questions.map((question) => ({ kind: "question" as const, at: question.created_at, question })),
    ];
    return items.sort((a, b) => a.at.localeCompare(b.at));
  }, [data.data]);

  if (!sessionId || !accessToken) {
    return <section aria-labelledby="summary-title"><h1 id="summary-title">Trip Summary</h1><div className="ui-state"><h2>No dashboard session selected</h2><p>Connect to a phone session to build its trip summary.</p><Link to="/live">Open Live Stream</Link></div></section>;
  }

  const summary = data.data?.summary;

  // Chrome names the saved PDF after the page title, so give it the
  // session's name while the print dialog is open.
  function printReport() {
    const previousTitle = document.title;
    document.title = reportFileName(sessionId!, summary?.start);
    let restored = false;
    const restore = () => {
      if (restored) return;
      restored = true;
      document.title = previousTitle;
    };
    window.addEventListener("afterprint", restore, { once: true });
    window.print();
    window.setTimeout(restore, 60_000);
  }

  return <section aria-labelledby="summary-title" className="trip-summary">
    <div className="summary-head">
      <div>
        <h1 id="summary-title">Trip Summary</h1>
        <p className="summary-sub">What the camera read and saw, and what the user asked, in order.</p>
      </div>
      <div className="summary-actions">
        <button type="button" onClick={() => void data.refetch()} disabled={data.isFetching}>{data.isFetching ? "Updating…" : "Refresh"}</button>
        <button type="button" onClick={printReport} disabled={!summary}>Save report as PDF</button>
      </div>
    </div>
    <p className="session-identifier">Session: {sessionId}</p>
    {data.isLoading && <p role="status">Building the trip summary…</p>}
    {data.error && <p role="alert">{data.error.message}</p>}
    {summary && <>
      <dl className="summary-stats">
        <div><dt>Started</dt><dd>{clock(summary.start)}</dd></div>
        <div><dt>Duration</dt><dd>{duration(summary.start, summary.end)}</dd></div>
        <div><dt>Frames kept</dt><dd>{summary.frameCount}</dd></div>
        <div><dt>Signs read</dt><dd>{summary.signs.length}</dd></div>
        <div><dt>Questions</dt><dd>{summary.questions.length}</dd></div>
      </dl>
      {!data.data?.complete && <p className="summary-note">Long session: this summary covers the most recent part.</p>}
      <section aria-labelledby="summary-objects">
        <h2 id="summary-objects">Objects seen most</h2>
        {summary.objects.length
          ? <ul className="summary-objects">{summary.objects.map((item) => <li key={item.label}><span>{item.label}</span><strong>{item.frames} {item.frames === 1 ? "frame" : "frames"}</strong></li>)}</ul>
          : <p className="summary-note">No objects were recorded.</p>}
      </section>
      <section aria-labelledby="summary-timeline">
        <h2 id="summary-timeline">Timeline</h2>
        {timeline.length === 0 && <p className="summary-note">No signs or answered questions were recorded in this session.</p>}
        <ol className="summary-timeline">
          {timeline.map((item) => item.kind === "sign"
            ? <li key={`sign-${item.sign.text}`} className="timeline-item timeline-sign">
                <time dateTime={item.at}>{clock(item.at)}</time>
                <div className="timeline-body">
                  <span className="timeline-tag timeline-tag-sign">Sign read</span>
                  <p className="timeline-sign-text">“{item.sign.text}”</p>
                  {item.sign.count > 1 && <p className="summary-note">Seen in {item.sign.count} frames</p>}
                </div>
                {item.thumbnail && <ProtectedThumbnail frame={item.sign.frame} token={accessToken} className="summary-thumb" />}
              </li>
            : <li key={`question-${item.question.question_id}`} className="timeline-item timeline-question">
                <time dateTime={item.at}>{clock(item.at)}</time>
                <div className="timeline-body">
                  <span className="timeline-tag timeline-tag-question">Question</span>
                  <p className="timeline-question-text">{item.question.transcript}</p>
                  <p className="timeline-answer"><strong>Answer:</strong> {item.question.answer_text ?? "No answer text."}{item.question.uncertain ? " (not fully sure)" : ""}</p>
                </div>
              </li>)}
        </ol>
      </section>
      <p className="summary-footer">Generated by VISIONASSIST on {new Date().toLocaleString()}. Faces in stored frames are blurred.</p>
      <TripReport summary={summary} sessionId={sessionId} token={accessToken} />
    </>}
  </section>;
}
