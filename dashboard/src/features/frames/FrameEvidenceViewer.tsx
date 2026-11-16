import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";

import { apiRequest } from "../../api/client";
import type { Frame } from "../../types/api";

function ProtectedEvidenceImage({ frame, token }: { frame: Frame; token: string }) {
  const [source, setSource] = useState<string>();
  const [unavailable, setUnavailable] = useState(false);

  useEffect(() => {
    let active = true;
    let objectUrl: string | undefined;
    const baseUrl = (import.meta.env.VITE_API_BASE_URL || window.location.origin)
      .replace(/\/+$/, "")
      .replace(/\/api\/v1$/, "");

    void fetch(new URL(frame.image_url, baseUrl), {
      headers: { Authorization: `Bearer ${token}` },
      cache: "no-store",
    })
      .then(async (response) => {
        if (!response.ok) throw new Error("Image unavailable");
        const image = await response.blob();
        if (!image.type.startsWith("image/")) throw new Error("Invalid image");
        objectUrl = URL.createObjectURL(image);
        if (active) setSource(objectUrl);
        else URL.revokeObjectURL(objectUrl);
      })
      .catch(() => {
        if (active) setUnavailable(true);
      });

    return () => {
      active = false;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [frame.image_url, token]);

  if (unavailable) {
    return <p className="evidence-image-unavailable" role="status">The supporting image is unavailable or has expired.</p>;
  }
  if (!source) {
    return <p className="evidence-image-unavailable" aria-busy="true">Loading protected supporting image</p>;
  }
  return <img className="evidence-image" src={source} alt={`Supporting camera frame captured ${new Date(frame.captured_at).toLocaleString()}`} />;
}

export function FrameEvidenceViewer({
  frameId,
  sessionId,
  token,
  onClose,
}: {
  frameId: string;
  sessionId: string;
  token: string;
  onClose: () => void;
}) {
  const detail = useQuery({
    queryKey: ["frame-evidence", sessionId, frameId],
    queryFn: async () => {
      const frame = await apiRequest<Frame>(`/frames/${frameId}`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (frame.frame_id !== frameId || frame.session_id !== sessionId) {
        throw new Error("The requested evidence frame is not part of this authorized session.");
      }
      return frame;
    },
  });

  return (
    <section className="evidence-viewer" aria-label="Supporting frame details">
      <div className="evidence-viewer-heading">
        <h3>Supporting frame</h3>
        <button type="button" onClick={onClose}>Close supporting frame</button>
      </div>
      {detail.isLoading && <p role="status">Loading supporting frame</p>}
      {detail.error && <p role="alert">The referenced frame is unavailable: {detail.error.message}</p>}
      {detail.data && <>
        <ProtectedEvidenceImage frame={detail.data} token={token} />
        <dl className="evidence-metadata">
          <dt>Frame ID</dt><dd>{detail.data.frame_id}</dd>
          <dt>Captured</dt><dd>{new Date(detail.data.captured_at).toLocaleString()}</dd>
          <dt>Processing status</dt><dd>{detail.data.processing_status}</dd>
          <dt>Dimensions</dt><dd>{detail.data.width} by {detail.data.height}</dd>
        </dl>
        <h4>Recognized text</h4>
        {detail.data.ocr.length ? <ul>{detail.data.ocr.map((item, index) => <li key={`${index}-${item.text}`}>{item.text} ({Math.round(item.confidence * 100)}%)</li>)}</ul> : <p>No readable text was stored for this frame.</p>}
        <h4>Detected objects</h4>
        {detail.data.objects.length ? <ul>{detail.data.objects.map((item, index) => <li key={`${index}-${item.label}`}>{item.label} ({Math.round(item.confidence * 100)}%)</li>)}</ul> : <p>No detected objects were stored for this frame.</p>}
      </>}
    </section>
  );
}
