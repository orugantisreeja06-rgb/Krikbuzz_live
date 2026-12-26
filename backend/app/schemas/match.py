from pydantic import BaseModel


class ScoreResponse(BaseModel):
    innings: int
    runs: int
    wickets: int
    legal_balls: int
    overs: str
    run_rate: float


class MatchResponse(BaseModel):
    id: str
    home_team: str
    away_team: str
    status: str
    score: ScoreResponse
