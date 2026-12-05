/**
 * Return true when running in a browser outside localhost/127.0.0.1 (e.g. Vercel).
 */
export function isDeployedBrowser(): boolean {
  return (
    typeof window !== "undefined" &&
    window.location.hostname !== "localhost" &&
    window.location.hostname !== "127.0.0.1"
  );
}

/**
 * Resolve the backend API base URL.
 *
 * Priority:
 *  1. NEXT_PUBLIC_API_URL  – explicit override (works both client & server).
 *  2. BACKEND_URL          – Vercel service binding (server-side only).
 *  3. /api                 – browser fallback on non-localhost origins (Vercel rewrite).
 *  4. http://127.0.0.1:8000 – local development fallback.
 */
export function getApiUrl(): string {
  const explicitUrl = process.env.NEXT_PUBLIC_API_URL?.trim();
  if (explicitUrl) {
    return explicitUrl.replace(/\/+$/, "");
  }
  if (typeof window === "undefined" && process.env.BACKEND_URL) {
    return process.env.BACKEND_URL.replace(/\/+$/, "");
  }
  if (isDeployedBrowser()) {
    return "/api";
  }
  return "http://127.0.0.1:8000";
}

export function resolveApiUrl(path: string): string {
  const base = getApiUrl();
  const normalizedPath = path.startsWith("/") ? path : `/${path}`;
  return `${base}${normalizedPath}`;
}

type ApiError = { detail?: string };

export async function http<T>(
  path: string,
  init: RequestInit = {},
): Promise<T> {
  const token =
    typeof window === "undefined"
      ? null
      : window.localStorage.getItem("access_token");
  const headers = new Headers(init.headers);
  headers.set("Content-Type", "application/json");
  if (token) headers.set("Authorization", `Bearer ${token}`);

  const response = await fetch(resolveApiUrl(path), { ...init, headers });
  if (!response.ok) {
    const payload = (await response
      .json()
      .catch(() => null)) as ApiError | null;
    throw new Error(payload?.detail ?? "The request could not be completed.");
  }

  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}
