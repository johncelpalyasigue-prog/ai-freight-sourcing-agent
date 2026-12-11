from collections.abc import AsyncGenerator
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase
from app.config import env_settings


class Base(DeclarativeBase):
    pass


engine = create_async_engine(
    env_settings.database_url,
    echo=False,
    future=True,
)

AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with AsyncSessionLocal() as session:
        yield session


async def init_db() -> None:
    from sqlalchemy import text
    from app import models  # noqa: F401
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        # Lightweight SQLite schema migration for new columns on existing DBs
        if env_settings.database_url.startswith("sqlite"):
            res = await conn.execute(text("PRAGMA table_info(forwarders)"))
            existing_cols = {row[1] for row in res.fetchall()}
            migrations = [
                ("google_rating", "ALTER TABLE forwarders ADD COLUMN google_rating REAL"),
                ("google_reviews_count", "ALTER TABLE forwarders ADD COLUMN google_reviews_count INTEGER"),
                ("maps_address", "ALTER TABLE forwarders ADD COLUMN maps_address TEXT"),
                ("fb_page_id", "ALTER TABLE forwarders ADD COLUMN fb_page_id VARCHAR(64)"),
                ("fb_thread_id", "ALTER TABLE forwarders ADD COLUMN fb_thread_id VARCHAR(64)"),
                ("service_modes", "ALTER TABLE forwarders ADD COLUMN service_modes VARCHAR(64)"),
                ("fb_verified_freight", "ALTER TABLE forwarders ADD COLUMN fb_verified_freight BOOLEAN"),
                ("nudge_count", "ALTER TABLE forwarders ADD COLUMN nudge_count INTEGER DEFAULT 0"),
            ]
            for col_name, ddl in migrations:
                if col_name not in existing_cols:
                    await conn.execute(text(ddl))

            q_res = await conn.execute(text("PRAGMA table_info(quotes)"))
            q_cols = {row[1] for row in q_res.fetchall()}
            q_migrations = [
                ("fcl_20ft_rate", "ALTER TABLE quotes ADD COLUMN fcl_20ft_rate VARCHAR(150)"),
                ("fcl_40ft_rate", "ALTER TABLE quotes ADD COLUMN fcl_40ft_rate VARCHAR(150)"),
                ("fcl_40hq_rate", "ALTER TABLE quotes ADD COLUMN fcl_40hq_rate VARCHAR(150)"),
                ("fcl_demurrage_free_days", "ALTER TABLE quotes ADD COLUMN fcl_demurrage_free_days VARCHAR(100)"),
                ("fcl_notes", "ALTER TABLE quotes ADD COLUMN fcl_notes TEXT"),
            ]
            for col_name, ddl in q_migrations:
                if col_name not in q_cols:
                    await conn.execute(text(ddl))

            s_res = await conn.execute(text("PRAGMA table_info(app_settings)"))
            s_cols = {row[1] for row in s_res.fetchall()}
            s_migrations = [
                ("fb_enabled", "ALTER TABLE app_settings ADD COLUMN fb_enabled BOOLEAN DEFAULT 1"),
                ("alibaba_enabled", "ALTER TABLE app_settings ADD COLUMN alibaba_enabled BOOLEAN DEFAULT 1"),
            ]
            for col_name, ddl in s_migrations:
                if col_name not in s_cols:
                    await conn.execute(text(ddl))
