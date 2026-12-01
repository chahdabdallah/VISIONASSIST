/**
 * VISIONASSIST dashboard API models.
 * Based on docs/contracts/API_CONTRACT.md, version 1.0.0-draft.
 * Formal approval from Members 1, 2 and 3 is still pending.
 */

// Identifiers are UUID strings, not numbers.
export type UUID = string;

// Timestamps are timezone-aware ISO-8601 UTC strings.
export type UTCDateTime = string;

// Only the approved languages are accepted.
export type LanguageCode = "en" | "fr";

// Backend-owned session lifecycle states.
export type SessionLifecycleStatus =
  | "created"
  | "active"
  | "stopping"
  | "stopped"
  | "failed";

// Credentials supplied by the backend, never signed by React.
export interface LiveKitCredentials {
  url: string; // LiveKit connection URL.
  room_name: string; // Authorized room name.
  participant_identity: string; // Authorized participant identity.
  access_token: string; // Short-lived LiveKit token.
}

// Response model for POST /api/v1/sessions.
export interface Session {
  session_id: UUID; // Backend-generated session ID.
  status: SessionLifecycleStatus; // Current session state.
  language: LanguageCode; // Session language.
  created_at: UTCDateTime; // Creation timestamp.
  livekit: LiveKitCredentials; // Scoped publisher connection data.
}

// Response model for POST /api/v1/sessions/{id}/viewer-token.
export interface ViewerTokenResponse {
  livekit: LiveKitCredentials; // Scoped viewer connection data.
  expires_at: UTCDateTime; // Viewer-token expiration.
}

// Non-secret local/Tailscale endpoints used only to pair the Android app.
export interface PairingResponse {
  backend_url: string;
  livekit_url: string;
}

// Short-lived application credential returned after a normal dashboard sign-in.
export interface LoginResponse {
  access_token: string;
  token_type: "bearer";
  expires_in: number;
}

export interface CurrentSessionResponse {
  session_id: UUID;
  status: "created" | "active";
}

// OCR result associated with a stored image.
export interface OcrRegion {
  text: string; // Recognized text.
  confidence: number; // Confidence supplied by the model.
  bounding_box: [number, number, number, number]; // Pixel coordinates.
}

// Object detection associated with a stored image.
export interface DetectedObject {
  label: string; // Detected object label.
  confidence: number; // Model confidence.
  bounding_box: [number, number, number, number]; // Pixel coordinates.
}

// Approved frame-processing states.
export type FrameProcessingStatus =
  | "pending"
  | "processing"
  | "completed"
  | "failed";

// Public frame response used for timeline and frame details.
export interface Frame {
  frame_id: UUID; // Persistent frame ID.
  session_id: UUID; // Owning session.
  captured_at: UTCDateTime; // Capture timestamp.
  processing_status: FrameProcessingStatus; // Processing state.
  width: number; // Frame width in pixels.
  height: number; // Frame height in pixels.
  image_url: string; // Protected image endpoint.
  ocr: OcrRegion[]; // OCR regions; empty array when none.
  objects: DetectedObject[]; // Detections; empty array when none.
}

// Approved question-processing states.
export type QuestionStatus =
  | "queued"
  | "transcribing"
  | "retrieving"
  | "generating"
  | "synthesizing"
  | "completed"
  | "failed"
  | "canceled";

// Question details and history share this model.
// Some fields are optional because history and pending questions differ.
export interface Question {
  question_id: UUID; // Backend-generated question ID.
  session_id: UUID; // Owning session.
  status: QuestionStatus; // Processing state.
  language: LanguageCode; // English or French.
  transcript?: string | null; // Recognized speech when available.
  answer_text?: string | null; // Generated response when available.
  uncertain?: boolean; // Whether visual evidence is uncertain.
  evidence_frame_ids?: UUID[]; // Referenced stored frames.
  audio_url?: string | null; // Authorized answer-audio endpoint.
  created_at: UTCDateTime; // Question creation time.
  completed_at?: UTCDateTime | null; // Completion time when available.
  error?: unknown; // Backend error payload, pending final definition.
}

// Frontend view of the answer-related fields within a Question.
// This is not a separate backend endpoint or response.
export type Answer = Pick<
  Question,
  | "answer_text"
  | "uncertain"
  | "evidence_frame_ids"
  | "audio_url"
  | "completed_at"
>;

// Component health states defined by the shared contract.
export type ComponentHealthState =
  | "starting"
  | "ready"
  | "connected"
  | "processing"
  | "disconnected"
  | "degraded"
  | "unavailable"
  | "stopped"
  | "error";

// Response model for GET /api/v1/sessions/{id}/status.
export interface ServiceStatus {
  session_id: UUID; // Session being monitored.
  status: SessionLifecycleStatus; // Backend lifecycle state.

  stream: {
    state: ComponentHealthState; // Camera connection state.
    camera_publishing: boolean; // Whether video is publishing.
  };

  vision_worker: {
    state: ComponentHealthState; // Vision-worker state.
    last_received_at?: UTCDateTime | null; // Last frame reception.
    last_processed_at?: UTCDateTime | null; // Last completed analysis.
    processed_frame_count?: number; // Frames with OCR/detection results.
    saved_frame_count?: number; // Frames saved (analysed or not).
    analysis_state?: "ready" | "loading" | "restarting" | "unavailable" | "in_process" | null; // OCR/detection models.
    queue_depth?: number; // Work waiting in the queue.
  };

  ai_service: {
    state: ComponentHealthState; // AI service readiness.
  };

  // Database health is not currently defined in this public response.
  // Do not invent a database field without contract approval.
}

// Standard nested backend error response.
export interface ApiError {
  error: {
    code: string; // Stable error identifier.
    message: string; // Readable explanation.
    request_id: UUID; // Request-tracing identifier.
  };
}

// Common format for paginated frame and question history results.
export interface PaginatedResponse<T> {
  items: T[]; // Records in the current page.
  next_cursor: string | null; // Cursor for the next page.
}


