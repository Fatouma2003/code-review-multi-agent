"""Similarité sémantique entre un constat d'agent et un commentaire de référence.

Trois niveaux, interchangeables derrière `SimilarityScorer` :
- `TfidfScorer` (défaut) : cosinus TF-IDF sur tokens normalisés, sans dépendance externe ni coût ;
- `CallableScorer` : n'importe quelle fonction (embeddings locaux, etc.) ;
- `LLMJudgeScorer` : juge LLM, **payant**, jamais activé par défaut.
"""

from __future__ import annotations

import json
import math
import re
import unicodedata
from collections import Counter
from collections.abc import Callable, Iterable
from typing import Protocol

_TOKEN = re.compile(r"[a-z][a-z0-9_]+")
_STOP = frozenset(
    "the a an and or of to in on for with is are be this that it as at by from not can should "
    "would could will you we use used using please maybe also just there here".split()
)


def _fold(text: str) -> str:
    """Minuscules sans accents : « présente » et « presente » donnent le même token."""
    decomposed = unicodedata.normalize("NFKD", text or "")
    return "".join(c for c in decomposed if not unicodedata.combining(c)).lower()


def tokenize(text: str) -> list[str]:
    tokens = []
    for raw in _TOKEN.findall(_fold(text)):
        for part in raw.split("_"):
            if len(part) > 2 and part not in _STOP:
                tokens.append(_stem(part))
    return tokens


def _stem(word: str) -> str:
    for suffix in ("ing", "ed", "es", "s", "ly"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 4:
            return word[: -len(suffix)]
    return word


class SimilarityScorer(Protocol):
    def score(self, predicted: str, reference: str) -> float: ...


class TfidfScorer:
    """Cosinus TF-IDF ; l'IDF est appris sur le corpus de l'évaluation (`fit`)."""

    def __init__(self) -> None:
        self._idf: dict[str, float] = {}
        self._default_idf = 1.0

    def fit(self, texts: Iterable[str]) -> TfidfScorer:
        documents = [set(tokenize(t)) for t in texts]
        n = max(1, len(documents))
        df: Counter[str] = Counter()
        for doc in documents:
            df.update(doc)
        self._idf = {tok: math.log((1 + n) / (1 + count)) + 1.0 for tok, count in df.items()}
        self._default_idf = math.log(1 + n) + 1.0
        return self

    def _vector(self, text: str) -> dict[str, float]:
        counts = Counter(tokenize(text))
        return {t: c * self._idf.get(t, self._default_idf) for t, c in counts.items()}

    def score(self, predicted: str, reference: str) -> float:
        a, b = self._vector(predicted), self._vector(reference)
        if not a or not b:
            return 0.0
        dot = sum(v * b.get(t, 0.0) for t, v in a.items())
        norm = math.sqrt(sum(v * v for v in a.values())) * math.sqrt(sum(v * v for v in b.values()))
        return dot / norm if norm else 0.0


class CallableScorer:
    def __init__(self, function: Callable[[str, str], float]) -> None:
        self._function = function

    def score(self, predicted: str, reference: str) -> float:
        return max(0.0, min(1.0, float(self._function(predicted, reference))))


JUDGE_SYSTEM = (
    "Tu compares deux commentaires de revue de code. Réponds uniquement par un objet JSON "
    '{"same_issue": true|false, "score": nombre entre 0 et 1}. same_issue est vrai seulement si '
    "les deux commentaires signalent LE MÊME problème (pas seulement la même zone de code)."
)


class LLMJudgeScorer:
    """Juge LLM (payant). Chaque appel consomme le budget du LLM fourni ; échec => score 0.0."""

    def __init__(self, llm, max_tokens: int = 200) -> None:
        self.llm = llm
        self.max_tokens = max_tokens
        self.failures = 0

    def score(self, predicted: str, reference: str) -> float:
        prompt = (
            f"COMMENTAIRE A (agent) :\n{predicted[:1200]}\n\n"
            f"COMMENTAIRE B (référence humaine) :\n{reference[:1200]}"
        )
        try:
            if hasattr(self.llm, "ensure_prompt_fits"):
                self.llm.ensure_prompt_fits(JUDGE_SYSTEM, prompt)
            raw = self.llm.complete(system=JUDGE_SYSTEM, prompt=prompt, max_tokens=self.max_tokens)
            data = json.loads(raw[raw.find("{") : raw.rfind("}") + 1])
            score = float(data.get("score", 0.0))
            return score if data.get("same_issue") else min(score, 0.2)
        except Exception:  # noqa: BLE001 - un juge défaillant ne doit pas faire échouer l'évaluation
            self.failures += 1
            return 0.0
