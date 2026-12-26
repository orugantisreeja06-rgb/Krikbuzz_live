from typing import Literal

from pydantic import BaseModel, Field

PredictionBucket = Literal["0-5", "6-10", "11+"]


class PredictionRequest(BaseModel):
    innings: int = Field(ge=1)
    over: int = Field(ge=1)
    bucket: PredictionBucket


class PredictionResponse(BaseModel):
    id: int
    match_id: str
    innings: int
    over: int
    bucket: PredictionBucket
    locked: bool
    score: int | None


class LeaderboardEntry(BaseModel):
    user_id: int
    name: str
    points: int
