"""Exécution contrôlée de Semgrep pour l'analyse de sécurité."""

from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import sys
from collections.abc import Mapping
from pathlib import Path
from tempfile import TemporaryDirectory

from src.analyzers.security.models import LOCAL_RULES_CONFIG, SecurityRules

logger = logging.getLogger(__name__)


class SemgrepError(RuntimeError):
    """Erreur empêchant l'exécution ou l'exploitation de Semgrep."""


def semgrep_executable() -> str:
    """« semgrep » du PATH ; à défaut, celui du même environnement virtuel que l'interpréteur.

    Permet de lancer `venv/bin/python script.py` sans avoir activé le venv.
    """
    if shutil.which("semgrep"):
        return "semgrep"
    sibling = Path(sys.executable).parent / (
        "semgrep.exe" if sys.platform == "win32" else "semgrep"
    )
    return str(sibling) if sibling.exists() else "semgrep"


def semgrep_available() -> bool:
    """Indique si un exécutable Semgrep est réellement disponible localement."""
    exe = Path(semgrep_executable())
    if exe.is_absolute():
        return exe.exists()
    return shutil.which(str(exe)) is not None


# Variables d'environnement strictement nécessaires au sous-processus Semgrep.
# Les secrets applicatifs (GOOGLE_API_KEY, GITHUB_TOKEN, ...) ne sont jamais transmis.
_ENV_ALLOWLIST = (
    "PATH",
    "PATHEXT",
    "HOME",
    "USERPROFILE",
    "SYSTEMROOT",
    "WINDIR",
    "COMSPEC",
    "TEMP",
    "TMP",
    "LANG",
    "LC_ALL",
    "NO_COLOR",
    "HTTP_PROXY",
    "HTTPS_PROXY",
    "NO_PROXY",
    "http_proxy",
    "https_proxy",
    "no_proxy",
)


def safe_subprocess_env() -> dict[str, str]:
    env = {key: os.environ[key] for key in _ENV_ALLOWLIST if key in os.environ}
    env["SEMGREP_ENABLE_VERSION_CHECK"] = "0"
    env["SEMGREP_SEND_METRICS"] = "off"
    return env


def _resolve_config(config: str) -> str:
    if config == LOCAL_RULES_CONFIG:
        candidate = Path(config)
        if not candidate.is_file():
            fallback = Path(__file__).resolve().parents[3] / config
            if fallback.is_file():
                return str(fallback)
    return config


class SemgrepRunner:
    """Exécute Semgrep sur des sources fournies sans lancer leur code."""

    CONFIGS = ("p/security-audit", "p/secrets")

    def __init__(self, rules: SecurityRules | None = None) -> None:
        self.rules = rules or SecurityRules()

    def configured_rules(self) -> list[str]:
        return self.rules.configured_rules()

    def run(self, files: Mapping[str, str]) -> dict:
        """Analyse les fichiers et retourne le rapport JSON de Semgrep."""

        if not files:
            return {"results": [], "errors": [], "paths": {"scanned": []}}

        with TemporaryDirectory(prefix="security_semgrep_") as temp_dir:
            root = Path(temp_dir).resolve()

            for relative_path, source in files.items():
                destination = (root / relative_path).resolve()

                # Empêche les chemins absolus et les sorties du répertoire temporaire.
                if not destination.is_relative_to(root):
                    raise SemgrepError(f"Chemin de fichier non autorisé : {relative_path}")

                if destination.suffix.lower() in {".exe", ".dll", ".bin"}:
                    continue

                if len(source.encode("utf-8")) > self.rules.max_file_size_kb * 1024:
                    logger.warning("Fichier ignoré (taille excessive) : %s", relative_path)
                    continue

                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_text(source, encoding="utf-8")

            configs = self.configured_rules()

            if not configs:
                return {"results": [], "errors": [], "paths": {"scanned": []}}

            if not semgrep_available():
                raise SemgrepError(
                    "Exécutable Semgrep introuvable : installez l'option [security] "
                    "(pip install semgrep) ou désactivez l'analyse Semgrep."
                )

            command = [
                semgrep_executable(),
                "scan",
                "--json",
                "--quiet",
                "--metrics=off",
            ]

            for config in configs:
                command.extend(["--config", _resolve_config(config)])

            command.append(str(root))

            try:
                completed = subprocess.run(
                    command,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=self.rules.semgrep_timeout_seconds,
                    check=False,
                    shell=False,
                    # Sans réseau, la vérification de version de Semgrep attend un délai
                    # d'expiration à chaque appel (plusieurs minutes mesurées) : désactivée.
                    env=safe_subprocess_env(),
                )
            except subprocess.TimeoutExpired as exc:
                raise SemgrepError(
                    f"Semgrep a dépassé le délai de {self.rules.semgrep_timeout_seconds} secondes"
                ) from exc
            except FileNotFoundError as exc:
                raise SemgrepError("Exécutable Semgrep introuvable dans l'environnement.") from exc
            except OSError as exc:
                raise SemgrepError(f"Impossible de lancer Semgrep : {exc}") from exc

            if not completed.stdout.strip():
                raise SemgrepError(
                    f"Semgrep n'a produit aucun JSON. "
                    f"Code retour : {completed.returncode}. "
                    f"Erreur : {completed.stderr[-2000:]}"
                )

            try:
                report = json.loads(completed.stdout)
            except json.JSONDecodeError as exc:
                raise SemgrepError("Semgrep a retourné un JSON invalide.") from exc

            if not isinstance(report, dict):
                raise SemgrepError("Le rapport Semgrep doit être un objet JSON.")

            if completed.returncode not in (0, 1):
                # Semgrep décrit l'échec (règle introuvable, configuration invalide...) dans le JSON
                # de la sortie standard ; stderr est souvent vide dans ce cas.
                details = "; ".join(
                    str(item.get("message", ""))
                    for item in report.get("errors", [])
                    if isinstance(item, dict) and item.get("message")
                )
                raise SemgrepError(
                    f"Échec Semgrep (code {completed.returncode}) : "
                    f"{(details or completed.stderr)[-2000:]}"
                )

            if not isinstance(report.get("results", []), list):
                raise SemgrepError("Le champ results de Semgrep est invalide.")

            if not isinstance(report.get("errors", []), list):
                raise SemgrepError("Le champ errors de Semgrep est invalide.")

            # Remplacer les chemins temporaires par les chemins relatifs du dépôt.
            for finding in report.get("results", []):
                file_path = finding.get("path")

                if file_path:
                    resolved_path = Path(file_path)
                    if not resolved_path.is_absolute():
                        resolved_path = root / resolved_path

                    try:
                        finding["path"] = resolved_path.resolve().relative_to(root).as_posix()
                    except ValueError:
                        raise SemgrepError(
                            f"Semgrep a retourné un chemin hors du dépôt : {file_path}"
                        ) from None

            # Normaliser également les chemins des fichiers analysés.
            paths = report.get("paths", {})
            if isinstance(paths, dict):
                scanned = paths.get("scanned", [])
                if isinstance(scanned, list):
                    normalized_scanned = []

                    for file_path in scanned:
                        resolved_path = Path(file_path)
                        if not resolved_path.is_absolute():
                            resolved_path = root / resolved_path

                        try:
                            normalized_scanned.append(
                                resolved_path.resolve().relative_to(root).as_posix()
                            )
                        except ValueError:
                            continue

                    paths["scanned"] = normalized_scanned

            return report