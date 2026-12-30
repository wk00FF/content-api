import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.article import Article
from app.models.category import Category
from app.models.user import User


@pytest.mark.asyncio
async def test_delete_category_keeps_articles_sets_category_id_null(
    test_session: AsyncSession,
) -> None:
    """Удаление категории должно сохранять статьи, обнуляя category_id."""
    category = Category(name="Tech", slug="tech")
    test_session.add(category)
    await test_session.flush()

    user = User(
        email="author@example.com",
        name="Author",
        hashed_password="hashed",
        is_active=True,
        is_superuser=False,
    )
    test_session.add(user)
    await test_session.flush()

    article = Article(
        title="Article about tech",
        slug="article-about-tech",
        content="content",
        category_id=category.id,
        user_id=user.id,
    )
    test_session.add(article)
    await test_session.commit()

    # Удаляем категорию через ORM db.delete()
    await test_session.delete(category)
    await test_session.commit()

    # Инвалидируем кэш сессии, чтобы читать актуальное состояние из БД
    await test_session.refresh(article)

    # Статья должна остаться в БД
    assert article is not None
    assert article.category_id is None
    assert article.user_id == user.id


@pytest.mark.asyncio
async def test_delete_user_keeps_articles_sets_user_id_null(
    test_session: AsyncSession,
) -> None:
    """Удаление пользователя должно сохранять статьи, обнуляя user_id."""
    category = Category(name="Tech", slug="tech")
    test_session.add(category)
    await test_session.flush()

    user = User(
        email="author@example.com",
        name="Author",
        hashed_password="hashed",
        is_active=True,
        is_superuser=False,
    )
    test_session.add(user)
    await test_session.flush()

    article = Article(
        title="Article by author",
        slug="article-by-author",
        content="content",
        category_id=category.id,
        user_id=user.id,
    )
    test_session.add(article)
    await test_session.commit()

    # Удаляем пользователя через ORM db.delete()
    await test_session.delete(user)
    await test_session.commit()

    # Инвалидируем кэш сессии, чтобы читать актуальное состояние из БД
    await test_session.refresh(article)

    # Статья должна остаться в БД
    assert article is not None
    assert article.user_id is None
    assert article.category_id == category.id
