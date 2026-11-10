import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { useDashboardSession } from "../../app/DashboardSessionContext";
import { apiRequest } from "../../api/client";
import type { PaginatedResponse, Question } from "../../types/api";

function ProtectedAnswerAudio({ url, token }: { url: string; token: string }) {
  const [requested, setRequested] = useState(false);
  const [src, setSrc] = useState<string>();
  const [error, setError] = useState("");
  useEffect(() => {
    let active = true;
    let objectUrl: string | undefined;
    const base = (import.meta.env.VITE_API_BASE_URL || window.location.origin)
      .replace(/\/+$/, "").replace(/\/api\/v1$/, "");
    if (!requested) return;
    setError("");
    setSrc(undefined);
    void fetch(new URL(url, base), {
      headers: { Authorization: `Bearer ${token}` },
      cache: "no-store",
    }).then(async (response) => {
      if (!response.ok) throw new Error("Spoken answer is unavailable or has expired.");
      const blob = await response.blob();
      if (blob.type !== "audio/wav") throw new Error("The answer audio is invalid.");
      objectUrl = URL.createObjectURL(blob);
      if (active) setSrc(objectUrl);
      else URL.revokeObjectURL(objectUrl);
    }).catch((cause) => {
      if (active) setError(cause instanceof Error ? cause.message : "Audio unavailable.");
    });
    return () => {
      active = false;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [url, token, requested]);
  if (!requested) return <button type="button" onClick={() => setRequested(true)}>Load spoken answer</button>;
  if (error) return <p role="alert">{error}</p>;
  return src ? <audio controls preload="none" src={src}>Audio playback is not supported by this browser.</audio> : <p role="status">Loading protected answer audio…</p>;
}

export default function QuestionsPage() {
  const { sessionId, accessToken } = useDashboardSession();
  const [items, setItems] = useState<Question[]>([]);
  const [nextCursor, setNextCursor] = useState<string | null>(null);
  const [loadingMore, setLoadingMore] = useState(false);
  const [loadError, setLoadError] = useState("");
  const [refreshKey, setRefreshKey] = useState(0);
  const query = useQuery({
    queryKey: ["question-history", sessionId, refreshKey],
    enabled: Boolean(sessionId && accessToken),
    queryFn: () => apiRequest<PaginatedResponse<Question>>(
      `/questions?session_id=${encodeURIComponent(sessionId!)}&limit=20`,
      { headers: { Authorization: `Bearer ${accessToken!}` } },
    ),
    staleTime: 5_000,
  });

  useEffect(() => {
    setItems(query.data?.items ?? []);
    setNextCursor(query.data?.next_cursor ?? null);
    setLoadError("");
  }, [query.data, refreshKey]);

  async function loadMore() {
    if (!sessionId || !accessToken || !nextCursor || loadingMore) return;
    setLoadingMore(true);
    setLoadError("");
    try {
      const page = await apiRequest<PaginatedResponse<Question>>(
        `/questions?session_id=${encodeURIComponent(sessionId)}&limit=20&cursor=${encodeURIComponent(nextCursor)}`,
        { headers: { Authorization: `Bearer ${accessToken}` } },
      );
      setItems((previous) => [...previous, ...page.items]);
      setNextCursor(page.next_cursor);
    } catch (error) {
      setLoadError(error instanceof Error ? error.message : "Could not load more questions.");
    } finally {
      setLoadingMore(false);
    }
  }

  return (
    <section aria-labelledby="questions-title">
      <h1 id="questions-title">Q&amp;A History</h1>
      <p>Questions, recognized speech, answer state and the visual frames linked to each answer.</p>
      {!sessionId || !accessToken ? <div className="ui-state"><p>Connect to a phone session to review its protected question history.</p><Link to="/live">Open Live Stream</Link></div> : null}
      {query.isLoading && <p role="status">Loading question history…</p>}
      {query.error && <p role="alert">{query.error.message}</p>}
      {loadError && <p role="alert">{loadError}</p>}
      {sessionId && accessToken && !query.isLoading && !query.error && items.length === 0 && <p className="ui-state">No questions have been saved for this session.</p>}
      <div className="question-list">
        {items.map((question) => (
          <article className="question-card" key={question.question_id}>
            <div className="question-heading"><h2>{question.transcript || "Voice question"}</h2><span className={`question-state question-state-${question.status}`}>{question.status}</span></div>
            <p>{new Date(question.created_at).toLocaleString()} · {question.language === "fr" ? "French" : "English"}</p>
            {question.answer_text && <div className="answer-text"><h3>Answer</h3><p>{question.answer_text}</p>{question.uncertain && <p className="uncertainty-note">Image interpretation can be incomplete. Confirm important details directly.</p>}</div>}
            {question.evidence_frame_ids?.length ? <div><h3>Supporting saved frames</h3><ul>{question.evidence_frame_ids.map((id) => <li key={id}><Link to="/frames">Frame {id.slice(0, 8)}</Link></li>)}</ul></div> : question.status === "completed" ? <p>No frame evidence is attached.</p> : null}
            {question.audio_url && accessToken && <ProtectedAnswerAudio url={question.audio_url} token={accessToken} />}
          </article>
        ))}
      </div>
      {nextCursor && <button type="button" onClick={() => void loadMore()} disabled={loadingMore}>{loadingMore ? "Loading…" : "Load more questions"}</button>}
      {items.length > 0 && <button type="button" onClick={() => setRefreshKey((value) => value + 1)} disabled={query.isFetching}>Refresh history</button>}
    </section>
  );
}
