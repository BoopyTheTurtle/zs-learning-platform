/** Thin fetch wrapper for core. The browser reaches core through the web origin (`/api/core`). */

export const CORE = "/api/core";

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
    /** The JSON body of the error answer, when core sent one (for example `{ code }`). */
    public body?: { detail?: string; code?: string },
  ) {
    super(message);
  }
}

async function failure(response: Response): Promise<ApiError> {
  const body = await response.json().catch(() => undefined);
  return new ApiError(response.status, response.statusText, body);
}

export async function request<T>(path: string, init: RequestInit = {}, token?: string | null): Promise<T> {
  const headers = new Headers(init.headers);
  if (token) headers.set("Authorization", `Bearer ${token}`);
  if (init.body) headers.set("Content-Type", "application/json");
  const response = await fetch(`${CORE}${path}`, { ...init, headers, cache: "no-store" });
  if (!response.ok) throw await failure(response);
  return (await response.json()) as T;
}

/** Fetch a file (a picture) with the bearer token; an <img> tag cannot send one. */
export async function requestBlob(path: string, token?: string | null): Promise<Blob> {
  const headers = new Headers();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const response = await fetch(`${CORE}${path}`, { headers });
  if (!response.ok) throw await failure(response);
  return response.blob();
}
