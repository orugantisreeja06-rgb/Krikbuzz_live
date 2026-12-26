import { describe, expect, it } from "vitest";
import { scoreFromBalls } from "@/lib/score";
import type { Ball, Score } from "@/lib/types";

const emptyScore: Score = {
  innings: 1,
  runs: 0,
  wickets: 0,
  legal_balls: 0,
  overs: "0.0",
  run_rate: 0,
};

function delivery(
  sequence: number,
  values: Partial<Ball> = {},
): Ball {
  return {
    sequence,
    innings: 1,
    over_number: 1,
    ball_number: sequence,
    batter: "Batter",
    bowler: "Bowler",
    runs_off_bat: 0,
    extras: 0,
    total_runs: 0,
    wickets: 0,
    delivery_type: "normal",
    is_legal: true,
    commentary: null,
    created_at: "2026-01-01T00:00:00Z",
    ...values,
  };
}

describe("scoreFromBalls", () => {
  it("counts extras as runs but excludes illegal balls from overs and rate", () => {
    const score = scoreFromBalls(
      [
        delivery(1, { runs_off_bat: 4, total_runs: 4 }),
        delivery(2, {
          extras: 1,
          total_runs: 1,
          delivery_type: "wide",
          is_legal: false,
        }),
        delivery(3, { wickets: 1 }),
      ],
      emptyScore,
    );

    expect(score).toEqual({
      innings: 1,
      runs: 5,
      wickets: 1,
      legal_balls: 2,
      overs: "0.2",
      run_rate: 15,
    });
  });

  it("rounds exact half-hundredth run rates to even like the backend", () => {
    const balls = Array.from({ length: 16 }, (_, index) =>
      delivery(index + 1, {
        runs_off_bat: index === 0 ? 19 : 0,
        total_runs: index === 0 ? 19 : 0,
      }),
    );

    expect(scoreFromBalls(balls, emptyScore).run_rate).toBe(7.12);
  });
});
