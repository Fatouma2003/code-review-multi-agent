"""Analyse statique de sécurité et normalisation des résultats Semgrep."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import PurePosixPath

from src.analyzers.security.models import (
    SecurityAnalysisResult,
    SecurityRules,
)
from src.analyzers.security.semgrep_runner import SemgrepRunner
from src.core.matching import make_fingerprint, text_digest
from src.core.redaction import mask_secrets
from src.core.schemas import (
    Confidence,
    Finding,
    RegressionStatus,
    Severity,
    make_finding_id,
)

LANGUAGE_BY_EXTENSION = {
    ".py": "python",
    ".js": "javascript",
    ".jsx": "javascript",
    ".ts": "typescript",
    ".tsx": "tsx",
    ".java": "java",
    ".c": "c",
    ".h": "c",
    ".cpp": "cpp",
    ".cc": "cpp",
    ".cxx": "cpp",
    ".hpp": "cpp",
    ".cs": "csharp",
    ".go": "go",
    ".php": "php",
    ".rb": "ruby",
    ".rs": "rust",
}


DEFAULT_RECOMMENDATION = "Examiner le constat et appliquer une correction adaptée."


def detect_language(file_path: str) -> str | None:
    """Détecte le langage à partir de l'extension du fichier."""
    extension = PurePosixPath(file_path).suffix.lower()
    return LANGUAGE_BY_EXTENSION.get(extension)


def map_severity(value: str | None) -> Severity:
    """Convertit la gravité Semgrep vers le schéma commun."""
    severity = (value or "").upper()

    if severity == "ERROR":
        return Severity.HIGH
    if severity == "WARNING":
        return Severity.MEDIUM
    if severity == "INFO":
        return Severity.LOW

    return Severity.MEDIUM


def map_category(check_id: str, metadata: dict) -> str:
    """Détermine une catégorie de sécurité à partir de la règle."""
    text = " ".join(
        [
            check_id,
            str(metadata.get("category", "")),
            str(metadata.get("cwe", "")),
            str(metadata.get("vulnerability_class", "")),
        ]
    ).lower()

    if any(word in text for word in ("secret", "credential", "password", "token")):
        return "exposed_secret"

    if any(word in text for word in ("deserial", "pickle", "marshal", "dill", "yaml")):
        return "deserialization"

    if any(word in text for word in ("injection", "sql", "command", "shell")):
        return "injection"

    if any(word in text for word in ("crypto", "cryptography", "weak-hash")):
        return "cryptography"

    if any(word in text for word in ("auth", "permission", "access-control")):
        return "authentication"

    if any(word in text for word in ("config", "tls", "ssl", "debug")):
        return "insecure_configuration"

    return "security"


