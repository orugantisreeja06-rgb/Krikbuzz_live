import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { MatchCenter } from "@/components/MatchCenter";
import { useMatch } from "@/hooks/useMatch";

vi.mock("@/hooks/useMatch", () => ({ useMatch: vi.fn() }));
vi.mock("@/components/AskMatch", () => ({ AskMatch: () => null }));
vi.mock("@/components/BallFeed", () => ({ BallFeed: () => null }));
vi.mock("@/components/Commentary", () => ({ Commentary: () => null }));
vi.mock("@/components/FanChat", () => ({ FanChat: () => null }));
vi.mock("@/components/InningsSummary", () => ({ InningsSummary: () => null }));
vi.mock("@/components/Leaderboard", () => ({ Leaderboard: () => null }));
vi.mock("@/components/MatchHeader", () => ({ MatchHeader: () => null }));
vi.mock("@/components/PredictionPanel", () => ({ PredictionPanel: () => null }));

describe("MatchCenter offline scorecard", () => {
  beforeEach(() => {
    vi.mocked(useMatch).mockReturnValue({
      match: {
        id: "demo",
        home_team: "Home XI",
        away_team: "Away XI",
        status: "live",
        score: {
          innings: 1,
          runs: 42,
          wickets: 3,
          legal_balls: 36,
          overs: "6.0",
          run_rate: 7,
        },
      },
      balls: [],
      liveWickets: [],
      chatMessages: [],
      loading: false,
      error: null,
      connection: "disconnected",
      scorecardStaleAt: "2026-12-26T10:00:00.000Z",
    });
  });

  it("shows cached score data with a clear stale/read-only notice", () => {
    render(<MatchCenter matchId="demo" />);

    expect(screen.getByLabelText("42 runs for 3 wickets")).toBeTruthy();
    expect(screen.getByText(/Offline cache saved on/)).toBeTruthy();
    expect(screen.getByText(/may be stale and is read-only/)).toBeTruthy();
  });
});
