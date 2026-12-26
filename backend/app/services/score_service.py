"""Derive the current innings score from persistent deliveries."""

from collections.abc import Iterable
from dataclasses import dataclass

from app.models.ball import Ball


@dataclass(frozen=True)
class Score:
    innings: int
    runs: int
    wickets: int
    legal_balls: int
    overs: str
    run_rate: float


def calculate_score(balls: Iterable[Ball]) -> Score:
    rows = list(balls)
    innings = max((ball.innings for ball in rows), default=1)
    current_innings = [ball for ball in rows if ball.innings == innings]
    runs = sum(ball.total_runs for ball in current_innings)
    wickets = sum(ball.wickets for ball in current_innings)
    legal_balls = sum(ball.is_legal for ball in current_innings)
    return score_from_totals(innings, runs, wickets, legal_balls)


def score_from_totals(
    innings: int, runs: int, wickets: int, legal_balls: int
) -> Score:
    overs = f"{legal_balls // 6}.{legal_balls % 6}"
    run_rate = round(runs * 6 / legal_balls, 2) if legal_balls else 0.0
    return Score(
        innings=innings,
        runs=runs,
        wickets=wickets,
        legal_balls=legal_balls,
        overs=overs,
        run_rate=run_rate,
    )
