import { useEffect, useMemo, useState } from "react";
import { useInfiniteQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";

import { apiRequest } from "../../api/client";
import { useDashboardSession } from "../../app/DashboardSessionContext";
import { FrameEvidenceViewer } from "../frames/FrameEvidenceViewer";
import type { PaginatedResponse, Question, QuestionStatus } from "../../types/api";
import "./questions.css";

type HistoryFilter = "all" | "completed" | "uncertain" | "processing" | "failed";

function ProtectedAnswerAudio({ url, token }: { url: string; token: string }) {
  const [requested, setRequested] = useState(false);
  const [source, setSource] = useState<string>();
  const [error, setError] = useState("");
  useEffect(() => {
    if (!requested) return;
    let active = true;
    let objectUrl: string | undefined;
    const base = (import.meta.env.VITE_API_BASE_URL || window.location.origin)
      .replace(/\/+$/, "").replace(/\/api\/v1$/, "");
    void fetch(new URL(url, base), {
      headers: { Authorization: `Bearer ${token}` },
      cache: "no-store",
    }).then(async (response) => {
      if (!response.ok) throw new Error("Spoken answer is unavailable or has expired.");
      const blob = await response.blob();
      if (blob.type !== "audio/wav") throw new Error("The answer audio is invalid.");
      objectUrl = URL.createObjectURL(blob);
      if (active) setSource(objectUrl); else URL.revokeObjectURL(objectUrl);
    }).catch((cause) => {
      if (active) setError(cause instanceof Error ? cause.message : "Audio unavailable.");
    });
    return () => {
      active = false;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [requested, token, url]);
  if (!requested) return <button type="button" onClick={() => setRequested(true)}>Load spoken answer</button>;
  if (error) return <p role="alert">{error}</p>;
  return source ? <audio controls preload="none" src={source}>Audio playback is not supported by this browser.</audio> : <p role="status">Loading protected answer audio…</p>;
}

const processingStatuses: QuestionStatus[] = [
  "queued", "transcribing", "retrieving", "generating", "synthesizing",
];

function getQuestions(sessionId: string, token: string, cursor?: string) {
  const params = new URLSearchParams({ session_id: sessionId, limit: "20" });
  if (cursor) params.set("cursor", cursor);
  return apiRequest<PaginatedResponse<Question>>(`/questions?${params.toString()}`, {
    headers: { Authorization: `Bearer ${token}` },
  }).then((page) => {
    if (page.items.some((question) => question.session_id !== sessionId)) {
      throw new Error("The backend returned question history for a different session.");
    }
    return page;
  });
}

function historyLabel(question: Question) {
  if (question.status === "completed" && question.uncertain) return "Uncertain";
  if (processingStatuses.includes(question.status)) return "Processing";
  if (question.status === "canceled") return "Canceled";
  return question.status[0].toUpperCase() + question.status.slice(1);
}

function matchesFilter(question: Question, filter: HistoryFilter) {
  if (filter === "all") return true;
  if (filter === "uncertain") return question.status === "completed" && question.uncertain === true;
  if (filter === "processing") return processingStatuses.includes(question.status);
  if (filter === "failed") return question.status === "failed" || question.status === "canceled";
  return question.status === "completed" && !question.uncertain;
}

function QuestionDetail({
  question,
  sessionId,
  token,
}: {
  question: Question;
  sessionId: string;
  token: string;
}) {
  const [frameId, setFrameId] = useState<string>();
  const completedAt = question.completed_at ?? null;

  return <div className="question-detail">
    <h3>Question details</h3>
    <dl>
      <dt>Recognized question</dt>
      <dd>{question.transcript || "Speech recognition was not available for this question."}</dd>
      <dt>Language</dt>
      <dd>{question.language === "fr" ? "French" : "English"}</dd>
      <dt>Asked</dt>
      <dd>{new Date(question.created_at).toLocaleString()}</dd>
      <dt>Answer status</dt>
      <dd>{historyLabel(question)}</dd>
      {completedAt && <><dt>Answered</dt><dd>{new Date(completedAt).toLocaleString()}</dd></>}
    </dl>

    {question.status === "completed" && question.answer_text && <>
      <h3>Backend answer</h3>
      <p className="answer-text">{question.answer_text}</p>
    </>}
    {question.status === "completed" && question.audio_url && <>
      <h3>Spoken answer</h3>
      <ProtectedAnswerAudio url={question.audio_url} token={token} />
    </>}
    {question.status === "completed" && question.uncertain && <p className="uncertainty-note">The backend marked this answer as uncertain because the available visual evidence may be incomplete. Confirm important details directly.</p>}
    {question.status === "completed" && !question.answer_text && <p role="status">No backend answer text is available for this completed question.</p>}
    {processingStatuses.includes(question.status) && <p role="status">This question is still being processed. The dashboard will refresh while an active question is visible.</p>}
    {(question.status === "failed" || question.status === "canceled") && <p role="alert">This question did not complete. No answer was returned by the backend.</p>}

    <h3>Supporting visual evidence</h3>
    {question.evidence_frame_ids?.length ? <ul className="evidence-reference-list">
      {question.evidence_frame_ids.map((id) => <li key={id}>
        <button type="button" onClick={() => setFrameId(id)}>Open supporting frame {id}</button>
      </li>)}
    </ul> : <p>{question.status === "completed" ? "No supporting frames were linked to this answer by the backend." : "Supporting frames are not available until the backend links evidence to this question."}</p>}
    {frameId && <FrameEvidenceViewer frameId={frameId} sessionId={sessionId} token={token} onClose={() => setFrameId(undefined)} />}
  </div>;
}

export default function QuestionsPage() {
  const { sessionId, accessToken } = useDashboardSession();
  const queryClient = useQueryClient();
  const [filter, setFilter] = useState<HistoryFilter>("all");
  const [selectedQuestionId, setSelectedQuestionId] = useState<string>();
  const history = useInfiniteQuery({
    queryKey: ["question-history", sessionId],
    enabled: Boolean(sessionId && accessToken),
    initialPageParam: undefined as string | undefined,
    queryFn: ({ pageParam }) => getQuestions(sessionId!, accessToken!, pageParam),
    getNextPageParam: (lastPage) => lastPage.next_cursor ?? undefined,
    staleTime: 5_000,
    refetchInterval: (query) => query.state.data?.pages.some((page) => page.items.some((question) => processingStatuses.includes(question.status))) ? 5_000 : false,
    refetchIntervalInBackground: false,
  });
  const questions = useMemo(() => {
    const records = new Map<string, Question>();
    for (const page of history.data?.pages ?? []) for (const question of page.items) records.set(question.question_id, question);
    return [...records.values()].sort((left, right) => right.created_at.localeCompare(left.created_at));
  }, [history.data]);
  const visibleQuestions = useMemo(() => questions.filter((question) => matchesFilter(question, filter)), [filter, questions]);

  if (!sessionId || !accessToken) {
    return <section aria-labelledby="questions-title"><h1 id="questions-title">Q&amp;A History</h1><div className="ui-state"><h2>No dashboard session selected</h2><p>Connect to a phone session to review its protected question and answer history.</p><Link to="/live">Open Live Stream</Link></div></section>;
  }

  return <section aria-labelledby="questions-title">
    <h1 id="questions-title">Q&amp;A History</h1>
    <p>Stored questions, backend answers, and the exact camera frames linked as supporting evidence.</p>
    <p className="session-identifier">Authorized session: {sessionId}</p>
    <label className="question-filter">Answer status
      <select value={filter} onChange={(event) => setFilter(event.target.value as HistoryFilter)}>
        <option value="all">All loaded questions</option>
        <option value="completed">Completed</option>
        <option value="uncertain">Uncertain</option>
        <option value="processing">Processing</option>
        <option value="failed">Failed or canceled</option>
      </select>
    </label>
    <p className="filter-help">The current API filters by authorized session. This status filter applies to the loaded history without sending an unsupported backend parameter.</p>
    {history.isLoading && <p role="status">Loading question history</p>}
    {history.error && <p role="alert">{history.error.message}</p>}
    {!history.isLoading && !history.error && !questions.length && <p className="ui-state">No questions have been saved for this session.</p>}
    {!history.isLoading && !history.error && questions.length > 0 && !visibleQuestions.length && <p className="ui-state">No loaded questions match this status filter.</p>}
    <div className="question-list">
      {visibleQuestions.map((question) => {
        const expanded = selectedQuestionId === question.question_id;
        return <article className="question-card" key={question.question_id}>
          <div className="question-heading"><h2>{question.transcript || "Speech recognition unavailable"}</h2><span className={`question-state question-state-${question.status}`}>{historyLabel(question)}</span></div>
          <p>{new Date(question.created_at).toLocaleString()} · {question.language === "fr" ? "French" : "English"}</p>
          {question.status === "completed" && question.answer_text && <p className="question-answer-preview">{question.answer_text}</p>}
          {question.status === "completed" && question.uncertain && <p className="uncertainty-note">Uncertain answer: visual evidence may be incomplete.</p>}
          {processingStatuses.includes(question.status) && <p role="status">Still processing</p>}
          {(question.status === "failed" || question.status === "canceled") && <p>No backend answer is available.</p>}
          <button type="button" aria-expanded={expanded} onClick={() => setSelectedQuestionId(expanded ? undefined : question.question_id)}>{expanded ? "Collapse details" : "View details and evidence"}</button>
          {expanded && <QuestionDetail question={question} sessionId={sessionId} token={accessToken} />}
        </article>;
      })}
    </div>
    <div className="history-actions">
      {history.hasNextPage && <button type="button" onClick={() => void history.fetchNextPage()} disabled={history.isFetchingNextPage}>{history.isFetchingNextPage ? "Loading questions" : "Load older questions"}</button>}
      <button type="button" onClick={() => void queryClient.invalidateQueries({ queryKey: ["question-history", sessionId] })} disabled={history.isFetching}>Refresh history</button>
    </div>
  </section>;
}
