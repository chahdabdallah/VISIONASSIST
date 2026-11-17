import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import userEvent from "@testing-library/user-event";
import LivePage from "../features/live/LivePage";
import { DashboardSessionProvider, useDashboardSession } from "../app/DashboardSessionContext";
import { ApiRequestError } from "../api/errors";
import { useState } from "react";
import { apiRequest } from "../api/client";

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
    on() { return this; }
    removeAllListeners() { return this; }
    connect = vi.fn().mockResolvedValue(undefined);
    disconnect = vi.fn().mockResolvedValue(undefined);
  }
  return {
    Room: TestRoom,
    RoomEvent: { TrackSubscribed: "subscribed", TrackUnsubscribed: "unsubscribed", Disconnected: "disconnected", Reconnecting: "reconnecting", Reconnected: "reconnected" },
    Track: { Source: { Camera: "camera" } },
    RemoteVideoTrack: class {},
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
