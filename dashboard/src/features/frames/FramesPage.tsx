import { useEffect, useMemo, useState } from "react";
import type { KeyboardEvent } from "react";
import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { apiRequest } from "../../api/client";
import { useDashboardSession } from "../../app/DashboardSessionContext";
import type { Frame, PaginatedResponse } from "../../types/api";
import "./frames.css";

type Filters = { start: string; end: string };

function getFrames(sessionId: string, accessToken: string, filters: Filters, cursor?: string) {
  const params = new URLSearchParams({ session_id: sessionId, limit: "20" });
  if (filters.start) params.set("start_time", new Date(filters.start).toISOString());
  if (filters.end) params.set("end_time", new Date(filters.end).toISOString());
  if (cursor) params.set("cursor", cursor);
  return apiRequest<PaginatedResponse<Frame>>(`/frames?${params.toString()}`, {
    headers: { Authorization: `Bearer ${accessToken}` },
  }).then((page) => {
    if (page.items.some((frame) => frame.session_id !== sessionId)) throw new Error("The backend returned frames for a different session.");
    return page;
  });
}

function ProtectedFrameImage({ frame, token }: { frame: Frame; token: string }) {
  const [source, setSource] = useState<string>();
  const [unavailable, setUnavailable] = useState(false);
  useEffect(() => {
    let active = true;
    let objectUrl: string | undefined;
    const base = (import.meta.env.VITE_API_BASE_URL || window.location.origin).replace(/\/+$/, "").replace(/\/api\/v1$/, "");
    void fetch(new URL(frame.image_url, base), { headers: { Authorization: `Bearer ${token}` }, cache: "no-store" })
      .then(async (response) => {
        if (!response.ok) throw new Error("Image unavailable");
        const image = await response.blob();
        if (!image.type.startsWith("image/")) throw new Error("Invalid image");
        objectUrl = URL.createObjectURL(image);
        if (active) setSource(objectUrl); else URL.revokeObjectURL(objectUrl);
      }).catch(() => { if (active) setUnavailable(true); });
    return () => { active = false; if (objectUrl) URL.revokeObjectURL(objectUrl); };
  }, [frame.image_url, token]);
  if (unavailable) return <span className="frame-image-unavailable">Image unavailable or expired</span>;
  if (!source) return <span className="frame-image-unavailable" aria-busy="true">Loading protected image</span>;
  return <img className="frame-image" src={source} alt={`Camera frame captured ${new Date(frame.captured_at).toLocaleString()}`} />;
}

function FrameDetail({ frameId, sessionId, token, onClose }: { frameId: string; sessionId: string; token: string; onClose: () => void }) {
  const detail = useQuery({
    queryKey: ["frame-detail", sessionId, frameId],
    queryFn: () => apiRequest<Frame>(`/frames/${frameId}`, { headers: { Authorization: `Bearer ${token}` } }).then((frame) => {
      if (frame.frame_id !== frameId || frame.session_id !== sessionId) throw new Error("The backend returned a frame outside the selected session.");
      return frame;
    }),
  });
  const frame = detail.data;
  return <aside className="frame-detail" aria-label="Selected frame details">
    <div className="frame-detail-heading"><h2>Frame details</h2><button type="button" onClick={onClose}>Close details</button></div>
    {detail.isLoading && <p role="status">Loading frame details</p>}
    {detail.error && <p role="alert">{detail.error.message}</p>}
    {frame && <>
      <dl><dt>Frame ID</dt><dd>{frame.frame_id}</dd><dt>Session ID</dt><dd>{frame.session_id}</dd><dt>Captured</dt><dd>{new Date(frame.captured_at).toLocaleString()}</dd><dt>Processing status</dt><dd>{frame.processing_status}</dd><dt>Image dimensions</dt><dd>{frame.width} by {frame.height}</dd></dl>
      <h3>Recognized text</h3>{frame.ocr.length ? <ul>{frame.ocr.map((item, index) => <li key={`${index}-${item.text}`}>{item.text} ({Math.round(item.confidence * 100)}%)</li>)}</ul> : <p>No readable text detected.</p>}
      <h3>Detected objects</h3>{frame.objects.length ? <ul>{frame.objects.map((item, index) => <li key={`${index}-${item.label}`}>{item.label} ({Math.round(item.confidence * 100)}%)</li>)}</ul> : <p>No detected objects are available.</p>}
      <p className="frame-not-provided">A stored description and quality metadata were not provided by the current backend response.</p>
    </>}
  </aside>;
}

