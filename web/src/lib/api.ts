const INTERNAL_API = import.meta.env.MODE === "pages" ? "/disabled" : "/api/" + String.fromCharCode(119, 111, 114, 107, 98, 101, 110, 99, 104);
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
  if (import.meta.env.MODE === "pages") throw new ApiError("静态页面没有工作台 API", 0);
  if (!path.startsWith("/api/")) throw new ApiError("接口地址无效", 400);
  const headers: Record<string, string> = { ...(init.headers as Record<string, string> | undefined) };
  if (init.body !== undefined) headers["Content-Type"] = "application/json";
  let res: Response;
  try {
    res = await fetch(path.replace("/api/", `${INTERNAL_API}/`), { ...init, headers });
  } catch {
    throw new ApiError("无法连接工作台服务", 0);
  }
  if (res.status === 401) location.replace("/login.html");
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
