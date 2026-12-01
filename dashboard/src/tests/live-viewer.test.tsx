import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import userEvent from "@testing-library/user-event";
import LivePage from "../features/live/LivePage";
import { DashboardSessionProvider, useDashboardSession } from "../app/DashboardSessionContext";
import { ApiRequestError } from "../api/errors";
import { useState } from "react";
import { apiRequest } from "../api/client";
import * as livekit from "livekit-client";

vi.mock("../api/client", () => ({ apiRequest: vi.fn() }));
vi.mock("../features/status/useSessionStatus", () => ({
  useSessionStatus: () => ({
    data: undefined,
    isLoading: false,
    isFetching: false,
    error: undefined,
    dataUpdatedAt: 0,
  }),
}));
vi.mock("livekit-client", () => {
  class TestRoom {
    remoteParticipants = new Map();
    canPlaybackAudio = true;
    handlers = new Map<string, (...args: unknown[]) => void>();
    localParticipant = {
      isMicrophoneEnabled: false,
      setMicrophoneEnabled: vi.fn(async function (this: { isMicrophoneEnabled: boolean }, enabled: boolean) { this.isMicrophoneEnabled = enabled; }),
      publishData: vi.fn().mockResolvedValue(undefined),
    };
    constructor() { rooms.push(this); }
    on(event: string, handler: (...args: unknown[]) => void) { this.handlers.set(event, handler); return this; }
    removeAllListeners() { return this; }
    startAudio = vi.fn().mockResolvedValue(undefined);
    connect = vi.fn().mockResolvedValue(undefined);
    disconnect = vi.fn().mockResolvedValue(undefined);
  }
  const rooms: TestRoom[] = [];
  return {
    Room: TestRoom,
    rooms,
    RoomEvent: { TrackSubscribed: "subscribed", TrackUnsubscribed: "unsubscribed", Disconnected: "disconnected", Reconnecting: "reconnecting", Reconnected: "reconnected", TrackMuted: "muted", TrackUnmuted: "unmuted", AudioPlaybackStatusChanged: "playback", DataReceived: "data", ConnectionQualityChanged: "quality" },
    Track: { Source: { Camera: "camera", Microphone: "microphone" } },
    RemoteVideoTrack: class {},
    RemoteAudioTrack: class {},
  };
});

const SESSION_ID = "c206d211-4081-418d-af7e-fe7613a41b21";

function renderLivePage() {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={queryClient}>
      <DashboardSessionProvider>
        <LivePage />
      </DashboardSessionProvider>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  vi.mocked(apiRequest).mockReset();
});
afterEach(() => {
  vi.clearAllMocks();
});

async function fillFields() {
  const user = userEvent.setup();
  await user.type(screen.getByLabelText("Session ID (UUID)"), SESSION_ID);
  await user.type(screen.getByLabelText("Backend login access token"), "backend-test-jwt");
  return user;
}

describe("Authorized React viewer", () => {
  it("requests a room-scoped viewer token via the existing API client", async () => {
    vi.mocked(apiRequest).mockResolvedValue({
      livekit: {
        url: "ws://127.0.0.1:7880",
        room_name: `visionassist_${SESSION_ID}`,
        participant_identity: "dashboard_test",
        access_token: "viewer-test-jwt",
      },
      expires_at: "2026-11-04T12:15:00Z",
    });
    renderLivePage();
    const user = await fillFields();
    await user.click(screen.getByRole("button", { name: "Connect viewer" }));
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Waiting for the phone camera"));
    expect(apiRequest).toHaveBeenCalledWith(
      `/sessions/${SESSION_ID}/viewer-token`,
      { method: "POST", headers: { Authorization: "Bearer backend-test-jwt" } },
    );
    await user.click(screen.getByRole("button", { name: "Disconnect" }));
    expect(screen.getByRole("status")).toHaveTextContent("Disconnected");
  });

  it("refuses an invalid session identifier without contacting the backend", async () => {
    renderLivePage();
    const user = userEvent.setup();
    await user.type(screen.getByLabelText("Session ID (UUID)"), "not-a-uuid");
    await user.type(screen.getByLabelText("Backend login access token"), "some-token");
    await user.click(screen.getByRole("button", { name: "Connect viewer" }));
    expect(screen.getByRole("alert")).toHaveTextContent("valid session UUID");
    expect(apiRequest).not.toHaveBeenCalled();
  });

  it("shows denied authorization without connecting to a room", async () => {
    vi.mocked(apiRequest).mockRejectedValue(new Error("Session not found"));
    renderLivePage();
    const user = await fillFields();
    await user.click(screen.getByRole("button", { name: "Connect viewer" }));
    await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent("Session not found"));
    expect(screen.getByRole("status")).toHaveTextContent("Failed");
  });
});

