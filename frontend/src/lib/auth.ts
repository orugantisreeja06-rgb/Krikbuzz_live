import type { AuthResponse, User } from "@/lib/types";

const TOKEN_KEY = "krikbuzz_token";
const USER_KEY = "krikbuzz_user";
export const AUTH_CHANGED_EVENT = "krikbuzz:auth-changed";
let cachedUserText: string | null | undefined;
let cachedUser: User | null = null;

export function getToken(): string | null {
  if (typeof window === "undefined") {
    return null;
  }
  return window.localStorage.getItem(TOKEN_KEY);
}

export function setToken(token: string): void {
  window.localStorage.setItem(TOKEN_KEY, token);
}

export function clearToken(): void {
  window.localStorage.removeItem(TOKEN_KEY);
  window.localStorage.removeItem(USER_KEY);
  window.dispatchEvent(new Event(AUTH_CHANGED_EVENT));
}

export function getUser(): User | null {
  if (typeof window === "undefined") {
    return null;
  }
  const stored = window.localStorage.getItem(USER_KEY);
  if (stored === cachedUserText) {
    return cachedUser;
  }
  cachedUserText = stored;
  if (!stored) {
    cachedUser = null;
    return null;
  }
  try {
    const user: unknown = JSON.parse(stored);
    if (
      user !== null &&
      typeof user === "object" &&
      "id" in user &&
      typeof user.id === "number" &&
      "name" in user &&
      typeof user.name === "string" &&
      "email" in user &&
      typeof user.email === "string" &&
      "role" in user &&
      (user.role === "fan" || user.role === "admin")
    ) {
      cachedUser = {
        id: user.id,
        email: user.email,
        name: user.name,
        role: user.role,
      };
      return cachedUser;
    }
  } catch {
    cachedUser = null;
    return null;
  }
  cachedUser = null;
  return null;
}

export function setAuth(auth: AuthResponse): void {
  setToken(auth.access_token);
  window.localStorage.setItem(USER_KEY, JSON.stringify(auth.user));
  window.dispatchEvent(new Event(AUTH_CHANGED_EVENT));
}

export function subscribeAuth(callback: () => void): () => void {
  window.addEventListener(AUTH_CHANGED_EVENT, callback);
  window.addEventListener("storage", callback);
  return () => {
    window.removeEventListener(AUTH_CHANGED_EVENT, callback);
    window.removeEventListener("storage", callback);
  };
}

export function authorizationHeader(): { Authorization: string } | Record<string, never> {
  const token = getToken();
  if (!token) {
    return {};
  }
  return { Authorization: `Bearer ${token}` };
}
