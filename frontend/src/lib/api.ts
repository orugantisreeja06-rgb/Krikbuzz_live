import { authorizationHeader } from "@/lib/auth";

const apiUrl = (
  process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000"
).replace(/\/+$/, "");
export const apiOrigin = new URL(apiUrl).origin;

export type PublicApiResult<T> = {
  data: T;
  staleAt: string | null;
};

export class ApiError extends Error {
  readonly status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

async function apiRequest<T>(
  path: string,
  init: RequestInit | undefined,
  includeAuthorization: boolean,
): Promise<{ data: T; response: Response }> {
  const headers = new Headers(init?.headers);
  if (!headers.has("Accept")) {
    headers.set("Accept", "application/json");
  }
  if (init?.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  if (includeAuthorization) {
    for (const [name, value] of Object.entries(authorizationHeader())) {
      if (!headers.has(name)) {
        headers.set(name, value);
      }
    }
  }

  const response = await fetch(`${apiUrl}${path}`, {
    ...init,
    headers,
  });

  if (!response.ok) {
    const body = await response.text();
    let message = body || `Request failed with status ${response.status}.`;
    try {
      const parsed: unknown = JSON.parse(body);
      if (
        parsed !== null &&
        typeof parsed === "object" &&
        "detail" in parsed &&
        typeof parsed.detail === "string"
      ) {
        message = parsed.detail;
      } else if (
        parsed !== null &&
        typeof parsed === "object" &&
        "detail" in parsed &&
        Array.isArray(parsed.detail)
      ) {
        const details = parsed.detail.flatMap((item: unknown) => {
          if (
            item !== null &&
            typeof item === "object" &&
            "msg" in item &&
            typeof item.msg === "string"
          ) {
            return [item.msg];
          }
          return [];
        });
        if (details.length > 0) {
          message = details.join(" ");
        }
      }
    } catch {
      // The response may be plain text rather than JSON.
    }
    throw new ApiError(message, response.status);
  }

  if (response.status === 204) {
    return { data: undefined as T, response };
  }

  return { data: (await response.json()) as T, response };
}

export async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const result = await apiRequest<T>(path, init, true);
  return result.data;
}

export async function apiFetchPublic<T>(path: string): Promise<PublicApiResult<T>> {
  const result = await apiRequest<T>(
    path,
    { credentials: "omit" },
    false,
  );
  const isOfflineCache =
    result.response.headers.get("X-Krikbuzz-Offline") === "true";
  return {
    data: result.data,
    staleAt: isOfflineCache
      ? result.response.headers.get("X-Krikbuzz-Cached-At") ?? "unknown"
      : null,
  };
}

export const apiPaths = {
  health: "/api/health",
  signup: "/api/auth/signup",
  login: "/api/auth/login",
  matches: "/api/matches",
  balls: (matchId: string, since?: number) => {
    const query = since === undefined ? "" : `?since=${since}`;
    return `/api/matches/${encodeURIComponent(matchId)}/balls${query}`;
  },
  predictions: (matchId: string) =>
    `/api/matches/${encodeURIComponent(matchId)}/predictions`,
  leaderboard: (matchId: string) =>
    `/api/matches/${encodeURIComponent(matchId)}/leaderboard`,
  chat: (matchId: string) => `/api/matches/${encodeURIComponent(matchId)}/chat`,
  ask: (matchId: string) => `/api/matches/${encodeURIComponent(matchId)}/ask`,
  inningsSummaries: (matchId: string) =>
    `/api/matches/${encodeURIComponent(matchId)}/innings-summaries`,
  simulate: (matchId: string) =>
    `/api/matches/${encodeURIComponent(matchId)}/simulate`,
  websocket: (matchId: string, since?: number) => {
    const base = (
      process.env.NEXT_PUBLIC_WS_URL ?? "ws://localhost:8000"
    ).replace(/\/+$/, "");
    const sinceQuery = since === undefined ? "" : `&since=${since}`;
    return `${base}/ws?matchId=${encodeURIComponent(matchId)}${sinceQuery}`;
  },
} as const;

export const jsonRequest = (body: unknown): RequestInit => ({
  method: "POST",
  body: JSON.stringify(body),
});
