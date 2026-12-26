import { readFileSync } from "node:fs";
import path from "node:path";
import { runInNewContext } from "node:vm";
import { describe, expect, it, vi } from "vitest";

const APP_ORIGIN = "https://krikbuzz.test";
const API_ORIGIN = "https://api.krikbuzz.test";

type RequestLike = {
  url: string;
  method: string;
  mode: string;
  credentials: RequestCredentials;
  headers: Headers;
};

type WorkerEvent = {
  request: RequestLike;
  clientId: string;
  respondWith?: (response: Promise<Response> | Response) => void;
  waitUntil: (promise: Promise<unknown>) => void;
};

function createWorker() {
  const listeners = new Map<string, (event: WorkerEvent) => void>();
  const stores = new Map<string, Map<string, Response>>();
  let online = true;

  const fetchMock = vi.fn(async (request: string | RequestLike) => {
    const url = new URL(
      typeof request === "string" ? request : request.url,
      APP_ORIGIN,
    );
    if (!online) {
      throw new TypeError("Network unavailable.");
    }
    if (url.origin === API_ORIGIN && url.pathname === "/api/matches") {
      return new Response(JSON.stringify([{ id: "demo", score: { runs: 12 } }]), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    }
    if (
      url.origin === API_ORIGIN &&
      url.pathname === "/api/matches/demo/balls"
    ) {
      return new Response(JSON.stringify([{ sequence: 1 }]), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    }
    if (url.pathname === "/manifest.webmanifest") {
      return new Response(JSON.stringify({ name: "Krikbuzz Live" }), {
        status: 200,
        headers: { "Content-Type": "application/manifest+json" },
      });
    }
    if (url.pathname === "/offline.html") {
      return new Response(
        readFileSync(path.resolve("public", "offline.html"), "utf8"),
        {
          status: 200,
          headers: { "Content-Type": "text/html" },
        },
      );
    }
    if (url.pathname.startsWith("/icons/")) {
      return new Response("icon", { status: 200 });
    }
    return new Response(`<html>online ${url.pathname}</html>`, {
      status: 200,
      headers: { "Content-Type": "text/html" },
    });
  });

  const getKey = (request: string | RequestLike) =>
    new URL(typeof request === "string" ? request : request.url, APP_ORIGIN).href;
  const caches = {
    open: async (name: string) => {
      let entries = stores.get(name);
      if (!entries) {
        entries = new Map();
        stores.set(name, entries);
      }
      return {
        addAll: async (urls: string[]) => {
          for (const url of urls) {
            const response = await fetchMock(url);
            entries?.set(getKey(url), response.clone());
          }
        },
        match: async (request: string | RequestLike) =>
          entries?.get(getKey(request))?.clone(),
        put: async (request: string | RequestLike, response: Response) => {
          entries?.set(getKey(request), response.clone());
        },
      };
    },
    match: async (request: string | RequestLike) => {
      for (const entries of stores.values()) {
        const response = entries.get(getKey(request));
        if (response) {
          return response.clone();
        }
      }
      return undefined;
    },
    keys: async () => [...stores.keys()],
    delete: async (name: string) => stores.delete(name),
  };
  const workerSelf = {
    location: new URL(
      `${APP_ORIGIN}/service-worker.js?apiOrigin=${encodeURIComponent(API_ORIGIN)}`,
    ),
    addEventListener: (type: string, handler: (event: WorkerEvent) => void) =>
      listeners.set(type, handler),
    skipWaiting: vi.fn(async () => undefined),
    clients: {
      get: async (id: string) =>
        id === "demo-client" ? { url: `${APP_ORIGIN}/match/demo` } : null,
      claim: vi.fn(async () => undefined),
    },
  };
  const script = readFileSync(
    path.resolve("public", "service-worker.js"),
    "utf8",
  );
  runInNewContext(script, {
    self: workerSelf,
    caches,
    fetch: fetchMock,
    URL,
    Request,
    Response,
    Headers,
    Date,
    Promise,
  });

  async function install() {
    let completion: Promise<unknown> | undefined;
    listeners.get("install")?.({
      request: {} as RequestLike,
      clientId: "",
      waitUntil: (promise) => {
        completion = promise;
      },
    });
    await completion;
  }

  async function fetchRequest(
    request: RequestLike,
    clientId = "demo-client",
  ): Promise<Response | null> {
    let responsePromise: Promise<Response> | undefined;
    const pending: Promise<unknown>[] = [];
    listeners.get("fetch")?.({
      request,
      clientId,
      respondWith: (response) => {
        responsePromise = Promise.resolve(response);
      },
      waitUntil: (promise) => pending.push(promise),
    });
    if (!responsePromise) {
      return null;
    }
    const response = await responsePromise;
    await Promise.all(pending);
    return response;
  }

  return {
    fetchMock,
    fetchRequest,
    install,
    setOnline(value: boolean) {
      online = value;
    },
    stores,
  };
}

describe("offline service worker", () => {
  it("caches an online match page for a later offline navigation", async () => {
    const worker = createWorker();
    await worker.install();
    const shell = worker.stores.get("krikbuzz-shell-v1");
    expect(shell?.has(`${APP_ORIGIN}/offline.html`)).toBe(true);
    expect(shell?.has(`${APP_ORIGIN}/manifest.webmanifest`)).toBe(true);
    const request: RequestLike = {
      url: `${APP_ORIGIN}/match/demo`,
      method: "GET",
      mode: "navigate",
      credentials: "same-origin",
      headers: new Headers(),
    };

    const online = await worker.fetchRequest(request);
    expect(await online?.text()).toContain("online /match/demo");

    const staticAsset: RequestLike = {
      url: `${APP_ORIGIN}/_next/static/app.js`,
      method: "GET",
      mode: "same-origin",
      credentials: "same-origin",
      headers: new Headers(),
    };
    const onlineAsset = await worker.fetchRequest(staticAsset);
    expect(await onlineAsset?.text()).toContain("online /_next/static/app.js");

    worker.setOnline(false);
    const offline = await worker.fetchRequest(request);
    expect(await offline?.text()).toContain("online /match/demo");

    const cachedAsset = await worker.fetchRequest(staticAsset);
    expect(await cachedAsset?.text()).toContain("online /_next/static/app.js");
  });

  it("serves the offline scorecard page when the match document was not cached", async () => {
    const worker = createWorker();
    await worker.install();
    worker.setOnline(false);
    const offline = await worker.fetchRequest({
      url: `${APP_ORIGIN}/match/demo`,
      method: "GET",
      mode: "navigate",
      credentials: "same-origin",
      headers: new Headers(),
    });

    const html = await offline?.text();
    expect(html).toContain(`content="${API_ORIGIN}"`);
    expect(html).toContain("Cached demo scorecard");
    expect(html).toContain("Read-only while offline");
  });

  it("caches public demo score data and labels its offline response as stale", async () => {
    const worker = createWorker();
    const request: RequestLike = new Request(
      `${API_ORIGIN}/api/matches/demo/balls`,
      { method: "GET", credentials: "omit" },
    );

    const online = await worker.fetchRequest(request);
    expect(await online?.json()).toEqual([{ sequence: 1 }]);

    worker.setOnline(false);
    const stale = await worker.fetchRequest(request);
    expect(await stale?.json()).toEqual([{ sequence: 1 }]);
    expect(stale?.headers.get("X-Krikbuzz-Offline")).toBe("true");
    expect(stale?.headers.get("X-Krikbuzz-Cached-At")).toBeTruthy();
  });

  it("does not intercept authenticated or private API responses", async () => {
    const worker = createWorker();
    await worker.install();
    const authorizedScoreRequest: RequestLike = new Request(
      `${API_ORIGIN}/api/matches/demo/balls`,
      {
        method: "GET",
        credentials: "omit",
        headers: { Authorization: "Bearer private-test-token" },
      },
    );
    const privateChatRequest: RequestLike = new Request(
      `${API_ORIGIN}/api/matches/demo/chat`,
      { method: "POST", credentials: "omit" },
    );
    const cacheBefore = [...worker.stores.values()].reduce(
      (total, entries) => total + entries.size,
      0,
    );

    expect(await worker.fetchRequest(authorizedScoreRequest)).toBeNull();
    expect(await worker.fetchRequest(privateChatRequest)).toBeNull();
    const cacheAfter = [...worker.stores.values()].reduce(
      (total, entries) => total + entries.size,
      0,
    );
    expect(cacheAfter).toBe(cacheBefore);
  });
});
