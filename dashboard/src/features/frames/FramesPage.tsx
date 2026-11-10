import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useDashboardSession } from "../../app/DashboardSessionContext";
import { apiRequest } from "../../api/client";
import type { Frame, PaginatedResponse } from "../../types/api";

function ProtectedImage({ frame, token }: { frame: Frame; token: string }) {
  const [src, setSrc] = useState<string>();
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let objectUrl: string | undefined;
    let active = true;
    setFailed(false);
    const base = (import.meta.env.VITE_API_BASE_URL || window.location.origin)
      .replace(/\/+$/, "").replace(/\/api\/v1$/, "");
    void fetch(new URL(frame.image_url, base), {
      headers: { Authorization: `Bearer ${token}` },
      cache: "no-store",
    }).then(async (response) => {
      if (!response.ok) throw new Error("Image unavailable");
      const blob = await response.blob();
      if (!blob.type.startsWith("image/")) throw new Error("Invalid image");
      objectUrl = URL.createObjectURL(blob);
      if (active) setSrc(objectUrl);
      else URL.revokeObjectURL(objectUrl);
    }).catch(() => { if (active) setFailed(true); });
    return () => {
      active = false;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [frame.image_url, token]);
  if (failed) return <div className="frame-image-unavailable">Protected image is unavailable or has expired.</div>;
  return src ? <img className="frame-image" src={src} alt={`Camera frame captured ${new Date(frame.captured_at).toLocaleString()}`} /> : <div className="frame-image-unavailable" aria-busy="true">Loading protected image…</div>;
}

export default function FramesPage() {
  const { sessionId, accessToken } = useDashboardSession();
  const [items, setItems] = useState<Frame[]>([]);
  const [nextCursor, setNextCursor] = useState<string | null>(null);
  const [loadingMore, setLoadingMore] = useState(false);
  const [loadError, setLoadError] = useState("");
  const [refreshKey, setRefreshKey] = useState(0);
  const dataQuery = useQuery({
    queryKey: ["frames", sessionId, refreshKey],
    enabled: Boolean(sessionId && accessToken),
    queryFn: () => apiRequest<PaginatedResponse<Frame>>(
      `/frames?session_id=${encodeURIComponent(sessionId!)}&limit=20`,
      { headers: { Authorization: `Bearer ${accessToken!}` } },
    ),
    staleTime: 5_000,
  });

  useEffect(() => {
    setItems(dataQuery.data?.items ?? []);
    setNextCursor(dataQuery.data?.next_cursor ?? null);
    setLoadError("");
  }, [dataQuery.data, refreshKey]);

  async function loadMore() {
    if (!sessionId || !accessToken || !nextCursor || loadingMore) return;
    setLoadingMore(true);
    setLoadError("");
    try {
      const page = await apiRequest<PaginatedResponse<Frame>>(
        `/frames?session_id=${encodeURIComponent(sessionId)}&limit=20&cursor=${encodeURIComponent(nextCursor)}`,
        { headers: { Authorization: `Bearer ${accessToken}` } },
      );
      setItems((previous) => [...previous, ...page.items]);
      setNextCursor(page.next_cursor);
    } catch (error) {
      setLoadError(error instanceof Error ? error.message : "Could not load more frames.");
    } finally {
      setLoadingMore(false);
    }
  }

  return (
    <section aria-labelledby="frames-title">
      <h1 id="frames-title">Frame Timeline</h1>
      <p>Stored frames, timestamps, OCR text and object detections for the selected session.</p>
      {!sessionId || !accessToken ? <p className="ui-state">Connect to a phone session from <a href="/live">Live Stream</a> to review authorized frames.</p> : null}
      {dataQuery.isLoading && <p role="status">Loading saved frames…</p>}
      {dataQuery.error && <p role="alert">{dataQuery.error.message}</p>}
      {loadError && <p role="alert">{loadError}</p>}
      {sessionId && accessToken && !dataQuery.isLoading && !dataQuery.error && items.length === 0 && <p className="ui-state">No retained frames are available for this session.</p>}
      <div className="frame-grid">
        {items.map((frame) => (
          <article className="frame-card" key={frame.frame_id}>
            <ProtectedImage frame={frame} token={accessToken!} />
            <div className="frame-card-body">
              <h2>{new Date(frame.captured_at).toLocaleString()}</h2>
              <p>Processing: {frame.processing_status} · {frame.width}×{frame.height}</p>
              <h3>Recognized text</h3>
              {frame.ocr.length ? <ul>{frame.ocr.map((region, index) => <li key={`${index}-${region.text}`}>{region.text} <small>({Math.round(region.confidence * 100)}%)</small></li>)}</ul> : <p>No text detected.</p>}
              <h3>Detected objects</h3>
              {frame.objects.length ? <ul>{frame.objects.map((object, index) => <li key={`${index}-${object.label}`}>{object.label} <small>({Math.round(object.confidence * 100)}%)</small></li>)}</ul> : <p>No objects detected.</p>}
            </div>
          </article>
        ))}
      </div>
      {nextCursor && <button type="button" onClick={() => void loadMore()} disabled={loadingMore}>{loadingMore ? "Loading…" : "Load more frames"}</button>}
      {items.length > 0 && <button type="button" onClick={() => setRefreshKey((value) => value + 1)} disabled={dataQuery.isFetching}>Refresh timeline</button>}
    </section>
  );
}
