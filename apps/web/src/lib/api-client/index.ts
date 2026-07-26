export const API_BASE_URL =
  process.env.NEXT_PUBLIC_COMMERCE_AI_API_BASE_URL ?? "http://localhost:8000";

export type ApiErrorKind =
  | "aborted"
  | "forbidden"
  | "invalid_response"
  | "network"
  | "not_found"
  | "server"
  | "unauthenticated"
  | "validation";

export class ApiClientError extends Error {
  constructor(
    message: string,
    readonly kind: ApiErrorKind,
    readonly status: number | null = null,
  ) {
    super(message);
    this.name = "ApiClientError";
  }
}

function kindForStatus(status: number): ApiErrorKind {
  if (status === 401) return "unauthenticated";
  if (status === 403) return "forbidden";
  if (status === 404) return "not_found";
  if (status === 400 || status === 415 || status === 422) return "validation";
  return "server";
}

export async function requestJson<T>(
  path: string,
  init: RequestInit,
  decode: (value: unknown) => T,
): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      ...init,
      credentials: "include",
    });
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") {
      throw new ApiClientError("Request was cancelled.", "aborted");
    }
    throw new ApiClientError("The API could not be reached.", "network");
  }

  if (!response.ok) {
    throw new ApiClientError(await safeErrorMessage(response), kindForStatus(response.status), response.status);
  }

  let payload: unknown;
  try {
    payload = await response.json();
    return decode(payload);
  } catch (error) {
    if (error instanceof ApiClientError) throw error;
    throw new ApiClientError("The API returned an invalid response.", "invalid_response", response.status);
  }
}

async function safeErrorMessage(response: Response): Promise<string> {
  try {
    const payload: unknown = await response.json();
    if (
      typeof payload === "object" &&
      payload !== null &&
      "message" in payload &&
      typeof payload.message === "string"
    ) {
      return payload.message;
    }
  } catch {
    // Non-JSON error responses intentionally use the generic safe message.
  }
  return "The API request failed.";
}
