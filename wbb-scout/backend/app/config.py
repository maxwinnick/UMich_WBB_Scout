import os
from datetime import date
from functools import lru_cache
from pathlib import Path

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Environment variables win over wbb-scout/.env (pydantic-settings precedence), so the plugin's
    userConfig-provided env (SYNERGY_*, ANTHROPIC_API_KEY, WBB_DB_PATH) overrides local dev files."""

    # WBB_ENV_FILE: the per-user settings file the staff launcher keeps outside the app folder (read last, so it wins)
    model_config = SettingsConfigDict(
        env_file=tuple(p for p in (ROOT / ".env", ".env", os.environ.get("WBB_ENV_FILE")) if p), extra="ignore",
        populate_by_name=True)

    synergy_client_id: str = ""
    synergy_client_secret: str = ""
    synergy_auth_url: str = "https://auth.synergysportstech.com/connect/token"
    synergy_scope: str = "api.basketball.external"
    synergy_base_url: str = "https://basketball.synergysportstech.com/external"

    wbb_db_path: str = str(ROOT / "data" / "wbb.duckdb")
    wbb_home_team_id: str = ""   # Synergy team id the app is centred on; blank = Michigan
    wbb_admin: bool = False       # a release copy with WBB_ADMIN=1 shows the admin pages (a git checkout always does)
    wbb_update_repo: str = ""   # owner/repository whose GitHub releases this copy updates from
    wbb_update_token: str = ""    # only for a private repository: a read-only GitHub token

    # AI Assistant (Anthropic). The plugin passes these from userConfig; dev reads them from .env.
    anthropic_api_key: str = ""
    assistant_model: str = "claude-opus-5-5"
    # Or an OpenAI-compatible gateway such as U-M GPT Toolkit. Its key page gives an API key and a base URL; the
    # toolkit's own names (OPENAI_API_KEY / OPENAI_API_BASE) are accepted so its .env lines can be pasted as they are.
    wbb_ai_provider: str = ""  # "anthropic" | "gateway"; empty = gateway when a base URL and key are set
    wbb_ai_base_url: str = Field("", validation_alias=AliasChoices("WBB_AI_BASE_URL", "OPENAI_API_BASE"))
    wbb_ai_api_key: str = Field("", validation_alias=AliasChoices("WBB_AI_API_KEY", "OPENAI_API_KEY"))
    wbb_ai_model: str = ""
    wbb_assistant_allow_writes: bool = False  # let the in-app assistant call tools that change data
    wbb_assistant_web_search: bool = True  # let the assistant search the web when the database has little on a player

    scrape_user_agent: str = "wbb-scout research"
    scrape_delay_seconds: float = 2.0

    @property
    def synergy_configured(self) -> bool:
        return bool(self.synergy_client_id and self.synergy_client_secret)

    @property
    def ai_provider(self) -> str:
        if self.wbb_ai_provider in ("anthropic", "gateway"):
            return self.wbb_ai_provider
        return "gateway" if self.wbb_ai_base_url and self.wbb_ai_api_key else "anthropic"

    @property
    def db_path(self) -> Path:
        p = Path(self.wbb_db_path)
        return p if p.is_absolute() else (ROOT / "backend" / p).resolve()


def current_season(today: date | None = None) -> int:
    """Spring year of the latest season with games: Nov–Dec belong to next spring's season."""
    t = today or date.today()
    return t.year + 1 if t.month >= 11 else t.year


@lru_cache
def get_settings() -> Settings:
    return Settings()
