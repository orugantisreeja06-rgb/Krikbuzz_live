import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { Scoreboard } from "@/components/Scoreboard";
import type { Match } from "@/lib/types";

const match: Match = {
  id: "demo",
  home_team: "Home XI",
  away_team: "Away XI",
  status: "live",
  score: {
    innings: 1,
    runs: 124,
    wickets: 3,
    legal_balls: 78,
    overs: "13.0",
    run_rate: 9.54,
  },
};

describe("Scoreboard", () => {
  it("renders the current score, innings, overs, and run rate accessibly", () => {
    render(<Scoreboard match={match} />);

    expect(screen.getByRole("heading", { name: "Current score" })).toBeTruthy();
    expect(screen.getByLabelText("124 runs for 3 wickets")).toBeTruthy();
    expect(screen.getByText("/3")).toBeTruthy();
    expect(screen.getByText(/13\.0\s+overs/)).toBeTruthy();
    expect(screen.getByText("9.54")).toBeTruthy();
    expect(screen.getByText("live")).toBeTruthy();
  });
});
