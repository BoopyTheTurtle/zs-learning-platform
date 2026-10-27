/** Thin fetch wrapper for core. The browser reaches core through the web origin (`/api/core`). */

export const CORE = "/api/core";

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

export async function request<T>(path: string, init: RequestInit = {}, token?: string | null): Promise<T> {
  const headers = new Headers(init.headers);
  if (token) headers.set("Authorization", `Bearer ${token}`);
  if (init.body) headers.set("Content-Type", "application/json");
  const response = await fetch(`${CORE}${path}`, { ...init, headers, cache: "no-store" });
  if (!response.ok) throw new ApiError(response.status, response.statusText);
  return (await response.json()) as T;
}
