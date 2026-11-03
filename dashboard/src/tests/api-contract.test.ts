import { describe, expect, it } from "vitest";
import { getErrorMessage } from "../api/errors";
import type { Session, Frame, Question, ServiceStatus, ApiError } from "../types/api";

// These fixtures are for automated testing only.
const sessionId = "2a32ffca-ec45-4dc0-a954-d480105364d1";
const frameId = "6ef3575f-927d-49de-ac51-18edc363dd67";

describe("Shared API contract compatibility", () => {
  it("accepts the documented session response", () => {
    const session: Session = {
      session_id: sessionId,
      status: "created",
      language: "en",
      created_at: "2026-11-09T15:30:00Z",
      livekit: {
        url: "wss://livekit.example.test",
        room_name: `visionassist_${sessionId}`,
        participant_identity: `camera_${sessionId}`,
        access_token: "TEST_ONLY_PLACEHOLDER",
      },
    };

    expect(session.session_id).toBe(sessionId);
    expect(session.livekit.room_name).toContain(sessionId);
  });

  it("accepts the documented frame and object structure", () => {
    const frame: Frame = {
      frame_id: frameId,
      session_id: sessionId,
      captured_at: "2026-11-09T15:34:45Z",
      processing_status: "completed",
      width: 1280,
      height: 720,
      image_url: `/api/v1/frames/${frameId}/image`,
      ocr: [{
        text: "Room 204",
        confidence: 0.94,
        bounding_box: [100, 80, 320, 140],
      }],
      objects: [{
        label: "door",
        confidence: 0.82,
        bounding_box: [70, 30, 500, 690],
      }],
    };

    expect(frame.objects[0].label).toBe("door");
    expect(frame.ocr[0].text).toBe("Room 204");
  });

  it("accepts the documented question-history structure", () => {
    const question: Question = {
      question_id: "30bd443f-2cdf-4fb6-96d0-fe7785f70c72",
      session_id: sessionId,
      status: "completed",
      language: "en",
      transcript: "What did the sign say?",
      answer_text: "The earlier sign appears to say Room 204.",
      uncertain: false,
      evidence_frame_ids: [frameId],
      created_at: "2026-11-09T15:35:00Z",
    };

    expect(question.evidence_frame_ids).toContain(frameId);
  });

  it("distinguishes camera and worker health", () => {
    const health: ServiceStatus = {
      session_id: sessionId,
      status: "active",
      stream: { state: "connected", camera_publishing: true },
      vision_worker: {
        state: "processing",
        last_received_at: "2026-11-09T15:34:05Z",
        last_processed_at: "2026-11-09T15:34:04Z",
        processed_frame_count: 18,
        queue_depth: 2,
      },
      ai_service: { state: "ready" },
    };

    expect(health.stream.state).toBe("connected");
    expect(health.vision_worker.state).toBe("processing");
  });

  it("parses the contract's nested error message", () => {
    const response: ApiError = {
      error: {
        code: "SESSION_NOT_FOUND",
        message: "The requested session does not exist.",
        request_id: "f4d88c0c-49fd-47c7-95b1-5e617853962a",
      },
    };

    expect(getErrorMessage(response)).toBe(
      "The requested session does not exist.",
    );
  });
});
