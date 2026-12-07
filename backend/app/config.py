from pathlib import Path
from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


ROOT_DIR = Path(__file__).resolve().parents[2]
DATA_DIR = ROOT_DIR / "data"
ATTACHMENTS_DIR = DATA_DIR / "attachments"
DATA_DIR.mkdir(parents=True, exist_ok=True)
ATTACHMENTS_DIR.mkdir(parents=True, exist_ok=True)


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

    dry_run_mode: bool = True
    automation_paused: bool = False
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
