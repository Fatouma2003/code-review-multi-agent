"""Tests des limites de tokens et du découpage des lots de l'agent."""

import json
import re
from types import SimpleNamespace

import pytest
from src.agents.technical_debt_agent.agent import (
    TechnicalDebtAgent,
    TechnicalDebtAgentError,
)
from src.services.llm_service import BaseLLM


def make_finding(finding_id):
    """Construit un constat simulé compatible avec l'agent."""

    return SimpleNamespace(
        id=finding_id,
        status=SimpleNamespace(value="new"),
        severity=SimpleNamespace(value="medium"),
        category="maintainability",
        title=f"Constat {finding_id}",
        file="src/example.py",
        description=f"Description du constat {finding_id}",
        evidence=f"Preuve du constat {finding_id}",
        recommendation=f"Recommandation pour {finding_id}",
        explanation=None,
    )


class TokenAwareFakeLLM(BaseLLM):
    """LLM simulé avec comptage contrôlé des tokens."""

    def __init__(
        self,
        max_calls=20,
        max_input_tokens=12000,
        max_output_tokens=6000,
        max_context_chars=12000,
    ):
        super().__init__(
            max_calls=max_calls,
            max_input_tokens=max_input_tokens,
            max_output_tokens=max_output_tokens,
            max_context_chars=max_context_chars,
        )

        self.count_calls = []
        self.generated_prompts = []

    def count_tokens(self, system, prompt):
        """Simule un comptage de 1000 tokens fixes + 1000 par constat."""

        self.count_calls.append((system, prompt))

        finding_count = len(re.findall(r'"id"\s*:', prompt))

        return 1000 + finding_count * 1000

    def _complete(self, system, prompt, max_tokens):
        """Génère une réponse JSON valide pour les IDs présents dans le prompt."""

        self.generated_prompts.append(prompt)

        finding_ids = re.findall(
            r'"id"\s*:\s*"([^"]+)"',
            prompt,
        )

        explanations = {
            finding_id: f"Explication simulée pour {finding_id}" for finding_id in finding_ids
        }

        response = {
            "explanations": explanations,
            "overall": "Synthèse globale simulée.",
        }

        return json.dumps(response, ensure_ascii=False)


def make_result(findings):
    """Construit un résultat d'analyse simulé."""

    return SimpleNamespace(
        findings=findings,
        summary="Résumé déterministe simulé.",
    )


def test_agent_counts_complete_prompt_before_generation():
    """L'agent doit compter les tokens avant chaque génération."""

    llm = TokenAwareFakeLLM(max_input_tokens=3000)
    agent = TechnicalDebtAgent(llm)

    result = make_result(
        [
            make_finding("TD-001"),
        ]
    )

    agent._explain(result)

    assert len(llm.count_calls) == 1
    assert len(llm.generated_prompts) == 1
    assert llm.calls == 1

    system, prompt = llm.count_calls[0]

    assert system
    assert "TD-001" in prompt


def test_agent_splits_batch_when_token_limit_is_exceeded():
    """Un lot trop volumineux doit être divisé avant les générations."""

    llm = TokenAwareFakeLLM(
        max_input_tokens=2500,
        max_context_chars=12000,
    )

    agent = TechnicalDebtAgent(llm)

    findings = [
        make_finding("TD-001"),
        make_finding("TD-002"),
        make_finding("TD-003"),
    ]

    result = make_result(findings)

    agent._explain(result)

    # Le premier comptage dépasse la limite avec les trois constats.
    assert len(llm.count_calls) >= 5

    # Les générations doivent finalement être effectuées par sous-lots.
    assert len(llm.generated_prompts) == 3
    assert llm.calls == 3

    # Tous les constats doivent recevoir une explication.
    for finding in findings:
        assert finding.explanation
        assert finding.id in finding.explanation

    # Une synthèse globale doit être ajoutée au résultat.
    assert "Synthèse globale simulée." in result.summary


def test_agent_rejects_single_finding_over_token_budget():
    """Un constat unique trop volumineux doit faire échouer l'analyse."""

    llm = TokenAwareFakeLLM(
        max_input_tokens=1500,
    )

    agent = TechnicalDebtAgent(llm)

    result = make_result(
        [
            make_finding("TD-TOO-LARGE"),
        ]
    )

    with pytest.raises(
        TechnicalDebtAgentError,
        match="dépasse la limite de tokens",
    ):
        agent._explain(result)

    # Le comptage a été effectué, mais aucune génération n'a été lancée.
    assert len(llm.count_calls) == 1
    assert len(llm.generated_prompts) == 0
    assert llm.calls == 0


def test_agent_rejects_empty_findings_prompt_over_token_budget():
    """Même sans constat, le prompt obligatoire doit respecter la limite."""

    llm = TokenAwareFakeLLM(
        max_input_tokens=500,
    )

    agent = TechnicalDebtAgent(llm)

    result = make_result([])

    with pytest.raises(
        TechnicalDebtAgentError,
        match="dépasse la limite de tokens",
    ):
        agent._explain(result)

    assert len(llm.count_calls) == 1
    assert len(llm.generated_prompts) == 0
    assert llm.calls == 0


