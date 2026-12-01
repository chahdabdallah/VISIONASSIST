import { useEffect, useState } from "react";
import type { Frame } from "../../types/api";
import { clock } from "./buildSummary";

// Loads a private frame image with the dashboard's access token. Each image
// is downloaded once per page, so the on-screen summary and the printed
// report share it.

const cache = new Map<string, Promise<string>>();

function loadImage(imageUrl: string, token: string) {
  const key = `${token.slice(-12)}|${imageUrl}`;
  let pending = cache.get(key);
  if (!pending) {
    const base = (import.meta.env.VITE_API_BASE_URL || window.location.origin).replace(/\/+$/, "").replace(/\/api\/v1$/, "");
    pending = fetch(new URL(imageUrl, base), { headers: { Authorization: `Bearer ${token}` }, cache: "no-store" })
      .then(async (response) => {
        if (!response.ok) throw new Error("Image unavailable");
        const image = await response.blob();
        if (!image.type.startsWith("image/")) throw new Error("Invalid image");
        return URL.createObjectURL(image);
      });
    pending.catch(() => cache.delete(key));
    cache.set(key, pending);
  }
  return pending;
}

export default function ProtectedThumbnail({ frame, token, className }: { frame: Frame; token: string; className: string }) {
  const [source, setSource] = useState<string>();
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let active = true;
    loadImage(frame.image_url, token)
      .then((url) => { if (active) setSource(url); })
      .catch(() => { if (active) setFailed(true); });
    return () => { active = false; };
  }, [frame.image_url, token]);
  if (failed) return <span className={`${className} summary-thumb-empty`}>Image expired</span>;
  if (!source) return <span className={`${className} summary-thumb-empty`} aria-busy="true">Loading</span>;
  return <img className={className} src={source} alt={`Camera frame at ${clock(frame.captured_at)}`} />;
}
