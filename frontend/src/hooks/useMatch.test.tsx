import { act, cleanup, renderHook, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useMatch } from "@/hooks/useMatch";
import type { Ball } from "@/lib/types";

const baseMatch = {
  id: "demo",
  home_team: "Home XI",
  away_team: "Away XI",
  status: "live",
  score: {
    innings: 1,
    runs: 1,
    wickets: 0,
    legal_balls: 1,
    overs: "0.1",
    run_rate: 6,
  },
};

class MockWebSocket {
  static instances: MockWebSocket[] = [];
  onopen: (() => void) | null = null;
  onmessage: ((event: MessageEvent) => void) | null = null;
  onerror: (() => void) | null = null;
  onclose: ((event: CloseEvent) => void) | null = null;
  close = vi.fn();

  constructor(readonly url: string) {
    MockWebSocket.instances.push(this);
  }

  receive(payload: unknown) {
    this.onmessage?.({ data: JSON.stringify(payload) } as MessageEvent);
  }
}

function responseFor(
  url: string,
  runs: number,
  staleAt?: string,
  storedBalls: Ball[] = [],
): Response {
  const body = url.endsWith("/balls")
    ? storedBalls
    : [{ ...baseMatch, score: { ...baseMatch.score, runs } }];
  const headers = new Headers({ "Content-Type": "application/json" });
  if (staleAt) {
    headers.set("X-Krikbuzz-Offline", "true");
    headers.set("X-Krikbuzz-Cached-At", staleAt);
  }
  return new Response(JSON.stringify(body), { status: 200, headers });
}

describe("useMatch offline scorecard behavior", () => {
  beforeEach(() => {
    MockWebSocket.instances = [];
    vi.stubGlobal("WebSocket", MockWebSocket);
  });

  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
  });

  it("exposes the timestamp of cached scorecard data", async () => {
    const cachedAt = "2026-12-26T10:00:00.000Z";
    vi.stubGlobal(
      "fetch",
      vi.fn((input: RequestInfo | URL) =>
        Promise.resolve(responseFor(String(input), 42, cachedAt)),
      ),
    );
    const { result } = renderHook(() => useMatch("demo"));

    await waitFor(() => {
      expect(result.current.loading).toBe(false);
    });
    expect(result.current.match?.score.runs).toBe(42);
    expect(result.current.scorecardStaleAt).toBe(cachedAt);
  });

  it("refreshes match data when connectivity returns", async () => {
    let matchRequests = 0;
    const fetchMock = vi.fn((input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith("/api/matches")) {
        matchRequests += 1;
      }
      return Promise.resolve(
        responseFor(url, matchRequests > 1 ? 42 : 7),
      );
    });
    vi.stubGlobal("fetch", fetchMock);
    const { result } = renderHook(() => useMatch("demo"));

    await waitFor(() => {
      expect(result.current.match?.score.runs).toBe(7);
    });
    expect(fetchMock).toHaveBeenCalledTimes(2);

    act(() => {
      window.dispatchEvent(new Event("online"));
    });

    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledTimes(4);
      expect(result.current.match?.score.runs).toBe(42);
    });
    expect(result.current.scorecardStaleAt).toBeNull();
  });

  it("starts WebSocket replay after the stored baseline and exposes only live wickets", async () => {
    const makeBall = (sequence: number, wickets: number): Ball => ({
      sequence,
      innings: 1,
      over_number: 1,
      ball_number: sequence,
      batter: "Batter",
      bowler: "Bowler",
      runs_off_bat: 0,
      extras: 0,
      total_runs: 0,
      wickets,
      delivery_type: "normal",
      is_legal: true,
      commentary: null,
      created_at: "2026-12-26T10:00:00Z",
    });
    const historicalWicket = makeBall(5, 1);
    vi.stubGlobal(
      "fetch",
      vi.fn((input: RequestInfo | URL) =>
        Promise.resolve(
          responseFor(String(input), 7, undefined, [historicalWicket]),
        ),
      ),
    );
    const { result } = renderHook(() => useMatch("demo"));

    await waitFor(() => {
      expect(result.current.loading).toBe(false);
      expect(MockWebSocket.instances).toHaveLength(1);
    });
    expect(result.current.liveWickets).toEqual([]);
    expect(MockWebSocket.instances[0].url).toContain("since=5");

    act(() => {
      MockWebSocket.instances[0].receive({
        type: "ball",
        data: makeBall(6, 0),
      });
    });
    expect(result.current.liveWickets).toEqual([]);

    const newWicket = makeBall(7, 1);
    act(() => {
      MockWebSocket.instances[0].receive({
        type: "ball",
        data: newWicket,
      });
      MockWebSocket.instances[0].receive({
        type: "ball",
        data: newWicket,
      });
    });
    expect(result.current.liveWickets).toEqual([newWicket]);
  });

  it("waits for a fresh snapshot before opening a socket from stale offline data", async () => {
    const historicalWicket: Ball = {
      sequence: 5,
      innings: 1,
      over_number: 1,
      ball_number: 5,
      batter: "Batter",
      bowler: "Bowler",
      runs_off_bat: 0,
      extras: 0,
      total_runs: 0,
      wickets: 1,
      delivery_type: "normal",
      is_legal: true,
      commentary: null,
      created_at: "2026-12-26T10:00:00Z",
    };
    const cachedAt = "2026-12-26T10:00:00Z";
    let online = false;
    vi.stubGlobal(
      "fetch",
      vi.fn((input: RequestInfo | URL) =>
        Promise.resolve(
          responseFor(
            String(input),
            online ? 12 : 7,
            online ? undefined : cachedAt,
            [historicalWicket],
          ),
        ),
      ),
    );
    const { result } = renderHook(() => useMatch("demo"));

    await waitFor(() => expect(result.current.loading).toBe(false));
    expect(result.current.scorecardStaleAt).toBe(cachedAt);
    expect(MockWebSocket.instances).toHaveLength(0);
    expect(result.current.liveWickets).toEqual([]);

    online = true;
    act(() => {
      window.dispatchEvent(new Event("online"));
    });

    await waitFor(() => expect(MockWebSocket.instances).toHaveLength(1));
    expect(MockWebSocket.instances[0].url).toContain("since=5");
    expect(result.current.liveWickets).toEqual([]);
  });
});
