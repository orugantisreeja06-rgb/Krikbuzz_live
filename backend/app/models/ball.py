from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class Ball(Base):
    __tablename__ = "balls"
    __table_args__ = (
        UniqueConstraint("match_id", "sequence", name="uq_balls_match_sequence"),
        CheckConstraint("sequence > 0", name="ck_balls_sequence_positive"),
        CheckConstraint("innings > 0", name="ck_balls_innings_positive"),
        CheckConstraint("over_number > 0", name="ck_balls_over_positive"),
        CheckConstraint("ball_number BETWEEN 1 AND 6", name="ck_balls_number_range"),
        CheckConstraint("runs_off_bat >= 0", name="ck_balls_batter_runs_nonnegative"),
        CheckConstraint("extras >= 0", name="ck_balls_extras_nonnegative"),
        CheckConstraint("wickets >= 0", name="ck_balls_wickets_nonnegative"),
        CheckConstraint(
            "delivery_type IN ('normal', 'wide', 'no_ball', 'bye', 'leg_bye')",
            name="ck_balls_delivery_type",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    match_id: Mapped[str] = mapped_column(
        ForeignKey("matches.id", ondelete="CASCADE"), index=True
    )
    sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    innings: Mapped[int] = mapped_column(Integer, nullable=False)
    over_number: Mapped[int] = mapped_column(Integer, nullable=False)
    ball_number: Mapped[int] = mapped_column(Integer, nullable=False)
    batter: Mapped[str] = mapped_column(String(100), nullable=False)
    bowler: Mapped[str] = mapped_column(String(100), nullable=False)
    runs_off_bat: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    extras: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    wickets: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    delivery_type: Mapped[str] = mapped_column(
        String(16), nullable=False, default="normal", server_default="normal"
    )
    is_legal: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true"
    )
    commentary: Mapped[str | None] = mapped_column(String(1000))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    @property
    def total_runs(self) -> int:
        return self.runs_off_bat + self.extras
