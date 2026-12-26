import uuid
from collections.abc import Collection, Sequence
from typing import Any

from sqlalchemy import Select, delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import ActionItem, Meeting, MeetingSummary, Speaker
from app.models.enums import MeetingStatus
from app.schemas.meeting import MeetingListParams, MeetingSortField, SortOrder

SUMMARY_PREVIEW_CHARS = 280


def _escape_like(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


class MeetingRepository:
    """All queries are scoped to an owner: there is deliberately no unscoped ``get``."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def add(self, meeting: Meeting) -> Meeting:
        self.session.add(meeting)
        await self.session.flush()
        return meeting

    async def get_for_user(
        self, meeting_id: uuid.UUID, user_id: uuid.UUID, *, for_update: bool = False
    ) -> Meeting | None:
        stmt = select(Meeting).where(Meeting.id == meeting_id, Meeting.user_id == user_id)
        if for_update:
            stmt = stmt.with_for_update()
        return (await self.session.execute(stmt)).scalar_one_or_none()

    def _filtered(self, user_id: uuid.UUID, params: MeetingListParams) -> Select[tuple[Meeting]]:
        stmt = select(Meeting).where(Meeting.user_id == user_id)
        if params.search:
            pattern = f"%{_escape_like(params.search)}%"
            stmt = stmt.where(
                or_(Meeting.title.ilike(pattern, escape="\\"), Meeting.description.ilike(pattern, escape="\\"))
            )
        if params.status:
            stmt = stmt.where(Meeting.status.in_(params.status))
        return stmt

    async def list_for_user(
        self, user_id: uuid.UUID, params: MeetingListParams
    ) -> tuple[Sequence[tuple[Meeting, int, int, str | None]], int]:
        base = self._filtered(user_id, params)
        total = await self.session.scalar(select(func.count()).select_from(base.order_by(None).subquery())) or 0

        speaker_count = (
            select(func.count(Speaker.id)).where(Speaker.meeting_id == Meeting.id).correlate(Meeting).scalar_subquery()
        )
        action_item_count = (
            select(func.count(ActionItem.id))
            .where(ActionItem.meeting_id == Meeting.id)
            .correlate(Meeting)
            .scalar_subquery()
        )
        preview = func.left(MeetingSummary.executive_summary, SUMMARY_PREVIEW_CHARS)

        column: Any = {
            MeetingSortField.CREATED_AT: Meeting.created_at,
            MeetingSortField.UPDATED_AT: Meeting.updated_at,
            MeetingSortField.TITLE: func.lower(Meeting.title),
        }[params.sort_by]
        # Meeting.id is a deterministic tie-breaker so pages never overlap or skip rows.
        if params.sort_order is SortOrder.ASC:
            order = (column.asc(), Meeting.id.asc())
        else:
            order = (column.desc(), Meeting.id.desc())

        stmt = (
            base.add_columns(speaker_count, action_item_count, preview)
            .outerjoin(MeetingSummary, MeetingSummary.meeting_id == Meeting.id)
            .order_by(*order)
            .offset(params.offset)
            .limit(params.page_size)
        )
        rows = (await self.session.execute(stmt)).tuples().all()
        return rows, total

    async def stats_for_user(
        self, user_id: uuid.UUID, in_progress: Collection[MeetingStatus]
    ) -> tuple[int, int, int, int, float]:
        """(total, completed, in_progress, failed, total_duration_seconds) in a single scan."""
        stmt = select(
            func.count(),
            func.count().filter(Meeting.status == MeetingStatus.COMPLETED),
            func.count().filter(Meeting.status.in_(in_progress)),
            func.count().filter(Meeting.status == MeetingStatus.FAILED),
            func.coalesce(func.sum(Meeting.duration), 0.0),
        ).where(Meeting.user_id == user_id)
        total, completed, active, failed, duration = (await self.session.execute(stmt)).one()
        return total, completed, active, failed, float(duration)

    async def delete(self, meeting: Meeting) -> None:
        # Child rows go via ON DELETE CASCADE in the database.
        await self.session.execute(delete(Meeting).where(Meeting.id == meeting.id))