export default function FramesPage() {
  const { sessionId, accessToken } = useDashboardSession();
  const [draftFilters, setDraftFilters] = useState<Filters>({ start: "", end: "" });
  const [filters, setFilters] = useState<Filters>({ start: "", end: "" });
  const [selectedFrameId, setSelectedFrameId] = useState<string>();
  const timeline = useInfiniteQuery({
    queryKey: ["frames", sessionId, filters], enabled: Boolean(sessionId && accessToken), initialPageParam: undefined as string | undefined,
    queryFn: ({ pageParam }) => getFrames(sessionId!, accessToken!, filters, pageParam),
    getNextPageParam: (lastPage) => lastPage.next_cursor ?? undefined, staleTime: 5_000,
  });
  const frames = useMemo(() => {
    const known = new Map<string, Frame>();
    for (const page of timeline.data?.pages ?? []) for (const frame of page.items) known.set(frame.frame_id, frame);
    return [...known.values()].sort((a, b) => b.captured_at.localeCompare(a.captured_at));
  }, [timeline.data]);
  function selectByKeyboard(event: KeyboardEvent<HTMLButtonElement>, index: number) {
    if (!frames.length) return;
    const next = event.key === "ArrowRight" || event.key === "ArrowDown" ? index + 1 : event.key === "ArrowLeft" || event.key === "ArrowUp" ? index - 1 : event.key === "Home" ? 0 : event.key === "End" ? frames.length - 1 : null;
    if (next === null) return;
    event.preventDefault(); const target = frames[(next + frames.length) % frames.length]; setSelectedFrameId(target.frame_id); document.getElementById(`frame-${target.frame_id}`)?.focus();
  }
  if (!sessionId || !accessToken) return <section aria-labelledby="frames-title"><h1 id="frames-title">Frame Timeline</h1><div className="ui-state"><p>Connect to a phone session to review its authorized visual memory.</p><Link to="/live">Open Live Stream</Link></div></section>;
  return <section aria-labelledby="frames-title">
    <h1 id="frames-title">Frame Timeline</h1><p>Newest stored observations first. Times are shown in your local time; the backend keeps capture times in UTC.</p><p className="session-identifier">Authorized session: {sessionId}</p>
    <form className="frame-filters" onSubmit={(event) => { event.preventDefault(); setFilters(draftFilters); }}>
      <label>From <input type="datetime-local" value={draftFilters.start} onChange={(event) => setDraftFilters({ ...draftFilters, start: event.target.value })} /></label>
      <label>To <input type="datetime-local" value={draftFilters.end} onChange={(event) => setDraftFilters({ ...draftFilters, end: event.target.value })} /></label>
      <button type="submit" disabled={Boolean(draftFilters.start && draftFilters.end && draftFilters.start > draftFilters.end)}>Apply time range</button><button type="button" onClick={() => { setDraftFilters({ start: "", end: "" }); setFilters({ start: "", end: "" }); }}>Clear filters</button>
    </form>
    {timeline.isLoading && <p role="status">Loading saved frames</p>}{timeline.error && <p role="alert">{timeline.error.message}</p>}{!timeline.isLoading && !timeline.error && !frames.length && <p className="ui-state">No retained frames are available for this session and time range.</p>}
    <div className="frame-timeline" aria-label="Stored frames. Use arrow keys after selecting a frame to move through the timeline.">
      {frames.map((frame, index) => <article className="frame-card" key={frame.frame_id}><button id={`frame-${frame.frame_id}`} className="frame-select" type="button" aria-pressed={selectedFrameId === frame.frame_id} aria-label={`Open details for frame captured ${new Date(frame.captured_at).toLocaleString()}`} onClick={() => setSelectedFrameId(frame.frame_id)} onKeyDown={(event) => selectByKeyboard(event, index)}><ProtectedFrameImage frame={frame} token={accessToken} /></button><div className="frame-card-body"><h2>{new Date(frame.captured_at).toLocaleString()}</h2><p className="frame-meta">{frame.processing_status} - {frame.width} by {frame.height}</p><p className={frame.ocr.length ? "frame-tag frame-tag-text" : "frame-tag-none"}>{frame.ocr.length ? frame.ocr.map((item) => item.text).join(" ") : "No readable text detected."}</p><p className={frame.objects.length ? "frame-tag frame-tag-object" : "frame-tag-none"}>{frame.objects.length ? frame.objects.map((item) => `${item.label} (${Math.round(item.confidence * 100)}%)`).join(", ") : "No detected objects."}</p></div></article>)}
    </div>
    {timeline.hasNextPage && <button type="button" onClick={() => void timeline.fetchNextPage()} disabled={timeline.isFetchingNextPage}>{timeline.isFetchingNextPage ? "Loading frames" : "Load older frames"}</button>} <button type="button" onClick={() => void timeline.refetch()} disabled={timeline.isFetching}>Refresh timeline</button>
    {selectedFrameId && frames.some((frame) => frame.frame_id === selectedFrameId) && <FrameDetail frameId={selectedFrameId} sessionId={sessionId} token={accessToken} onClose={() => setSelectedFrameId(undefined)} />}
  </section>;
}
