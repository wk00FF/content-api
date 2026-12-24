from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.user import User
from app.security import hash_password


async def create_admin_if_not_exists(db: AsyncSession) -> None:
    if settings.admin_email is None or settings.admin_password is None:
        return

    result = await db.execute(select(User).where(User.email == settings.admin_email))
    if result.scalar_one_or_none() is not None:
        return

    admin = User(
        email=settings.admin_email,
        name="Admin",
        hashed_password=hash_password(settings.admin_password),
        is_active=True,
        is_superuser=True,
    )
    db.add(admin)
    await db.commit()
    await db.refresh(admin)