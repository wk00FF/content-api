from __future__ import annotations

from typing import Any

from slugify import slugify
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession


async def generate_unique_slug(
    db: AsyncSession,
    model: Any,
    source_text: str,
    exclude_id: int | None = None,
) -> str:
    """Генерирует уникальный slug для указанной модели.

    Базовый slug получается через slugify(source_text). Если результат пустой,
    используется "item". При коллизии добавляется суффикс -2, -3, ... до свободного.
    exclude_id позволяет исключить текущую запись при обновлении.
    """
    base = slugify(source_text) or "item"
    candidate = base
    counter = 1

    while True:
        query = select(model).where(model.slug == candidate)
        if exclude_id is not None:
            query = query.where(model.id != exclude_id)
        result = await db.execute(query)
        existing = result.scalar_one_or_none()
        if existing is None:
            return candidate
        counter += 1
        candidate = f"{base}-{counter}"
