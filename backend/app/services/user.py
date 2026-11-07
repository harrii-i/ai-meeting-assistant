"""User profile management (the authenticated user's own account)."""

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import User
from app.schemas.user import UserUpdate


class UserService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def update_profile(self, user: User, data: UserUpdate) -> User:
        # Only whitelisted profile fields reach here: UserUpdate rejects anything else.
        changes = data.model_dump(exclude_unset=True)
        if "full_name" in changes:
            user.full_name = changes["full_name"]
        if changes:
            await self.session.commit()
        return user
