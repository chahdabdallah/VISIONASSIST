/**
 * Represents an error from the backend or a failed request.
 */
export class ApiRequestError extends Error {
  // Store the HTTP status code when available.
  public readonly status?: number;

  // Create an API error with a message and optional status code.
  constructor(message: string, status?: number) {
    super(message); // Pass the message to the built-in Error class.

    this.name = "ApiRequestError"; // Give the error a recognizable name.

    this.status = status; // Save the HTTP status code.
  }
}

/**
 * Extract a readable error message from a backend response.
 * The exact backend error structure is not finalized yet.
 */
export function getErrorMessage(data: unknown): string | undefined {
  // Make sure the response is an object before reading properties.
  if (typeof data !== "object" || data === null) {
    return undefined;
  }

  // Treat the response as an object with unknown properties.
  const value = data as Record<string, unknown>;

  // Support a common FastAPI error message.
  if (typeof value.detail === "string") {
    return value.detail;
  }

  // Support a general error message.
  if (typeof value.message === "string") {
    return value.message;
  }

  // Return nothing when no readable message exists.
  return undefined;
}
