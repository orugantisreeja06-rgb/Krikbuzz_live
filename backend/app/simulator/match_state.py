"""Derive the next simulated delivery position from persisted legal balls."""

from collections.abc import Iterable
from dataclasses import dataclass
from random import Random

from app.models.ball import Ball
from app.models.match import Match

WICKETS_TO_COMPLETE_INNINGS = 10


@dataclass(frozen=True)
class MatchState:
    innings: int = 1
    over_number: int = 1
    ball_number: int = 1
    legal_balls: int = 0

    @classmethod
    def from_balls(cls, balls: Iterable[Ball]) -> "MatchState":
        rows = list(balls)
        innings = max((ball.innings for ball in rows), default=1)
        legal_balls = sum(
            ball.is_legal for ball in rows if ball.innings == innings
        )
        return cls(
            innings=innings,
            over_number=legal_balls // 6 + 1,
            ball_number=legal_balls % 6 + 1,
            legal_balls=legal_balls,
        )


def innings_is_complete(balls: Iterable[Ball]) -> bool:
    return sum(ball.wickets for ball in balls) >= WICKETS_TO_COMPLETE_INNINGS


def make_demo_delivery(sequence: int, state: MatchState, rng: Random) -> Ball:
    delivery_type = rng.choices(
        ["normal", "wide", "no_ball", "bye", "leg_bye"],
        weights=[87, 5, 4, 2, 2],
        k=1,
    )[0]
    runs_off_bat = 0
    extras = 0
    wickets = 0
    is_legal = delivery_type not in {"wide", "no_ball"}

    if delivery_type == "wide":
        extras = rng.choices([1, 2, 3], weights=[8, 1, 1], k=1)[0]
    elif delivery_type == "no_ball":
        extras = 1
        runs_off_bat = rng.choices([0, 1, 2, 4, 6], weights=[50, 25, 10, 12, 3], k=1)[0]
    elif delivery_type in {"bye", "leg_bye"}:
        extras = rng.choice([1, 2, 3])
    else:
        runs_off_bat = rng.choices(
            [0, 1, 2, 3, 4, 6],
            weights=[40, 25, 10, 2, 18, 5],
            k=1,
        )[0]
        wickets = 1 if rng.random() < 0.025 else 0

    return Ball(
        match_id="demo",
        sequence=sequence,
        innings=state.innings,
        over_number=state.over_number,
        ball_number=state.ball_number,
        batter="Batter",
        bowler="Bowler",
        runs_off_bat=runs_off_bat,
        extras=extras,
        wickets=wickets,
        delivery_type=delivery_type,
        is_legal=is_legal,
    )
