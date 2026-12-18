import sys
from pathlib import Path
from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


IS_FROZEN = bool(getattr(sys, "frozen", False))
ROOT_DIR = Path(sys.executable).resolve().parent if IS_FROZEN else Path(__file__).resolve().parents[2]
BUNDLE_DIR = Path(getattr(sys, "_MEIPASS", ROOT_DIR)) if IS_FROZEN else ROOT_DIR
DATA_DIR = ROOT_DIR / "data"
ATTACHMENTS_DIR = DATA_DIR / "attachments"
FRONTEND_DIST = (
    (ROOT_DIR / "frontend" / "dist")
    if (ROOT_DIR / "frontend" / "dist").exists()
    else (BUNDLE_DIR / "frontend" / "dist")
)
DATA_DIR.mkdir(parents=True, exist_ok=True)
ATTACHMENTS_DIR.mkdir(parents=True, exist_ok=True)


def build_worker_cmd(script_filename: str, *args: str) -> list[str]:
    """Returns subprocess command for worker scripts in both source and frozen PyInstaller .exe modes."""
    if IS_FROZEN:
        return [sys.executable, "--worker", Path(script_filename).stem, *args]
    return [sys.executable, str(ROOT_DIR / "scripts" / script_filename), *args]


class EnvSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(ROOT_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    llm_base_url: str = "https://dashscope-intl.aliyuncs.com/compatible-mode/v1"
    llm_api_key: str = ""
    llm_model: str = "qwen3.8-flash"

    smtp_host: str = "smtp.gmail.com"
    smtp_port: int = 587
    smtp_use_tls: bool = True
    imap_host: str = "imap.gmail.com"
    imap_port: int = 993
    email_address: str = ""
    email_password: str = ""
    sender_name: str = "Procurement Team"

    telegram_bot_token: str = ""
    telegram_chat_id: str = ""
    telegram_enabled: bool = False

    search_provider: str = "duckduckgo"
    search_api_key: str = ""

    twocaptcha_api_key: str = ""
    twocaptcha_enabled: bool = True

    dry_run_mode: bool = True
    automation_paused: bool = False
    fb_enabled: bool = True
    alibaba_enabled: bool = True
    one_shot_outreach_only: bool = True
    inbox_watcher_enabled: bool = False
    active_hours_start: int = 9
    active_hours_end: int = 20
    wa_outreach_enabled: bool = False
    wa_daily_limit: int = 12
    wa_min_delay_sec: int = 90
    wa_max_delay_sec: int = 180
    freight_disable_warmup: bool = True
    freight_fb_daily_cap: int = 20
    freight_alibaba_daily_cap: int = 30
    daily_email_limit: int = 20
    max_followups: int = 2
    followup_delay_hours: int = 48
    imap_poll_minutes: int = 5

    database_url: str = f"sqlite+aiosqlite:///{(DATA_DIR / 'freight_agent.db').as_posix()}"

    @field_validator("database_url", mode="before")
    @classmethod
    def _resolve_relative_sqlite(cls, v: str) -> str:
        if isinstance(v, str):
            for prefix in ("sqlite+aiosqlite:///./", "sqlite:///./"):
                if v.startswith(prefix):
                    rel = v[len(prefix) :]
                    return f"{prefix[:-2]}{(ROOT_DIR / rel).as_posix()}"
        return v


env_settings = EnvSettings()
