from collections.abc import AsyncGenerator
from datetime import datetime
from pathlib import Path
import sqlite3
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase
from app.config import DATA_DIR, env_settings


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
                ("viber_number", "ALTER TABLE forwarders ADD COLUMN viber_number VARCHAR(100)"),
                ("fb_outreach_status", "ALTER TABLE forwarders ADD COLUMN fb_outreach_status VARCHAR(40)"),
                ("fb_outreach_reason", "ALTER TABLE forwarders ADD COLUMN fb_outreach_reason TEXT"),
                ("fb_outreach_checked_at", "ALTER TABLE forwarders ADD COLUMN fb_outreach_checked_at DATETIME"),
                ("wa_status", "ALTER TABLE forwarders ADD COLUMN wa_status VARCHAR(40)"),
                ("wa_sent_number", "ALTER TABLE forwarders ADD COLUMN wa_sent_number VARCHAR(64)"),
                ("wa_last_checked_at", "ALTER TABLE forwarders ADD COLUMN wa_last_checked_at DATETIME"),
                ("ready_to_chat", "ALTER TABLE forwarders ADD COLUMN ready_to_chat BOOLEAN DEFAULT 0"),
                ("pre_drafted_opener", "ALTER TABLE forwarders ADD COLUMN pre_drafted_opener TEXT"),
                ("pre_vetted_at", "ALTER TABLE forwarders ADD COLUMN pre_vetted_at DATETIME"),
                ("chat_button_verified", "ALTER TABLE forwarders ADD COLUMN chat_button_verified BOOLEAN"),
                ("attachments_json", "ALTER TABLE forwarders ADD COLUMN attachments_json TEXT DEFAULT '[]'"),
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
                ("one_shot_outreach_only", "ALTER TABLE app_settings ADD COLUMN one_shot_outreach_only BOOLEAN DEFAULT 1"),
                ("inbox_watcher_enabled", "ALTER TABLE app_settings ADD COLUMN inbox_watcher_enabled BOOLEAN DEFAULT 0"),
                ("active_hours_start", "ALTER TABLE app_settings ADD COLUMN active_hours_start INTEGER DEFAULT 9"),
                ("active_hours_end", "ALTER TABLE app_settings ADD COLUMN active_hours_end INTEGER DEFAULT 20"),
                ("wa_outreach_enabled", "ALTER TABLE app_settings ADD COLUMN wa_outreach_enabled BOOLEAN DEFAULT 0"),
                ("wa_daily_limit", "ALTER TABLE app_settings ADD COLUMN wa_daily_limit INTEGER DEFAULT 12"),
                ("wa_min_delay_sec", "ALTER TABLE app_settings ADD COLUMN wa_min_delay_sec INTEGER DEFAULT 90"),
                ("wa_max_delay_sec", "ALTER TABLE app_settings ADD COLUMN wa_max_delay_sec INTEGER DEFAULT 180"),
                ("twocaptcha_api_key", "ALTER TABLE app_settings ADD COLUMN twocaptcha_api_key VARCHAR(200) DEFAULT ''"),
                ("twocaptcha_enabled", "ALTER TABLE app_settings ADD COLUMN twocaptcha_enabled BOOLEAN DEFAULT 1"),
            ]
            for col_name, ddl in s_migrations:
                if col_name not in s_cols:
                    await conn.execute(text(ddl))


def backup_sqlite_daily(db_path: Path | None = None, retain_days: int = 7) -> Path | None:
    """
    Creates a safe online SQLite backup once per calendar day under data/backups/
    and prunes backups older than retain_days. Zero disruption to active connections.
    """
    src = db_path or (DATA_DIR / "freight_agent.db")
    if not src.exists():
        return None
    backups_dir = src.parent / "backups"
    backups_dir.mkdir(parents=True, exist_ok=True)
    today = datetime.now().strftime("%Y-%m-%d")
    dest = backups_dir / f"{src.stem}_{today}.db"
    if not dest.exists():
        tmp = dest.with_suffix(".tmp")
        src_conn = None
        dst_conn = None
        try:
            src_conn = sqlite3.connect(str(src), timeout=10.0)
            dst_conn = sqlite3.connect(str(tmp))
            src_conn.backup(dst_conn)
        except Exception:
            tmp.unlink(missing_ok=True)
            return None
        finally:
            if dst_conn is not None:
                dst_conn.close()
            if src_conn is not None:
                src_conn.close()
        tmp.replace(dest)

    # Prune old backups beyond retain_days (keep newest retain_days files)
    existing = sorted(backups_dir.glob(f"{src.stem}_*.db"), key=lambda p: p.name, reverse=True)
    for stale in existing[max(1, int(retain_days)) :]:
        try:
            stale.unlink(missing_ok=True)
        except Exception:
            pass
    return dest
