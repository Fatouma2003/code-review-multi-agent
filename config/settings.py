"""Configuration centralisée, chargée depuis les variables d'environnement / .env."""

from pydantic import Field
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

    # Budget des appels LLM
    llm_max_calls_per_analysis: int = Field(default=20, gt=0)

    # Limites du contexte LLM
    # Ces valeurs sont des limites applicatives configurables.
    # Elles ne représentent pas automatiquement la fenêtre maximale du modèle.
    llm_max_input_tokens: int = Field(default=12000, gt=0)
    llm_max_output_tokens: int = Field(default=6000, gt=0)

    # Limite complémentaire en caractères pour préparer les lots.
    # Le contrôle final est effectué en tokens avant chaque appel Gemini.
    llm_max_context_chars: int = Field(default=12000, gt=3000)

    # Délais et limites d'analyse
    analysis_timeout_seconds: int = 300
    tool_timeout_seconds: int = 120
    git_timeout_seconds: int = Field(default=600, gt=0)
    git_retry_attempts: int = Field(default=3, ge=1, le=5)
    git_retry_backoff_seconds: float = Field(default=1.0, ge=0)
    max_repo_size_mb: int = 200
    max_file_size_kb: int = 500

    # Chemins et logs
    workspace_dir: str = "workspaces"
    reports_dir: str = "reports"
    log_level: str = "INFO"
