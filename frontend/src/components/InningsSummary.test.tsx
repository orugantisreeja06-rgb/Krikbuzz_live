import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { InningsSummary } from "@/components/InningsSummary";
import { clearToken, setAuth } from "@/lib/auth";

const completedSummary = {
  match_id: "demo",
  innings: 1,
  status: "available",
  highlights: ["Final score fact.", "Boundary fact.", "Wicket fact."],
};

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("InningsSummary", () => {
  beforeEach(() => {
    clearToken();
  });

  afterEach(() => {
    cleanup();
    clearToken();
    vi.unstubAllGlobals();
  });

  it("renders exactly three persisted highlights using the authenticated endpoint", async () => {
    setAuth({
      access_token: "summary-test-token",
      token_type: "bearer",
      user: {
        id: 1,
        email: "fan@example.com",
        name: "Fan",
        role: "fan",
      },
    });
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse([completedSummary]));
    vi.stubGlobal("fetch", fetchMock);

    render(<InningsSummary matchId="demo" />);

    const highlights = await screen.findAllByRole("listitem");
    expect(highlights).toHaveLength(3);
    expect(highlights.map((item) => item.textContent)).toEqual(
      completedSummary.highlights,
    );
    expect(fetchMock).toHaveBeenCalledWith(
      expect.stringContaining("/api/matches/demo/innings-summaries"),
      expect.objectContaining({
        headers: expect.any(Headers),
      }),
    );
    const requestHeaders = fetchMock.mock.calls[0][1]?.headers as Headers;
    expect(requestHeaders.get("Authorization")).toBe(
      "Bearer summary-test-token",
    );
  });

  it("shows loading until the summary request resolves", async () => {
    let resolveRequest!: (response: Response) => void;
    const pendingRequest = new Promise<Response>((resolve) => {
      resolveRequest = resolve;
    });
    vi.stubGlobal("fetch", vi.fn().mockReturnValue(pendingRequest));
    render(<InningsSummary matchId="demo" />);

    expect(screen.getByRole("status").textContent).toContain(
      "Loading innings summaries...",
    );
    await act(async () => {
      resolveRequest(jsonResponse([]));
    });
    expect(
      await screen.findByText("No completed innings summary is available yet."),
    ).toBeTruthy();
  });

  it("shows generation and unavailable states", async () => {
    vi.stubGlobal(
      "fetch",
      vi
        .fn()
        .mockResolvedValueOnce(
          jsonResponse([
            {
              match_id: "demo",
              innings: 1,
              status: "generating",
              highlights: null,
            },
          ]),
        )
        .mockResolvedValueOnce(
          jsonResponse([
            {
              match_id: "demo",
              innings: 1,
              status: "unavailable",
              highlights: null,
            },
          ]),
        ),
    );
    const { rerender } = render(<InningsSummary matchId="demo" />);

    expect(
      await screen.findByText("Generating three grounded highlights..."),
    ).toBeTruthy();

    rerender(<InningsSummary matchId="demo-unavailable" />);
    expect(
      await screen.findByText(/summary is unavailable/i),
    ).toBeTruthy();
  });

  it("shows API errors and allows retrying", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(
        jsonResponse({ detail: "Summary service is unavailable." }, 503),
      )
      .mockResolvedValueOnce(jsonResponse([completedSummary]));
    vi.stubGlobal("fetch", fetchMock);
    render(<InningsSummary matchId="demo" />);

    expect(
      await screen.findByRole("alert"),
    ).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));

    expect(await screen.findByText("Final score fact.")).toBeTruthy();
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });
});
