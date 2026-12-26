"""Taxonomie commune entre commentaires de revue humains et constats des agents.

Classer un commentaire de référence permet d'exiger une compatibilité de catégorie lors de
l'appariement : deux commentaires sur la même zone de code ne sont pas équivalents s'ils ne
parlent pas du même type de problème.
"""

from __future__ import annotations

import re

CATEGORIES = (
    "security",
    "complexity",
    "size",
    "duplication",
    "dependency_architecture",
    "error_handling",
    "naming_style",
    "testing",
    "documentation",
    "performance",
    "correctness_logic",
    "other",
)

# Catégories que les agents sont capables d'émettre (analyse statique + Semgrep). Les commentaires
# de référence hors de cet ensemble (logique métier, nommage...) ne sont pas « adressables ».
AGENT_CAPABILITIES = frozenset(
    {"security", "complexity", "size", "duplication", "dependency_architecture"}
)

# Responsabilités par agent : sert à vérifier qu'un constat est bien émis par un agent
# compétent pour sa propre catégorie (jamais pour attribuer une référence à un agent).
AGENT_RESPONSIBILITIES: dict[str, frozenset[str]] = {
    "technical_debt": frozenset({"complexity", "size", "duplication"}),
    "security": frozenset({"security"}),
    "dependency": frozenset({"dependency_architecture"}),
}

# Catégories voisines : un commentaire sur la longueur d'une fonction peut viser sa complexité.
RELATED: dict[str, frozenset[str]] = {
    "complexity": frozenset({"size", "naming_style"}),
    "size": frozenset({"complexity", "duplication"}),
    "duplication": frozenset({"size"}),
    "security": frozenset({"error_handling"}),
    "error_handling": frozenset({"security"}),
}

_RULES: list[tuple[str, re.Pattern[str]]] = [
    (
        "security",
        re.compile(
            r"\b(secur\w*|vulnerab\w*|inject\w*|xss|csrf|sanitiz\w*|escap(?:e|ing)|password|"
            r"credential\w*|secret|token|encrypt\w*|crypto\w*|auth(?:entication|orization)?|"
            r"permission\w*|exploit\w*|untrusted|sql)\b",
            re.I,
        ),
    ),
    (
        "duplication",
        re.compile(
            r"\b(duplicat\w*|copy[- ]?paste\w*|repeated|repetit\w*|dry|same code|extract (?:a |the )?"  # noqa: E501
            r"(?:common|shared)|reuse)\b",
            re.I,
        ),
    ),
    (
        "complexity",
        re.compile(
            r"\b(complex\w*|nested|nesting|cyclomatic|too many (?:branches|conditions|if)|"
            r"simplif\w*|convoluted|hard to (?:read|follow|understand))\b",
            re.I,
        ),
    ),
    (
        "size",
        re.compile(
            r"\b(too (?:long|big|large)|split (?:this|it|the)|break (?:this|it) (?:up|down)|"
            r"god (?:class|object)|extract (?:a |the )?(?:method|function|class)|"
            r"single responsibility|srp|refactor\w*)\b",
            re.I,
        ),
    ),
    (
        "dependency_architecture",
        re.compile(
            r"\b(circular|cycle|dependen\w*|coupl\w*|layer\w*|architectur\w*|module boundar\w*|"
            r"import(?:s|ing)? (?:from|of)|abstraction)\b",
            re.I,
        ),
    ),
    (
        "error_handling",
        re.compile(
            r"\b(exception\w*|error handling|handle (?:the )?error|try/?catch|catch|throw\w*|"
            r"null check|none check|npe|nullpointer|fail(?:ure)?s? (?:silently|gracefully))\b",
            re.I,
        ),
    ),
    (
        "testing",
        re.compile(r"\b(test\w*|unit test|coverage|assert\w*|mock\w*|fixture\w*)\b", re.I),
    ),
    (
        "documentation",
        re.compile(r"\b(comment\w*|docstring\w*|document\w*|javadoc|readme|typo|spelling)\b", re.I),
    ),
    (
        "performance",
        re.compile(
            r"\b(perform\w*|slow|optimi[sz]\w*|efficien\w*|cache|caching|o\(n|memory|leak\w*)\b",
            re.I,
        ),
    ),
    (
        "naming_style",
        re.compile(
            r"\b(nam(?:e|ing)\w*|rename|style|format\w*|indent\w*|whitespace|lint\w*|convention\w*|"
            r"camel ?case|snake_?case|unused (?:import|variable)|readab\w*)\b",
            re.I,
        ),
    ),
    (
        "correctness_logic",
        re.compile(
            r"\b(bug|wrong|incorrect|should (?:be|return|not)|off[- ]by[- ]one|logic\w*|"
            r"race condition|deadlock|edge case|will (?:fail|break|crash)|doesn'?t work)\b",
            re.I,
        ),
    ),
]

# Catégories internes des agents -> taxonomie commune.
_FINDING_MAP = {
    "complexity": "complexity",
    "long_function": "size",
    "large_class": "size",
    "code_duplication": "duplication",
}
_DEPENDENCY_KEYWORDS = (
    "cycle",
    "circular",
    "coupling",
    "layer",
    "forbidden",
    "broken",
    "dependency",
    "import",
    "fan_",
    "orphan",
    "change_impact",
)


def classify_comment(text: str) -> tuple[str, float]:
    """Catégorise un commentaire de revue. Retourne (catégorie, confiance 0..1).

    Règles lexicales volontairement simples et auditables ; la première catégorie qui obtient
    le plus de correspondances l'emporte. Sans correspondance : « other » avec confiance 0.
    """
    best, best_hits = "other", 0
    for category, pattern in _RULES:
        hits = len(pattern.findall(text or ""))
        if hits > best_hits:
            best, best_hits = category, hits
    confidence = 0.0 if best == "other" else min(1.0, 0.4 + 0.2 * best_hits)
    return best, confidence


def map_finding_category(agent: str, raw_category: str) -> str:
    """Catégorie de taxonomie d'un constat d'agent."""
    raw = (raw_category or "").lower()
    if raw in _FINDING_MAP:
        return _FINDING_MAP[raw]
    agent_name = (agent or "").lower()
    if "security" in agent_name:
        return "security"
    if "dependency" in agent_name or any(key in raw for key in _DEPENDENCY_KEYWORDS):
        return "dependency_architecture"
    return "other"


def categories_compatible(reference: str, predicted: str) -> bool | None:
    """True/False si la compatibilité est décidable, None si la référence est « other »."""
    if reference == "other":
        return None
    return reference == predicted or predicted in RELATED.get(reference, frozenset())


def agent_responsibilities(agent: str | None) -> frozenset[str] | None:
    """Catégories autorisées pour un agent, ou None si l'agent est inconnu."""
    key = (agent or "").strip().lower()
    if key in AGENT_RESPONSIBILITIES:
        return AGENT_RESPONSIBILITIES[key]
    if "security" in key or "securite" in key:
        return AGENT_RESPONSIBILITIES["security"]
    if "technical_debt" in key or "debt" in key or "dette" in key:
        return AGENT_RESPONSIBILITIES["technical_debt"]
    if "dependency" in key or "depend" in key:
        return AGENT_RESPONSIBILITIES["dependency"]
    return None


def agent_is_competent(agent: str | None, category: str) -> bool | None:
    """Vérifie la compétence de l'agent pour sa propre catégorie de constat.

    Retourne None si l'agent est inconnu (jamais d'attribution inventée). Ne dit rien sur
    l'agent qui serait responsable d'un commentaire de référence.
    """
    allowed = agent_responsibilities(agent)
    if allowed is None:
        return None
    return category in allowed
