const SHELL_CACHE = "krikbuzz-shell-v1";
const SCORECARD_CACHE = "krikbuzz-demo-scorecard-v1";
const PRECACHE_URLS = [
  "/",
  "/offline.html",
  "/manifest.webmanifest",
  "/icons/icon-192.png",
  "/icons/icon-512.png",
];

function configuredApiOrigin() {
  const value = new URL(self.location.href).searchParams.get("apiOrigin");
  if (!value) {
    return null;
  }
  try {
    const origin = new URL(value);
    if (
      origin.origin !== value.replace(/\/+$/, "") ||
      !["https:", "http:"].includes(origin.protocol)
    ) {
      return null;
    }
    return origin.origin;
  } catch {
    return null;
  }
}

const API_ORIGIN = configuredApiOrigin();

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches
      .open(SHELL_CACHE)
      .then((cache) => cache.addAll(PRECACHE_URLS))
      .then(() => self.skipWaiting()),
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((names) =>
        Promise.all(
          names
            .filter(
              (name) =>
                name.startsWith("krikbuzz-shell-") && name !== SHELL_CACHE,
            )
            .map((name) => caches.delete(name)),
        ),
      )
      .then(() => self.clients.claim()),
  );
});

async function cacheableDemoRequest(request, clientId, url) {
  if (
    !API_ORIGIN ||
    url.origin !== API_ORIGIN ||
    request.method !== "GET" ||
    request.credentials !== "omit" ||
    request.headers.has("Authorization") ||
    url.search
  ) {
    return false;
  }
  const allowedPath =
    url.pathname === "/api/matches" ||
    url.pathname === "/api/matches/demo/balls";
  if (!allowedPath || !clientId) {
    return false;
  }
  const client = await self.clients.get(clientId);
  if (!client) {
    return false;
  }
  try {
    return new URL(client.url).pathname === "/match/demo";
  } catch {
    return false;
  }
}

async function storeScorecardResponse(request, response) {
  const headers = new Headers(response.headers);
  headers.set("X-Krikbuzz-Cached-At", new Date().toISOString());
  headers.delete("content-encoding");
  headers.delete("content-length");
  headers.delete("transfer-encoding");
  const cached = new Response(await response.clone().arrayBuffer(), {
    status: response.status,
    statusText: response.statusText,
    headers,
  });
  const cache = await caches.open(SCORECARD_CACHE);
  await cache.put(request, cached);
}

async function markScorecardStale(response) {
  const headers = new Headers(response.headers);
  headers.set("X-Krikbuzz-Offline", "true");
  headers.delete("content-encoding");
  headers.delete("content-length");
  headers.delete("transfer-encoding");
  return new Response(await response.arrayBuffer(), {
    status: response.status,
    statusText: response.statusText,
    headers,
  });
}

async function handleNavigation(request) {
  const cache = await caches.open(SHELL_CACHE);
  try {
    const response = await fetch(request);
    if (response.ok && response.headers.get("content-type")?.includes("text/html")) {
      await cache.put(request, response.clone());
    }
    return response;
  } catch (error) {
    const cached = await cache.match(request);
    if (cached) {
      return cached;
    }
    const offlinePage = await caches.match("/offline.html");
    if (offlinePage) {
      if (
        API_ORIGIN &&
        new URL(request.url).pathname === "/match/demo"
      ) {
        const headers = new Headers(offlinePage.headers);
        const html = (await offlinePage.text()).replace(
          "__KRIKBUZZ_API_ORIGIN__",
          API_ORIGIN,
        );
        return new Response(html, {
          status: offlinePage.status,
          statusText: offlinePage.statusText,
          headers,
        });
      }
      return offlinePage;
    }
    throw error;
  }
}

async function handleStaticAsset(request) {
  const cache = await caches.open(SHELL_CACHE);
  const cached = await cache.match(request);
  if (cached) {
    return cached;
  }
  const response = await fetch(request);
  if (response.ok) {
    await cache.put(request, response.clone());
  }
  return response;
}

async function handleScorecardRequest(request, event) {
  try {
    const response = await fetch(request);
    if (
      response.ok &&
      response.headers.get("content-type")?.includes("application/json")
    ) {
      event.waitUntil(storeScorecardResponse(request, response));
      return response;
    }
    return response;
  } catch (error) {
    const cache = await caches.open(SCORECARD_CACHE);
    const cached = await cache.match(request);
    if (!cached) {
      throw error;
    }
    return markScorecardStale(cached);
  }
}

self.addEventListener("fetch", (event) => {
  const request = event.request;
  if (
    request.method !== "GET" ||
    request.headers.has("Authorization")
  ) {
    return;
  }
  const url = new URL(request.url);
  if (url.origin === self.location.origin) {
    if (request.mode === "navigate" && !url.search) {
      event.respondWith(handleNavigation(request));
      return;
    }
    if (
      url.pathname.startsWith("/_next/static/") ||
      url.pathname.startsWith("/icons/") ||
      url.pathname === "/manifest.webmanifest"
    ) {
      event.respondWith(handleStaticAsset(request));
    }
    return;
  }
  if (
    !API_ORIGIN ||
    url.origin !== API_ORIGIN ||
    request.credentials !== "omit" ||
    request.headers.has("Authorization") ||
    url.search ||
    ![
      "/api/matches",
      "/api/matches/demo/balls",
    ].includes(url.pathname)
  ) {
    return;
  }
  event.respondWith(
    cacheableDemoRequest(request, event.clientId, url).then((shouldCache) => {
      if (!shouldCache) {
        return fetch(request);
      }
      return handleScorecardRequest(request, event);
    }),
  );
});
