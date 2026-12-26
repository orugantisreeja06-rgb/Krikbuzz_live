import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { BallFeed } from "@/components/BallFeed";
import type { Ball } from "@/lib/types";

const ball: Ball = {
  sequence: 1,
  innings: 1,
  over_number: 1,
  ball_number: 1,
  batter: "Batter",
  bowler: "Bowler",
  runs_off_bat: 4,
  extras: 0,
  total_runs: 4,
  wickets: 0,
  delivery_type: "normal",
  is_legal: true,
  commentary: null,
  created_at: "2026-01-01T00:00:00Z",
};

describe("BallFeed", () => {
  it("renders one-based delivery positions in standard over notation", () => {
    render(<BallFeed balls={[ball]} />);

    expect(screen.getByText("0.1")).toBeTruthy();
    expect(screen.getByText("4 runs")).toBeTruthy();
  });
});
