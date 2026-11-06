import uuid
from typing import Any

from sqlalchemy import ForeignKey, Index, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, CreatedAtMixin, TimestampMixin, UUIDPrimaryKeyMixin, enum_column_type, json_default
from app.models.enums import ActionItemStatus, ChatRole


class MeetingSummary(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "meeting_summaries"

    meeting_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("meetings.id", ondelete="CASCADE"), unique=True)
    executive_summary: Mapped[str] = mapped_column(Text)
    key_points: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list, server_default=json_default("[]"))
    decisions: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list, server_default=json_default("[]"))
    unresolved_questions: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, default=list, server_default=json_default("[]")
    )
    # Added: provenance of the generated summary.
    llm_provider: Mapped[str | None] = mapped_column(String(64))
    llm_model: Mapped[str | None] = mapped_column(String(128))


class ActionItem(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "action_items"

    meeting_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("meetings.id", ondelete="CASCADE"), index=True)
    description: Mapped[str] = mapped_column(Text)
    assigned_speaker_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("speakers.id", ondelete="SET NULL"), index=True
    )
    # Free text, exactly as stated in the meeting ("by Friday"). Never inferred into a date.
    deadline: Mapped[str | None] = mapped_column(String(255))
    status: Mapped[ActionItemStatus] = mapped_column(
        enum_column_type(ActionItemStatus),
        default=ActionItemStatus.PENDING,
        server_default=ActionItemStatus.PENDING.value,
    )
    source_segment_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("transcript_segments.id", ondelete="SET NULL"), index=True
    )


class ChatMessage(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "chat_messages"
    __table_args__ = (Index("ix_chat_messages_meeting_id_created_at", "meeting_id", "created_at"),)

    meeting_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("meetings.id", ondelete="CASCADE"))
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    role: Mapped[ChatRole] = mapped_column(enum_column_type(ChatRole, length=16))
    content: Mapped[str] = mapped_column(Text)
    citations: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list, server_default=json_default("[]"))
