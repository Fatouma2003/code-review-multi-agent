"""Masquage central des secrets avant journalisation, persistance ou appel LLM."""

from __future__ import annotations

import copy
import logging
import re
from typing import Any

MASK = "[REDACTED]"

_SECRET_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    # Clés AWS
    (re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"), MASK),
    # Clés privées PEM
    (
        re.compile(
            r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----",
            re.DOTALL,
        ),
        MASK,
    ),
    # Jetons connus
    (re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"), MASK),
    (re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b"), MASK),
    (re.compile(r"\bAIza[0-9A-Za-z_\-]{35}\b"), MASK),
    (re.compile(r"\bsk-[A-Za-z0-9]{20,}\b"), MASK),
    # En-têtes d'autorisation
    (re.compile(r"(?i)\b(Bearer)\s+[A-Za-z0-9._\-+/=]{12,}"), r"\1 " + MASK),
    # Affectations explicites password=..., secret=..., token=..., api_key=...
    (
        re.compile(
            r"(?i)\b(password|passwd|pwd|secret|token|api[_-]?key|client[_-]?secret|access[_-]?key)"
            r"(\s*[:=]\s*)(['\"]?)([^\s'\",&;]{4,})\3"
        ),
        r"\1\2\3" + MASK + r"\3",
    ),
    # Chaînes à forte entropie (hex/base64 longs mêlant lettres et chiffres)
    (
        re.compile(r"(?<![A-Za-z0-9_\-])[A-Za-z0-9+/=\-]{40,}(?![A-Za-z0-9+/=\-])"),
        MASK,
    ),
]

_HIGH_ENTROPY = _SECRET_PATTERNS[-1][0]


def _looks_random(token: str) -> bool:
    digits = sum(ch.isdigit() for ch in token)
    uppers = sum(ch.isupper() for ch in token)
    lowers = sum(ch.islower() for ch in token)
    # Seuil conservateur : évite de masquer des identifiants ou chemins légitimes.
    return "_" not in token and digits >= 4 and uppers >= 2 and lowers >= 2


def mask_secrets(text: str | None) -> str:
    """Remplace les secrets reconnaissables par ``[REDACTED]``."""
    if not text:
        return "" if text is None else text

    masked = text
    for pattern, replacement in _SECRET_PATTERNS[:-1]:
        masked = pattern.sub(replacement, masked)

    def _replace_random(match: re.Match[str]) -> str:
        token = match.group(0)
        return MASK if _looks_random(token) else token

    return _HIGH_ENTROPY.sub(_replace_random, masked)


def mask_finding_payload(payload: Any) -> Any:
    """Copie profonde d'un constat/rapport avec toutes les chaînes sensibles masquées."""
    if isinstance(payload, str):
        return mask_secrets(payload)
    if isinstance(payload, dict):
        return {key: mask_finding_payload(value) for key, value in payload.items()}
    if isinstance(payload, list):
        return [mask_finding_payload(item) for item in payload]
    if isinstance(payload, tuple):
        return tuple(mask_finding_payload(item) for item in payload)
    return copy.deepcopy(payload)


class RedactingFilter(logging.Filter):
    """Filtre de journalisation : masque secrets et traces d'exception avant émission."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
            masked = mask_secrets(message)
            if masked != message:
                record.msg = masked
                record.args = ()
            if record.exc_info:
                trace = logging.Formatter().formatException(record.exc_info)
                record.exc_text = mask_secrets(trace)
                record.exc_info = None
            elif record.exc_text:
                record.exc_text = mask_secrets(record.exc_text)
        except Exception:  # noqa: BLE001 - un filtre ne doit jamais bloquer une trace
            return True
        return True


def install_redacting_filter(logger: logging.Logger | None = None) -> None:
    """Installe le filtre sur les gestionnaires du logger (racine par défaut)."""
    target = logger or logging.getLogger()
    handlers = list(target.handlers)
    if logger is not None:
        parent = logger
        while parent.parent is not None:
            parent = parent.parent
        handlers.extend(parent.handlers)
    if not handlers:
        # Handler différé (ex. caplog) : le filtre est aussi posé sur le logger lui-même.
        target.addFilter(RedactingFilter())
        return
    for handler in handlers:
        if not any(isinstance(f, RedactingFilter) for f in handler.filters):
            handler.addFilter(RedactingFilter())