def test_agent_uses_configured_output_token_limit():
    """L'agent doit transmettre la limite de sortie configurée au LLM."""

    class OutputLimitFakeLLM(TokenAwareFakeLLM):
        def __init__(self):
            super().__init__(max_output_tokens=4321)
            self.received_max_tokens = []

        def _complete(self, system, prompt, max_tokens):
            self.received_max_tokens.append(max_tokens)
            return super()._complete(system, prompt, max_tokens)

    llm = OutputLimitFakeLLM()
    agent = TechnicalDebtAgent(llm)

    result = make_result(
        [
            make_finding("TD-OUTPUT"),
        ]
    )

    agent._explain(result)

    assert llm.received_max_tokens == [4321]


def test_agent_detects_insufficient_budget_after_required_splits():
    """Le budget doit être vérifié après identification des sous-lots nécessaires."""

    llm = TokenAwareFakeLLM(
        max_calls=2,
        max_input_tokens=2500,
    )

    agent = TechnicalDebtAgent(llm)

    findings = [
        make_finding("TD-SPLIT-001"),
        make_finding("TD-SPLIT-002"),
        make_finding("TD-SPLIT-003"),
    ]

    result = make_result(findings)
    original_summary = result.summary

    with pytest.raises(TechnicalDebtAgentError):
        agent._explain(result)

    # Trois sous-lots sont nécessaires, mais seulement deux appels sont autorisés.
    # L'agent devrait détecter cette insuffisance avant toute génération.
    assert llm.calls == 0
    assert llm.generated_prompts == []

    # Aucun résultat partiel ne doit être appliqué.
    assert all(finding.explanation is None for finding in findings)
    assert result.summary == original_summary


def test_corrective_call_is_counted_in_gemini_budget():
    """Une correction doit consommer un appel du budget global."""

    class IncompleteThenCorrectLLM(TokenAwareFakeLLM):
        def __init__(self):
            super().__init__(max_calls=2)
            self.generation_count = 0

        def _complete(self, system, prompt, max_tokens):
            self.generation_count += 1

            finding_ids = re.findall(
                r'"id"\s*:\s*"([^"]+)"',
                prompt,
            )

            if self.generation_count == 1:
                return json.dumps(
                    {
                        "explanations": {},
                        "overall": "Réponse initiale incomplète.",
                    }
                )

            return json.dumps(
                {
                    "explanations": {
                        finding_id: f"Explication corrigée de {finding_id}."
                        for finding_id in finding_ids
                    },
                    "overall": "Synthèse corrigée.",
                }
            )

    llm = IncompleteThenCorrectLLM()
    agent = TechnicalDebtAgent(llm)

    findings = [make_finding("TD-CORRECTION")]
    result = make_result(findings)

    agent._explain(result)

    assert llm.calls == 2
    assert llm.generation_count == 2
    assert findings[0].explanation == ("Explication corrigée de TD-CORRECTION.")
    assert "Synthèse corrigée." in result.summary


def test_failure_on_later_batch_does_not_apply_partial_results():
    """Un échec sur un lot ultérieur ne doit rien appliquer au résultat."""

    class FailOnSecondCallLLM(TokenAwareFakeLLM):
        def __init__(self):
            super().__init__(max_calls=5, max_context_chars=5000)
            self.generation_count = 0

        def _complete(self, system, prompt, max_tokens):
            self.generation_count += 1

            if self.generation_count == 2:
                raise LLMError("Erreur simulée pendant le deuxième lot.")

            return super()._complete(system, prompt, max_tokens)

    from src.services.llm_service import LLMError

    llm = FailOnSecondCallLLM()
    agent = TechnicalDebtAgent(llm)

    findings = [make_finding(f"TD-FAIL-{index}") for index in range(12)]

    result = make_result(findings)
    original_summary = result.summary

    with pytest.raises(TechnicalDebtAgentError):
        agent._explain(result)

    assert llm.calls == 2

    # Même si le premier lot a été traité, aucun résultat n'est appliqué.
    assert all(finding.explanation is None for finding in findings)
    assert result.summary == original_summary


def test_max_tokens_truncation_is_controlled_and_applies_no_partial_result():
    from src.services.llm_service import LLMError

    class TruncatedLLM(TokenAwareFakeLLM):
        def _complete(self, system, prompt, max_tokens):
            raise LLMError(
                "La réponse Gemini a été tronquée : la limite de tokens de sortie a été atteinte."
            )

    llm = TruncatedLLM(max_calls=3)
    agent = TechnicalDebtAgent(llm)
    findings = [make_finding("TD-MAX")]
    result = make_result(findings)
    original_summary = result.summary

    with pytest.raises(TechnicalDebtAgentError, match="échouée"):
        agent._explain(result)

    assert findings[0].explanation is None
    assert result.summary == original_summary
    assert llm.calls == 1
