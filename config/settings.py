"""Configuration centralisée, chargée depuis les variables d'environnement / .env."""
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    github_token: str = ""

    llm_provider: str = "anthropic"
    llm_model: str = ""
    anthropic_api_key: str = ""
    openai_api_key: str = ""
    google_api_key: str = ""
    llm_max_calls_per_analysis: int = 20
    llm_max_context_chars: int = 12000

    analysis_timeout_seconds: int = 300
    tool_timeout_seconds: int = 120
    max_repo_size_mb: int = 200
    max_file_size_kb: int = 500

    workspace_dir: str = "workspaces"
    reports_dir: str = "reports"
    log_level: str = "INFO"
