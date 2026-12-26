from datetime import datetime

from pydantic import BaseModel, ConfigDict


class BallResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    sequence: int
    innings: int
    over_number: int
    ball_number: int
    batter: str
    bowler: str
    runs_off_bat: int
    extras: int
    total_runs: int
    wickets: int
    delivery_type: str
    is_legal: bool
    commentary: str | None
    created_at: datetime
