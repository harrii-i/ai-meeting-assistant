import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, ForeignKey, String, true
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, CreatedAtMixin, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.meeting import Meeting


class User(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "users"
    __table_args__ = (CheckConstraint("email = lower(email)", name="email_lowercase"),)

    email: Mapped[str] = mapped_column(String(320), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    full_name: Mapped[str] = mapped_column(String(200))
    # Added: allows disabling an account without deleting its data.
    is_active: Mapped[bool] = mapped_column(default=True, server_default=true())

    # Deletion policy: deleting a user removes their meetings (and, through the
    # meetings, every transcript/summary/chat row) via ON DELETE CASCADE in the
    # database. passive_deletes lets PostgreSQL do it instead of loading rows.
    # Stored files are NOT covered by the cascade — account deletion must go
    # through a service that removes each meeting's storage prefix first.
    # lazy="raise": async code must load relationships explicitly (selectinload).
    meetings: Mapped[list["Meeting"]] = relationship(
        back_populates="user", passive_deletes=True, lazy="raise", order_by="Meeting.created_at"
    )


class RefreshToken(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """Rotating refresh tokens. Only a SHA-256 hash of the token is stored."""

    __tablename__ = "refresh_tokens"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    # Indexed for the periodic purge of expired tokens (auth.purge_expired_refresh_tokens).
    expires_at: Mapped[datetime] = mapped_column(index=True)
    revoked_at: Mapped[datetime | None]
    # Set when this token was rotated; distinguishes a benign concurrent refresh
    # from reuse of a stolen token.
    replaced_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("refresh_tokens.id", ondelete="SET NULL"))
