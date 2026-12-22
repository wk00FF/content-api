import pytest

from app.models.category import Category
from app.utils.slug import generate_unique_slug


@pytest.mark.asyncio
async def test_generate_unique_slug_basic(test_session):
    slug = await generate_unique_slug(test_session, Category, "Tech")
    assert slug == "tech"


@pytest.mark.asyncio
async def test_generate_unique_slug_collision(test_session):
    cat1 = Category(name="Tech", slug="tech")
    test_session.add(cat1)
    await test_session.commit()

    slug = await generate_unique_slug(test_session, Category, "Tech")
    assert slug == "tech-2"


@pytest.mark.asyncio
async def test_generate_unique_slug_three_collisions(test_session):
    cat1 = Category(name="Tech", slug="tech")
    cat2 = Category(name="Tech Two", slug="tech-2")
    test_session.add_all([cat1, cat2])
    await test_session.commit()

    slug = await generate_unique_slug(test_session, Category, "Tech")
    assert slug == "tech-3"


@pytest.mark.asyncio
async def test_generate_unique_slug_exclude_id(test_session):
    cat1 = Category(name="Tech", slug="tech")
    test_session.add(cat1)
    await test_session.commit()

    # exclude_id=cat1.id should allow "tech" even though it exists
    slug = await generate_unique_slug(test_session, Category, "Tech", exclude_id=cat1.id)
    assert slug == "tech"


@pytest.mark.asyncio
async def test_generate_unique_slug_empty_source(test_session):
    slug = await generate_unique_slug(test_session, Category, "")
    assert slug == "item"
