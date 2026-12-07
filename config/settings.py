
"""Configuration centralisée, chargée depuis les variables d'environnement / .env."""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    github_token: str = ""

    # Fournisseur LLM
    llm_provider: str = "gemini"
    llm_model: str = ""
    google_api_key: str = ""
    openai_api_key: str = ""

    # Limites des appels LLM
    llm_max_calls_per_analysis: int = 20
    llm_max_context_chars: int = 12000

    # Délais et limites d'analyse
    analysis_timeout_seconds: int = 300
    tool_timeout_seconds: int = 120
    max_repo_size_mb: int = 200
    max_file_size_kb: int = 500

    # Chemins et logs
    workspace_dir: str = "workspaces"
    reports_dir: str = "reports"
    log_level: str = "INFO"
