"""Exécution contrôlée de Semgrep pour l'analyse de sécurité."""

from __future__ import annotations

import json
import logging
import subprocess
from collections.abc import Mapping
from pathlib import Path
from tempfile import TemporaryDirectory

from src.analyzers.security.models import SecurityRules

logger = logging.getLogger(__name__)


class SemgrepError(RuntimeError):
    """Erreur empêchant l'exécution ou l'exploitation de Semgrep."""


class SemgrepRunner:
    """Exécute Semgrep sur des sources fournies sans lancer leur code."""

    CONFIGS = ("p/security-audit", "p/secrets")

    def __init__(self, rules: SecurityRules | None = None) -> None:
        self.rules = rules or SecurityRules()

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

            configs = []
            if self.rules.include_sast:
                configs.append("p/security-audit")
            if self.rules.include_secrets:
                configs.append("p/secrets")

            if not configs:
                return {"results": [], "errors": [], "paths": {"scanned": []}}

            command = [
                "semgrep",
                "scan",
                "--json",
                "--quiet",
                "--metrics=off",
            ]

            for config in configs:
                command.extend(["--config", config])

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
                raise SemgrepError(
                    f"Échec Semgrep (code {completed.returncode}) : {completed.stderr[-2000:]}"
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
