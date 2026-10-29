/** Thin fetch wrapper. The browser reaches each service through the web origin (`/api/<service>`). */

export const CORE = "/api/core";
export const KNOWLEDGE = "/api/knowledge";

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
    /** The JSON body of the error answer, when the service sent one (for example `{ code }`). */
    public body?: { detail?: string; code?: string },
  ) {
    super(message);
  }
}

/**
 * Knowledge answers `{detail: {code, message}}`; core answers `{detail, code}`. Both reach callers
 * as `body: {detail, code}`.
 */
async function failure(response: Response): Promise<ApiError> {
  const raw = (await response.json().catch(() => undefined)) as
    | { detail?: unknown; code?: string }
    | undefined;
  const detail = raw?.detail;
  if (detail && typeof detail === "object" && "code" in detail) {
    const { code, message } = detail as { code: string; message?: string };
    return new ApiError(response.status, response.statusText, { code, detail: message });
  }
  return new ApiError(response.status, response.statusText, raw as { detail?: string; code?: string } | undefined);
}

export async function request<T>(
  path: string,
  init: RequestInit = {},
  token?: string | null,
  base: string = CORE,
): Promise<T> {
  const headers = new Headers(init.headers);
  if (token) headers.set("Authorization", `Bearer ${token}`);
  // A FormData body sets its own multipart header (with the boundary); leave it alone.
  if (init.body && !(init.body instanceof FormData)) headers.set("Content-Type", "application/json");
  const response = await fetch(`${base}${path}`, { ...init, headers, cache: "no-store" });
  if (!response.ok) throw await failure(response);
  // A 204 (a discarded draft) has no body.
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

/** Fetch a file (a picture, a PDF) with the bearer token; an <img> or <iframe> cannot send one. */
export async function requestBlob(path: string, token?: string | null, base: string = CORE): Promise<Blob> {
  const headers = new Headers();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const response = await fetch(`${base}${path}`, { headers });
  if (!response.ok) throw await failure(response);
  return response.blob();
}
