from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base, Identified, Record, Recorded, choices, reference


class Credential(Base):
    __tablename__ = "credentials"

    user_id: Mapped[UUID] = reference("users.id", primary_key=True, index=False)
    password_hash: Mapped[str]


class StaffSession(Base):
    __tablename__ = "staff_sessions"

    token_digest: Mapped[str] = mapped_column(primary_key=True)
    csrf_token: Mapped[str]
    user_id: Mapped[UUID] = reference("users.id")
    organisation_id: Mapped[UUID | None] = reference("organisations.id")
    expires_at: Mapped[datetime] = mapped_column(index=True)


class PrivateUpload(Identified, Record, Recorded, Base):
    __tablename__ = "private_uploads"

    user_id: Mapped[UUID | None] = reference("users.id")
    organisation_id: Mapped[UUID | None] = reference("organisations.id")
    purpose: Mapped[str]
    storage_key: Mapped[str] = mapped_column(unique=True)
    media_type: Mapped[str]
    size_bytes: Mapped[int]
    __table_args__ = (
        choices("purpose", "hospital", "laboratory", "purchase", "supplier_support", "complaint"),
        CheckConstraint("size_bytes > 0", name="positive_size"),
    )
