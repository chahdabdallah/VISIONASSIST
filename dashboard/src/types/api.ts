/**
 * VISIONASSIST shared dashboard data types.
 *
 * IMPORTANT:
 * These are provisional frontend models.
 * Exact API field names and structures must be confirmed
 * against Member 3's approved OpenAPI specification.
 */

// IDs are represented as UUID strings.
export type UUID = string;

// Backend timestamps use ISO-8601 UTC strings.
export type UTCDateTime = string;

// The project supports English and French.
export type LanguageCode = "en" | "fr";

// Possible lifecycle states of a backend session.
export type SessionLifecycleStatus =
  | "created"
  | "active"
  | "stopping"
  | "stopped"
  | "failed";

// Represents a phone-camera session.
export interface Session {
  id: UUID; // Unique session identifier.
  status: SessionLifecycleStatus; // Session lifecycle state.
  started_at: UTCDateTime | null; // Start timestamp, when available.
  ended_at?: UTCDateTime | null; // End timestamp, if applicable.
}

// Represents one stored multimedia frame.
export interface Frame {
  id: UUID; // Unique frame identifier.
  session_id: UUID; // Session that produced the frame.
  captured_at: UTCDateTime | null; // Capture time, if known.
  ocr_text?: string | null; // Recognized text, when available.
  image_reference?: string | null; // Authorized image reference.
}

// Represents a spoken question.
export interface Question {
  id: UUID; // Unique question identifier.
  session_id: UUID; // Related session.
  recognized_text: string; // Speech-to-text question content.
  language: LanguageCode; // English or French.
  created_at: UTCDateTime; // Question timestamp.
}

// Represents the answer to a question.
export interface Answer {
  question_id: UUID; // Question associated with this answer.
  text?: string | null; // Answer text, when available.
  status: string; // Provisional answer processing status.
  evidence_frame_ids?: UUID[]; // Supporting stored frames.
  created_at?: UTCDateTime; // Timestamp, when available.
}

// Describes streaming and backend processing availability.
export interface ServiceStatus {
  streaming: string; // Camera streaming state.
  vision_worker: string; // Vision-processing state.
  database: string; // Database availability.
  ai: string; // AI service readiness.
}

// Represents a normalized error concept.
export interface ApiError {
  message: string; // Readable error message.
  status?: number; // HTTP status code, when available.
}
