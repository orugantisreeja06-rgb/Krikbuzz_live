from typing import Literal

from pydantic import BaseModel, model_validator


class InningsSummaryResponse(BaseModel):
    match_id: str
    innings: int
    status: Literal["generating", "available", "unavailable", "error"]
    highlights: list[str] | None

    @model_validator(mode="after")
    def validate_highlights(self) -> "InningsSummaryResponse":
        if self.status == "available":
            if self.highlights is None or len(self.highlights) != 3:
                raise ValueError("An available innings summary needs three highlights.")
        elif self.highlights is not None:
            raise ValueError("Only available summaries may contain highlights.")
        return self
