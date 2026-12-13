import type { AuthResponse } from "@/lib/types";

let accessToken: string | null = null;
let refreshPromise: Promise<AuthResponse | null> | null = null;

export class ApiError extends Error {
  code: string;
  status: number;
  details: unknown;

  constructor(message: string, code = "request_failed", status = 0, details: unknown = null) {
    super(message);
    this.name = "ApiError";
    this.code = code;
    this.status = status;
    this.details = details;
  }
}

export function setAccessToken(token: string | null) {
  accessToken = token;
}

export function getAccessToken() {
  return accessToken;
}

export function notifyUnauthorized() {
  if (typeof window !== "undefined") {
    window.dispatchEvent(new Event("docmind:unauthorized"));
  }
}

function isFormData(body: BodyInit | null | undefined): body is FormData {
  return typeof FormData !== "undefined" && body instanceof FormData;
}

export async function refreshSession(): Promise<AuthResponse | null> {
  if (refreshPromise) return refreshPromise;
  refreshPromise = (async () => {
    try {
      const response = await fetch("/api/v1/auth/refresh", {
        method: "POST",
        credentials: "include",
        headers: { Accept: "application/json" },
      });
      if (!response.ok) {
        accessToken = null;
        return null;
      }
      const data = (await response.json()) as AuthResponse;
      accessToken = data.access_token;
      return data;
    } catch {
      accessToken = null;
      return null;
    } finally {
      refreshPromise = null;
    }
  })();
  return refreshPromise;
}

type FetchOptions = { retryOnUnauthorized?: boolean };

export async function apiFetch(
  path: string,
  init: RequestInit = {},
  options: FetchOptions = {},
): Promise<Response> {
  const headers = new Headers(init.headers);
  if (accessToken) headers.set("Authorization", `Bearer ${accessToken}`);
  if (init.body && !isFormData(init.body) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  headers.set("Accept", headers.get("Accept") ?? "application/json");
  const hadToken = Boolean(accessToken);

  const response = await fetch(path, {
    ...init,
    headers,
    credentials: "include",
  });

  if (response.status === 401 && options.retryOnUnauthorized !== false) {
    const session = await refreshSession();
    if (session) {
      return apiFetch(path, init, { retryOnUnauthorized: false });
    }
    if (hadToken) notifyUnauthorized();
  }
  return response;
}

async function parseError(response: Response): Promise<ApiError> {
  let payload: unknown = null;
  try {
    payload = await response.json();
  } catch {
    // Non-JSON error body; fall back to the status text.
  }
  const envelope = payload as
    | { error?: { message?: string; code?: string; details?: unknown } }
    | null;
  return new ApiError(
    envelope?.error?.message ?? response.statusText ?? "The request failed.",
    envelope?.error?.code ?? "request_failed",
    response.status,
    envelope?.error?.details ?? null,
  );
}

export async function apiJson<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await apiFetch(path, init);
  if (!response.ok) throw await parseError(response);
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

export async function apiBlob(path: string): Promise<Blob> {
  const response = await apiFetch(path);
  if (!response.ok) throw await parseError(response);
  return response.blob();
}
