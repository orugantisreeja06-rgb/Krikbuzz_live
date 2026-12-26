"""Runs, wickets, legal overs, and run rate derived from deliveries."""

from app.models.ball import Ball
from app.services.score_service import calculate_score


def _ball(
    sequence: int,
    *,
    innings: int = 1,
    runs: int = 0,
    extras: int = 0,
    wickets: int = 0,
    is_legal: bool = True,
) -> Ball:
    return Ball(
        match_id="demo",
        sequence=sequence,
        innings=innings,
        over_number=1,
        ball_number=1,
        batter="Batter",
        bowler="Bowler",
        runs_off_bat=runs,
        extras=extras,
        wickets=wickets,
        delivery_type="normal" if is_legal else "wide",
        is_legal=is_legal,
    )


def test_score_counts_extras_and_only_legal_deliveries() -> None:
    score = calculate_score(
        [
            _ball(1, runs=4),
            _ball(2, extras=1, is_legal=False),
            _ball(3, runs=2, extras=1, is_legal=False),
            _ball(4, extras=2),
            _ball(5, runs=1, wickets=1),
        ]
    )

    assert score.innings == 1
    assert score.runs == 11
    assert score.wickets == 1
    assert score.legal_balls == 3
    assert score.overs == "0.3"
    assert score.run_rate == 22.0


def test_score_uses_latest_innings_and_formats_completed_overs() -> None:
    score = calculate_score(
        [
            *[_ball(index, runs=1) for index in range(1, 8)],
            _ball(8, innings=2, runs=12),
        ]
    )

    assert score.innings == 2
    assert score.runs == 12
    assert score.overs == "0.1"
    assert score.run_rate == 72.0


def test_empty_innings_has_zero_run_rate() -> None:
    score = calculate_score([])
    assert score.runs == 0
    assert score.overs == "0.0"
    assert score.run_rate == 0.0
