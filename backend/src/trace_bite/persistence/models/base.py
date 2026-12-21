from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint, DateTime, ForeignKey, MetaData, Text, func, false,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention={
        "pk": "pk_%(table_name)s",
        "fk": "fk_%(table_name)s_%(column_0_N_name)s_%(referred_table_name)s",
        "uq": "uq_%(table_name)s_%(column_0_N_name)s",
        "ix": "ix_%(table_name)s_%(column_0_name)s",
        "ck": "ck_%(table_name)s_%(constraint_name)s",
    })
    type_annotation_map = {str: Text, datetime: DateTime(timezone=True)}


class Identified:
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)


class Record:
    is_synthetic: Mapped[bool] = mapped_column(server_default=false())


class Recorded:
    recorded_at: Mapped[datetime] = mapped_column(server_default=func.now())


class Effective(Recorded):
    effective_from: Mapped[datetime]
    effective_to: Mapped[datetime | None]


def reference(target: str, *, primary_key: bool = False, index: bool = True):
    return mapped_column(
        ForeignKey(target, ondelete="RESTRICT"), primary_key=primary_key, index=index
    )


def choices(column: str, *values: str) -> CheckConstraint:
    options = ", ".join(f"'{value}'" for value in values)
    return CheckConstraint(f"{column} IN ({options})", name=f"{column}_allowed")


def effective_bounds() -> CheckConstraint:
    return CheckConstraint(
        "effective_to IS NULL OR effective_from < effective_to", name="effective_bounds"
    )


def approximate_bounds(start: str, end: str) -> CheckConstraint:
    return CheckConstraint(
        f"(precision IN ('unknown', 'missing') AND {start} IS NULL AND {end} IS NULL) OR "
        f"(precision = 'instant' AND {start} IS NOT NULL AND {end} IS NOT NULL AND {start} = {end}) OR "
        f"(precision IN ('hour', 'day', 'range') AND {start} IS NOT NULL AND "
        f"{end} IS NOT NULL AND {start} < {end})",
        name="approximate_bounds",
    )