describe("Returning to the Live Stream tab", () => {
  it("reconnects the viewer automatically with the saved dashboard session", async () => {
    vi.mocked(apiRequest).mockResolvedValue({
      status: "active",
      livekit: {
        url: "ws://127.0.0.1:7880",
        room_name: `visionassist_${SESSION_ID}`,
        participant_identity: "dashboard_test",
        access_token: "viewer-test-jwt",
      },
      expires_at: "2026-11-04T12:15:00Z",
    });
    function Harness() {
      const session = useDashboardSession();
      const [onLiveTab, setOnLiveTab] = useState(false);
      return <>
        <button type="button" onClick={() => { session.setSession(SESSION_ID, "saved-jwt"); setOnLiveTab(true); }}>back to live</button>
        {onLiveTab && <LivePage />}
      </>;
    }
    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={queryClient}>
        <DashboardSessionProvider><Harness /></DashboardSessionProvider>
      </QueryClientProvider>,
    );
    await userEvent.setup().click(screen.getByRole("button", { name: "back to live" }));
    await waitFor(() => expect(apiRequest).toHaveBeenCalledWith(
      `/sessions/${SESSION_ID}/viewer-token`,
      { method: "POST", headers: { Authorization: "Bearer saved-jwt" } },
    ));
  });

  it("unlocks email and password when the saved sign-in has expired", async () => {
    vi.mocked(apiRequest).mockRejectedValue(new ApiRequestError("Invalid authentication credentials", 401));
    renderLivePage();
    const user = await fillFields();
    expect(screen.getByLabelText("VISIONASSIST email")).toBeDisabled();
    await user.click(screen.getByRole("button", { name: "Connect viewer" }));
    await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent("sign-in has expired"));
    expect(screen.getByLabelText("VISIONASSIST email")).toBeEnabled();
    expect(screen.getByLabelText("VISIONASSIST password")).toBeEnabled();
  });
});

describe("Helper voice call", () => {
  type FakeRoom = {
    handlers: Map<string, (...args: unknown[]) => void>;
    localParticipant: {
      isMicrophoneEnabled: boolean;
      setMicrophoneEnabled: ReturnType<typeof vi.fn>;
      publishData: ReturnType<typeof vi.fn>;
    };
  };
  const latestRoom = () => {
    const rooms = (livekit as unknown as { rooms: FakeRoom[] }).rooms;
    return rooms[rooms.length - 1];
  };
  function sendAsking(room: FakeRoom, active: boolean) {
    const payload = new TextEncoder().encode(JSON.stringify({ type: "asking", active }));
    room.handlers.get("data")?.(payload, undefined, undefined, "visionassist.call");
  }
  function sentMessages(room: FakeRoom) {
    return room.localParticipant.publishData.mock.calls.map(
      ([payload]) => JSON.parse(new TextDecoder().decode(payload as Uint8Array)) as { type: string; active: boolean },
    );
  }

  async function connect() {
    vi.mocked(apiRequest).mockResolvedValue({
      livekit: {
        url: "ws://127.0.0.1:7880",
        room_name: `visionassist_${SESSION_ID}`,
        participant_identity: "dashboard_test",
        access_token: "viewer-test-jwt",
      },
      expires_at: "2026-11-04T12:15:00Z",
    });
    renderLivePage();
    const user = await fillFields();
    await user.click(screen.getByRole("button", { name: "Connect viewer" }));
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Waiting for the phone camera"));
    return user;
  }

  it("starts muted, and a tap opens and closes the microphone", async () => {
    const user = await connect();
    const talk = screen.getByRole("button", { name: "Talk to the user" });
    expect(talk).toHaveAttribute("aria-pressed", "false");
    expect(screen.getByText("Muted")).toBeInTheDocument();
    const room = latestRoom();

    await user.click(talk);
    await waitFor(() => expect(screen.getByText("On air")).toBeInTheDocument());
    // Clear helper voice, and the phone is told to stay quiet.
    expect(room.localParticipant.setMicrophoneEnabled).toHaveBeenLastCalledWith(
      true, { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
    );
    expect(sentMessages(room)).toEqual([{ type: "helperTalking", active: true }]);
    expect(screen.getByRole("button", { name: "Mute my mic" })).toHaveAttribute("aria-pressed", "true");

    await user.click(screen.getByRole("button", { name: "Mute my mic" }));
    await waitFor(() => expect(screen.getByText("Muted")).toBeInTheDocument());
    expect(room.localParticipant.setMicrophoneEnabled).toHaveBeenLastCalledWith(false, undefined);
    expect(sentMessages(room)).toEqual([
      { type: "helperTalking", active: true },
      { type: "helperTalking", active: false },
    ]);
  });

  it("stops talking while the user records a question", async () => {
    const user = await connect();
    await user.click(screen.getByRole("button", { name: "Talk to the user" }));
    await waitFor(() => expect(screen.getByText("On air")).toBeInTheDocument());
    const room = latestRoom();

    sendAsking(room, true);
    await waitFor(() => expect(screen.getByText(/asking a question/)).toBeInTheDocument());
    await waitFor(() => expect(screen.getByText("Muted")).toBeInTheDocument());
    expect(room.localParticipant.setMicrophoneEnabled).toHaveBeenLastCalledWith(false, undefined);
    expect(screen.getByRole("button", { name: "Talk to the user" })).toBeDisabled();

    sendAsking(room, false);
    await waitFor(() => expect(screen.queryByText(/asking a question/)).not.toBeInTheDocument());
    expect(screen.getByRole("button", { name: "Talk to the user" })).toBeEnabled();
    expect(screen.getByText("Muted")).toBeInTheDocument();
  });
});

describe("Phone status and spoken messages", () => {
  type FakeRoom = {
    handlers: Map<string, (...args: unknown[]) => void>;
    localParticipant: { publishData: ReturnType<typeof vi.fn> };
  };
  const latestRoom = () => {
    const rooms = (livekit as unknown as { rooms: FakeRoom[] }).rooms;
    return rooms[rooms.length - 1];
  };

  async function connect() {
    vi.mocked(apiRequest).mockResolvedValue({
      livekit: {
        url: "ws://127.0.0.1:7880",
        room_name: `visionassist_${SESSION_ID}`,
        participant_identity: "dashboard_test",
        access_token: "viewer-test-jwt",
      },
      expires_at: "2026-11-04T12:15:00Z",
    });
    renderLivePage();
    const user = await fillFields();
    await user.click(screen.getByRole("button", { name: "Connect viewer" }));
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Waiting for the phone camera"));
    return user;
  }

  it("shows the battery, network and video signal reported by the phone", async () => {
    await connect();
    const room = latestRoom();
    const status = new TextEncoder().encode(JSON.stringify({ type: "phoneStatus", battery: 15, charging: false, network: "wifi" }));
    room.handlers.get("data")?.(status, undefined, undefined, "visionassist.call");
    room.handlers.get("quality")?.("poor", { isLocal: false });
    const panel = await screen.findByRole("region", { name: "Phone status" });
    await waitFor(() => expect(panel).toHaveTextContent("15%"));
    expect(panel).toHaveTextContent("Wi-Fi");
    expect(panel).toHaveTextContent("Poor");
    expect(panel).toHaveTextContent("The phone battery is low.");
  });

  it("sends a quick phrase and a typed message for the phone to read aloud", async () => {
    const user = await connect();
    const room = latestRoom();
    await user.click(screen.getByRole("button", { name: "Turn left." }));
    await user.type(screen.getByLabelText("Message"), "The door is on your right.");
    await user.click(screen.getByRole("button", { name: "Send" }));
    await waitFor(() => expect(room.localParticipant.publishData).toHaveBeenCalledTimes(2));
    const sent = room.localParticipant.publishData.mock.calls.map(
      ([payload]) => JSON.parse(new TextDecoder().decode(payload as Uint8Array)) as unknown,
    );
    expect(sent).toEqual([
      { type: "helperMessage", text: "Turn left.", language: "en" },
      { type: "helperMessage", text: "The door is on your right.", language: "en" },
    ]);
    expect(screen.getByLabelText("Message")).toHaveValue("");
    expect(screen.getByRole("list", { name: "Messages sent" })).toHaveTextContent("The door is on your right.");
  });

  it("switches the message language to French", async () => {
    const user = await connect();
    await user.click(screen.getByRole("button", { name: "FR" }));
    await user.click(screen.getByRole("button", { name: "Tournez à gauche." }));
    const room = latestRoom();
    await waitFor(() => expect(room.localParticipant.publishData).toHaveBeenCalled());
    const [payload] = room.localParticipant.publishData.mock.calls[0];
    expect(JSON.parse(new TextDecoder().decode(payload as Uint8Array))).toEqual({ type: "helperMessage", text: "Tournez à gauche.", language: "fr" });
  });
});