def convert_semgrep_finding(
    item: dict,
    source: str | None = None,
    escalate_secrets: bool = True,
) -> Finding | None:
    """Convertit une alerte Semgrep en constat commun Finding."""

    check_id = item.get("check_id")
    path = item.get("path")
    start = item.get("start") or {}
    end = item.get("end") or {}
    extra = item.get("extra") or {}

    if not isinstance(check_id, str) or not isinstance(path, str):
        return None

    if not isinstance(start, dict):
        return None

    if not isinstance(end, dict):
        end = {}

    if not isinstance(extra, dict):
        extra = {}

    line = start.get("line")

    if not isinstance(line, int) or line < 1:
        return None

    metadata = extra.get("metadata") or {}

    if not isinstance(metadata, dict):
        metadata = {}

    message = extra.get("message")

    if not isinstance(message, str) or not message.strip():
        message = f"Règle de sécurité Semgrep déclenchée : {check_id}"

    # Récupération de la preuve technique.
    evidence = extra.get("lines")

    if (
        not isinstance(evidence, str)
        or not evidence.strip()
        or evidence.strip() == "requires login"
    ):
        evidence = ""

    end_line = end.get("line")

    if not isinstance(end_line, int) or end_line < line:
        end_line = line

    # Si Semgrep ne fournit pas de preuve exploitable,
    # récupérer les lignes directement depuis le code source.
    if not evidence and isinstance(source, str):
        source_lines = source.splitlines()
        evidence = "\n".join(source_lines[line - 1 : end_line])

    evidence = evidence[:2000]

    short_description = metadata.get("shortDescription")

    if not isinstance(short_description, str) or not short_description.strip():
        short_description = check_id.rsplit(".", 1)[-1].replace("-", " ")

    fix = metadata.get("fix")

    recommendation = (
        fix.strip()
        if isinstance(fix, str) and fix.strip() and fix.strip().lower() not in {"false", "none"}
        else DEFAULT_RECOMMENDATION
    )

    category = map_category(check_id, metadata)
    severity = map_severity(extra.get("severity"))
    confidence_level = str(metadata.get("confidence", "")).upper()
    if (
        escalate_secrets
        and category == "exposed_secret"
        and severity == Severity.HIGH
        and confidence_level == "HIGH"
    ):
        severity = Severity.CRITICAL

    # L'empreinte est calculée sur la preuve brute (stabilité BASE/HEAD), puis le contenu
    # exposé est masqué pour ne jamais persister ni transmettre un secret en clair.
    fingerprint = make_fingerprint(f"SEC|{check_id}|{path}", text_digest(evidence))

    return Finding(
        id=make_finding_id(
            "SEC",
            check_id,
            path,
            str(line),
            evidence,
        ),
        agent="Reviewer-Sécurité",
        language=detect_language(path),
        file=path.replace("\\", "/"),
        line=line,
        end_line=end_line,
        category=category,
        severity=severity,
        title=short_description[:200],
        description=mask_secrets(message)[:2000],
        evidence=mask_secrets(evidence),
        tool="Semgrep",
        status=RegressionStatus.UNKNOWN,
        recommendation=mask_secrets(recommendation)[:1000],
        confidence=Confidence.CONFIRMED,
        # Empreinte indépendante de la ligne : règle + fichier + contenu normalisé du code visé.
        fingerprint=fingerprint,
    )


class SecurityAnalyzer:
    """Orchestre l'analyse de sécurité déterministe avec Semgrep."""

    def __init__(
        self,
        rules: SecurityRules | None = None,
        runner: SemgrepRunner | None = None,
    ):
        self.rules = rules or SecurityRules()
        self.runner = runner or SemgrepRunner(self.rules)

    def analyze(
        self,
        files: Mapping[str, str],
    ) -> SecurityAnalysisResult:
        """Analyse les fichiers et retourne des constats normalisés."""

        report = self.runner.run(files)

        findings: list[Finding] = []

        for item in report.get("results", []):
            if not isinstance(item, dict):
                continue

            file_path = item.get("path", "")
            source = files.get(file_path)

            finding = convert_semgrep_finding(
                item,
                source=source,
                escalate_secrets=self.rules.escalate_secrets_to_critical,
            )

            if finding is not None:
                findings.append(finding)

        # Semgrep peut retourner deux fois la même alerte (packs qui se recouvrent).
        unique: dict[str, Finding] = {}
        for finding in findings:
            unique.setdefault(finding.id, finding)
        findings = list(unique.values())

        truncated = max(0, len(findings) - self.rules.max_findings)
        findings = findings[: self.rules.max_findings]

        languages = sorted(
            {language for path in files if (language := detect_language(path)) is not None}
        )

        unsupported = sorted(
            {
                PurePosixPath(path).suffix.lower() or "(sans extension)"
                for path in files
                if detect_language(path) is None
            }
        )

        scanned = (report.get("paths") or {}).get("scanned", [])

        files_analyzed = len(scanned) if isinstance(scanned, list) else 0

        errors = report.get("errors", [])

        analysis_errors = [
            str(error.get("message", error)) if isinstance(error, dict) else str(error)
            for error in errors
        ]

        executed_rules = self.rules.configured_rules()
        if truncated:
            analysis_errors.append(
                f"{truncated} constat(s) de sécurité supplémentaire(s) ignoré(s) : "
                f"limite max_findings={self.rules.max_findings} atteinte."
            )

        return SecurityAnalysisResult(
            findings=findings,
            files_analyzed=files_analyzed,
            languages_analyzed=languages,
            unsupported_languages=unsupported,
            analysis_errors=analysis_errors,
            rules_executed=executed_rules,
            summary=(
                f"{len(findings)} constat(s) de sécurité détecté(s) "
                f"dans {files_analyzed} fichier(s) analysé(s)."
            ),
        )
