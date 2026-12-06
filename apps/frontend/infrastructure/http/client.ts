import serviceConfig from "../../../../services.config.json";

export type ServiceName = "backend" | "chatGraph";

const LOCAL_HOSTS = new Set(["localhost", "127.0.0.1", "0.0.0.0"]);

function isLocalHostname(hostname: string): boolean {
  return LOCAL_HOSTS.has(hostname.toLowerCase());
}

function isLocalUrl(url: string): boolean {
  try {
    return isLocalHostname(new URL(url).hostname);
  } catch {
    return false;
  }
}

/** Return true when running in a browser outside localhost/127.0.0.1 (e.g. Vercel). */
export function isDeployedBrowser(): boolean {
  return (
    typeof window !== "undefined" && !isLocalHostname(window.location.hostname)
  );
}

function resolveExplicitPublicUrl(service: ServiceName): string | undefined {
  // Literal process.env.NEXT_PUBLIC_* reads are required for Next.js build-time inlining.
  const raw =
    service === "backend"
      ? process.env.NEXT_PUBLIC_API_URL
      : process.env.NEXT_PUBLIC_LANGGRAPH_API_URL;
  const trimmed = raw?.trim().replace(/\/+$/, "");
  if (!trimmed) return undefined;
  if (isDeployedBrowser() && isLocalUrl(trimmed)) return undefined;
  return trimmed;
}

/**
 * Resolve the URL for a monorepo service from the shared services.config.json.
 *
 * Switches deterministically between local URLs and Vercel same-origin prefixes
 * (or server-side Vercel bindings / deployment URLs).
 */
export function getServiceUrl(
  service: ServiceName,
  options?: { absolute?: boolean },
): string {
  const localUrl =
    service === "backend"
      ? serviceConfig.local.backendUrl
      : serviceConfig.local.chatGraphUrl;
  const prodPrefix =
    service === "backend"
      ? serviceConfig.prod.backendPrefix
      : serviceConfig.prod.chatGraphPrefix;

  let resolved = resolveExplicitPublicUrl(service);

  if (!resolved && typeof window === "undefined") {
    const serverBinding =
      service === "backend" ? process.env.BACKEND_URL?.trim() : undefined;
    if (serverBinding && !(process.env.VERCEL && isLocalUrl(serverBinding))) {
      resolved = serverBinding.replace(/\/+$/, "");
    } else if (process.env.VERCEL) {
      const vercelHost =
        process.env.VERCEL_PROJECT_PRODUCTION_URL?.trim() ||
        process.env.VERCEL_URL?.trim();
      if (vercelHost) {
        resolved = `https://${vercelHost.replace(/^https?:\/\//, "").replace(/\/+$/, "")}${prodPrefix}`;
      }
    }
  }

  if (!resolved) {
    resolved = isDeployedBrowser() ? prodPrefix : localUrl;
  }

  if (
    options?.absolute &&
    resolved.startsWith("/") &&
    typeof window !== "undefined"
  ) {
    return `${window.location.origin}${resolved}`;
  }

  return resolved;
}

/** Resolve the backend API base URL. */
export function getApiUrl(): string {
  return getServiceUrl("backend");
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
