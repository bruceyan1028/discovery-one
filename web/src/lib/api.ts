/** Write path to the Discovery One API.
 *
 * The admin token lives in this browser's localStorage only. Read endpoints
 * (GET /api/...) are open; writes send it as a bearer token. When the page is
 * opened as a static build there is no /api, and every call rejects — the
 * boards keep their demo data and say so.
 */
import { isGitHubPages } from "./hosting";

const TOKEN_KEY = "discovery-one.adminToken";

export const getAdminToken = () => localStorage.getItem(TOKEN_KEY) ?? "";

export const setAdminToken = (value: string) => {
  const token = value.trim();
  if (token) localStorage.setItem(TOKEN_KEY, token);
  else localStorage.removeItem(TOKEN_KEY);
};

export class ApiError extends Error {
  readonly status: number;

  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

/** 401/403 plus a missing token: the panel shows the token field for this */
export const needsToken = (err: unknown) =>
  err instanceof ApiError && (err.status === 401 || err.status === 403);

async function call<T>(path: string, init: RequestInit): Promise<T> {
  if (isGitHubPages()) throw new ApiError("静态页面没有本地 API", 0);
  const headers: Record<string, string> = { ...(init.headers as Record<string, string> | undefined) };
  const token = getAdminToken();
  if (token) headers.Authorization = `Bearer ${token}`;
  if (init.body !== undefined) headers["Content-Type"] = "application/json";
  let res: Response;
  try {
    res = await fetch(path, { ...init, headers });
  } catch {
    throw new ApiError("无法连接本地 API", 0);
  }
  const text = await res.text();
  let data: unknown = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = null;
  }
  if (!res.ok) {
    const detail = (data as { detail?: unknown } | null)?.detail;
    const message = typeof detail === "string" ? detail : detail ? JSON.stringify(detail) : `HTTP ${res.status}`;
    throw new ApiError(message, res.status);
  }
  return data as T;
}

export const apiGet = <T>(path: string) => call<T>(path, { method: "GET", cache: "no-store" });

export const apiPost = <T>(path: string, body?: unknown) =>
  call<T>(path, { method: "POST", body: body === undefined ? undefined : JSON.stringify(body) });
