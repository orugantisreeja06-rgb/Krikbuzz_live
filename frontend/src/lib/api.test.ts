import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { apiFetch, apiPaths, jsonRequest } from "@/lib/api";

describe("frontend API client", () => {
  beforeEach(() => {
    localStorage.clear();
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("sends authenticated JSON requests and returns decoded responses", async () => {
    localStorage.setItem("krikbuzz_token", "test-token");
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ status: "running" }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    const result = await apiFetch<{ status: string }>(
      apiPaths.simulate("demo"),
      jsonRequest({}),
    );

    expect(result).toEqual({ status: "running" });
    expect(fetchMock).toHaveBeenCalledWith(
      "http://localhost:8000/api/matches/demo/simulate",
      expect.objectContaining({
        method: "POST",
        headers: expect.any(Headers),
      }),
    );
    const headers = fetchMock.mock.calls[0][1]?.headers as Headers;
    expect(headers.get("Authorization")).toBe("Bearer test-token");
    expect(headers.get("Content-Type")).toBe("application/json");
  });

  it("surfaces the API validation detail instead of a generic error", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(JSON.stringify({ detail: "Message was blocked." }), {
          status: 422,
          headers: { "Content-Type": "application/json" },
        }),
      ),
    );

    await expect(
      apiFetch("/api/matches/demo/chat", jsonRequest({ message: "bad" })),
    ).rejects.toMatchObject({
      name: "ApiError",
      message: "Message was blocked.",
      status: 422,
    });
  });

  it("encodes match IDs and includes the reconnect sequence", () => {
    expect(apiPaths.balls("demo/one", 12)).toBe(
      "/api/matches/demo%2Fone/balls?since=12",
    );
    expect(apiPaths.websocket("demo/one", 12)).toBe(
      "ws://localhost:8000/ws?matchId=demo%2Fone&since=12",
    );
  });
});
