from pydantic import BaseModel


class CommentaryResponse(BaseModel):
    sequence: int
    commentary: str
