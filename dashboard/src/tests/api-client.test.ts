import { afterEach, describe, expect, it, vi } from "vitest";
import { apiRequest } from "../api/client";
import { ApiRequestError } from "../api/errors";

// Restore the original fetch function after every test.
afterEach(() => {
  vi.unstubAllGlobals();
});

describe("Shared API client", () => {
  it("adds /api/v1 to requests", async () => {
    // Simulate a successful backend response.
    const mockFetch = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      text: async () => '{"id":"test-session"}',
    });

    vi.stubGlobal("fetch", mockFetch);

    const result = await apiRequest<{ id: string }>("/sessions");

    expect(result.id).toBe("test-session");

    // Verify that the API version prefix is included.
    expect(mockFetch).toHaveBeenCalledWith(
      expect.stringContaining("/api/v1/sessions"),
      expect.any(Object),
    );
  });

  it("handles backend HTTP errors", async () => {
    // Simulate an unavailable backend endpoint.
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: false,
        status: 503,
        text: async () => '{"detail":"Service unavailable"}',
      }),
    );

    await expect(apiRequest("/sessions")).rejects.toMatchObject({
      name: "ApiRequestError",
      status: 503,
      message: "Service unavailable",
    });
  });

  it("handles network failures", async () => {
    // Simulate a disconnected backend.
    vi.stubGlobal(
      "fetch",
      vi.fn().mockRejectedValue(new Error("Network failure")),
    );

    await expect(apiRequest("/sessions")).rejects.toBeInstanceOf(
      ApiRequestError,
    );
  });

  it("rejects invalid API paths", async () => {
    // Requests must stay inside the shared API path.
    await expect(
      apiRequest("https://example.com/sessions"),
    ).rejects.toBeInstanceOf(ApiRequestError);
  });
});
