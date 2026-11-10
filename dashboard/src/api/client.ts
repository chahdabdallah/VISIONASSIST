import { ApiRequestError, getErrorMessage } from "./errors";

// Read the backend address from Vite's environment configuration.
// The local address is only a development default.
const configuredBaseUrl =
  import.meta.env.VITE_API_BASE_URL || window.location.origin;

// Remove any trailing slash and an optional /api/v1 suffix.
const baseUrl = configuredBaseUrl
  .replace(/\/+$/, "")
  .replace(/\/api\/v1$/, "");

/**
 * Sends an HTTP request through the shared API client.
 *
 * T is the expected TypeScript response type.
 * Paths are relative to /api/v1.
 *
 * Example: apiRequest<SomeType>("/sessions")
 */
export async function apiRequest<T>(
  path: string,
  options: RequestInit = {},
): Promise<T> {
  // Prevent accidentally using an unrelated external URL.
  if (!path.startsWith("/") || path.startsWith("//") ||
      path.startsWith("/api/v1")) {
    throw new ApiRequestError(
      "API paths must start with / and be relative to /api/v1.",
    );
  }

  // Preserve any headers supplied by the calling feature.
  const headers = new Headers(options.headers);
  headers.set("Accept", "application/json");

  // Only set JSON content type when sending a regular request body.
  if (options.body && !(options.body instanceof FormData) &&
      !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  let response: Response;

  try {
    // Send the request through the browser's native fetch function.
    response = await fetch(`${baseUrl}/api/v1${path}`, {
      ...options,
      headers,
    });
  } catch {
    // Avoid displaying private request details in an error.
    throw new ApiRequestError(
      "Unable to reach the backend. Check your connection.",
    );
  }

  // Requests such as successful DELETE calls may return no body.
  if (response.status === 204) {
    return undefined as T;
  }

  // Read the body once and try to parse JSON safely.
  const responseText = await response.text();
  let data: unknown;

  try {
    data = responseText ? JSON.parse(responseText) : undefined;
  } catch {
    if (response.ok) {
      throw new ApiRequestError(
        "The backend returned an invalid JSON response.",
        response.status,
      );
    }
  }

  // Convert unsuccessful responses into consistent typed errors.
  if (!response.ok) {
    throw new ApiRequestError(
      getErrorMessage(data) || `Request failed (${response.status}).`,
      response.status,
    );
  }

  return data as T;
}


