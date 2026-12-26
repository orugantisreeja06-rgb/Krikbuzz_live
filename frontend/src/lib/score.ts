import type { Ball, Score } from "@/lib/types";

function roundRunRate(runs: number, legalBalls: number): number {
  if (legalBalls === 0) {
    return 0;
  }
  const scaledNumerator = runs * 600;
  const lowerHundredth = Math.floor(scaledNumerator / legalBalls);
  const remainder = scaledNumerator - lowerHundredth * legalBalls;
  const midpointComparison = remainder * 2 - legalBalls;
  const roundedHundredth =
    midpointComparison > 0 ||
    (midpointComparison === 0 && lowerHundredth % 2 !== 0)
      ? lowerHundredth + 1
      : lowerHundredth;
  return roundedHundredth / 100;
}

export function scoreFromBalls(balls: Ball[], fallback: Score): Score {
  if (balls.length === 0) {
    return fallback;
  }
  const innings = balls.reduce(
    (current, ball) => Math.max(current, ball.innings),
    1,
  );
  const currentInnings = balls.filter((ball) => ball.innings === innings);
  const runs = currentInnings.reduce((total, ball) => total + ball.total_runs, 0);
  const wickets = currentInnings.reduce((total, ball) => total + ball.wickets, 0);
  const legalBalls = currentInnings.filter((ball) => ball.is_legal).length;
  return {
    innings,
    runs,
    wickets,
    legal_balls: legalBalls,
    overs: `${Math.floor(legalBalls / 6)}.${legalBalls % 6}`,
    run_rate: roundRunRate(runs, legalBalls),
  };
}
