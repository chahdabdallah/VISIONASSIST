/**
 * Represents a failed API request.
 */
export class ApiRequestError extends Error {
  public readonly status?: number; // HTTP status, when available.

  constructor(message: string, status?: number) {
    super(message); // Initialize the built-in Error class.
    this.name = "ApiRequestError"; // Identify the error type.
    this.status = status; // Retain the optional HTTP status.
  }
}

/**
 * Extracts an error message from an unknown backend response.
 * Prioritizes the current shared contract's nested error format.
 */
export function getErrorMessage(data: unknown): string | undefined {
  // Only objects can contain error fields.
  if (typeof data !== "object" || data === null) {
    return undefined;
  }

  const value = data as Record<string, unknown>;

  // Read the contract-defined "error" object.
  if (typeof value.error === "object" && value.error !== null) {
    const error = value.error as Record<string, unknown>;

    // Display the contract's standard error.message.
    if (typeof error.message === "string") {
      return error.message;
    }
  }

  // Remain compatible with ordinary FastAPI detail responses.
  if (typeof value.detail === "string") {
    return value.detail;
  }

  // Support a flat message as a fallback.
  if (typeof value.message === "string") {
    return value.message;
  }

  // Return no message if the response has no supported structure.
  return undefined;
}
