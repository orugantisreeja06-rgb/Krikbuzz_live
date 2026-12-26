"""SQLAlchemy declarative base. Models will subclass Base."""

from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass
