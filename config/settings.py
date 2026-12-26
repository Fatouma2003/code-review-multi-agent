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

    # Délai d'attente d'un appel Gemini (secondes ; vide = TOOL_TIMEOUT_SECONDS) et nombre de
    # tentatives du client sur erreur 408/5xx. Une valeur basse (ex. 2) fait échouer vite.
    llm_timeout_seconds: int | None = None
    llm_retry_attempts: int = Field(default=5, ge=1, le=10)

    # Niveau de raisonnement Gemini (« low », « medium », « high ») ; « off » pour le désactiver
    # avec les modèles qui ne supportent pas thinking_level.
    llm_thinking_level: str = "low"

    # Si vrai, les constats préexistants (EXISTING) sont aussi envoyés au LLM (coûteux).
    llm_explain_existing: bool = False

    # Si vrai, un échec du LLM sur un agent ne fait pas échouer toute la revue : les résultats
    # déterministes de l'agent sont conservés et la couverture est marquée partielle.
    degrade_on_llm_failure: bool = True

    # Règles de couches de l'analyse des dépendances et règles Semgrep (séparées par des virgules ;
    # vide = règles locales hors ligne config/semgrep/local_rules.yaml ; les packs du registre
    # p/security-audit et p/secrets doivent être demandés explicitement).
    architecture_rules_path: str = "config/architecture_rules.yaml"
    semgrep_configs: str = ""

    # Délais et limites d'analyse
    analysis_timeout_seconds: int = 300
    tool_timeout_seconds: int = 120
    git_timeout_seconds: int = Field(default=600, gt=0)
    git_retry_attempts: int = Field(default=3, ge=1, le=5)
    git_retry_backoff_seconds: float = Field(default=1.0, ge=0)
    # API HTTP GitHub : tentatives (erreurs réseau, 429, 5xx) et base du backoff exponentiel.
    github_retry_attempts: int = Field(default=3, ge=1, le=10)
    github_retry_backoff_seconds: float = Field(default=1.0, ge=0, le=60)
    max_repo_size_mb: int = 200
    max_file_size_kb: int = 500

    # Application web CodeGuard AI (frontend React) et notifications email facultatives.
    # La configuration administrateur est chiffrée hors SQLite ; l'environnement sert de repli.
    app_base_url: str = "http://127.0.0.1:5000"
    cors_allowed_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    smtp_host: str = ""
    smtp_port: int = Field(default=587, ge=1, le=65535)
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_from: str = ""
    smtp_from_name: str = "CodeGuard AI"
    smtp_use_tls: bool = True
    smtp_use_ssl: bool = False
    smtp_timeout_seconds: int = Field(default=15, ge=1, le=120)
    smtp_config_path: str = "data/smtp_config.json"
    smtp_config_key: str = ""
    smtp_key_path: str = ""

    # Authentification, sessions et propriété des analyses (SQLite).
    # Le chemin relatif est résolu depuis le répertoire de travail du processus.
    auth_db_path: str = "data/codeguard.db"
    auth_session_ttl_seconds: int = Field(default=86400, ge=1)
    auth_reset_token_ttl_seconds: int = Field(default=1800, ge=1)
    auth_session_cookie_name: str = "codeguard_session"
    auth_cookie_same_site: str = "Lax"
    auth_cookie_secure: bool = False
    auth_login_max_attempts: int = Field(default=5, ge=1, le=100)
    auth_login_window_seconds: int = Field(default=900, ge=1)

    # Chemins et logs
    workspace_dir: str = "workspaces"
    reports_dir: str = "reports"
    log_level: str = "INFO"

    # Pipeline automatique post-revue : évaluations sur sous-ensembles locaux de référence.
    # Les métriques produites restent indépendantes de la PR soumise.
    dataset_pipeline_enabled: bool = True
    dataset_pipeline_limit: int = Field(default=5, ge=1)
    dataset_pipeline_seed: int = 0
    dataset_pipeline_bootstrap: int = Field(default=300, ge=0)
    dataset_pipeline_timeout_seconds: int = Field(default=600, gt=0)
    dataset_pipeline_agents: str = "technical_debt,security"
    dataset_pipeline_cls_ablations: bool = True
    dataset_eval_dir: str = "workspaces/eval"
    swebench_resolution_dir: str = ""
    swebench_harness_dir: str = ""
    swebench_harness_report: str = ""
