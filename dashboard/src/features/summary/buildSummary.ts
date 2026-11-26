import type { Frame, Question } from "../../types/api";

// Pure summary logic, kept apart from the page so it can be tested directly.

const SIGN_CONFIDENCE = 0.8; // Only clearly read text counts as a sign.
const MAX_SIGNS = 30;

export interface SignSighting {
  text: string;
  firstSeen: string;
  count: number;
  frame: Frame;
}

export interface TripSummary {
  start?: string;
  end?: string;
  frameCount: number;
  signs: SignSighting[];
  objects: { label: string; frames: number }[];
  questions: Question[];
}

function normalise(text: string) {
  return text.replace(/\s+/g, " ").trim();
}

/** Builds the summary from stored frames and questions (pure, testable). */
export function buildSummary(frames: Frame[], questions: Question[]): TripSummary {
  const ordered = [...frames].sort((a, b) => a.captured_at.localeCompare(b.captured_at));
  const signs = new Map<string, SignSighting & { confidence: number }>();
  const objects = new Map<string, number>();
  for (const frame of ordered) {
    for (const region of frame.ocr) {
      const text = normalise(region.text);
      if (region.confidence < SIGN_CONFIDENCE || text.replace(/[^\p{L}\p{N}]/gu, "").length < 2) continue;
      const key = text.toUpperCase();
      const known = signs.get(key);
      if (!known) signs.set(key, { text, firstSeen: frame.captured_at, count: 1, frame, confidence: region.confidence });
      else {
        known.count += 1;
        if (region.confidence > known.confidence) { known.frame = frame; known.confidence = region.confidence; }
      }
    }
    for (const label of new Set(frame.objects.map((item) => item.label))) {
      objects.set(label, (objects.get(label) ?? 0) + 1);
    }
  }
  const asked = questions
    .filter((question) => question.status === "completed" && question.transcript)
    .sort((a, b) => a.created_at.localeCompare(b.created_at));
  const times = [...ordered.map((frame) => frame.captured_at), ...asked.map((question) => question.created_at)].sort();
  return {
    start: times[0],
    end: times[times.length - 1],
    frameCount: frames.length,
    signs: [...signs.values()]
      .sort((a, b) => a.firstSeen.localeCompare(b.firstSeen))
      .slice(0, MAX_SIGNS)
      .map(({ text, firstSeen, count, frame }) => ({ text, firstSeen, count, frame })),
    objects: [...objects.entries()]
      .map(([label, count]) => ({ label, frames: count }))
      .sort((a, b) => b.frames - a.frames || a.label.localeCompare(b.label))
      .slice(0, 10),
    questions: asked,
  };
}

/** Short local time, e.g. "20:50" or "08:50 PM". */
export function clock(value?: string) {
  return value ? new Date(value).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) : "–";
}

/** "1 min", "1 h 5 min". */
export function duration(start?: string, end?: string) {
  if (!start || !end) return "–";
  const minutes = Math.max(0, Math.round((Date.parse(end) - Date.parse(start)) / 60000));
  return minutes < 60 ? `${minutes} min` : `${Math.floor(minutes / 60)} h ${minutes % 60} min`;
}

/** Session-specific PDF file name, e.g. "VISIONASSIST Trip Report 2026-11-26 20-50 (44c61fd2)". */
export function reportFileName(sessionId: string, start?: string) {
  const when = start ? new Date(start) : new Date();
  const pad = (value: number) => String(value).padStart(2, "0");
  const date = `${when.getFullYear()}-${pad(when.getMonth() + 1)}-${pad(when.getDate())}`;
  const time = `${pad(when.getHours())}-${pad(when.getMinutes())}`;
  return `VISIONASSIST Trip Report ${date} ${time} (${sessionId.slice(0, 8)})`;
}
