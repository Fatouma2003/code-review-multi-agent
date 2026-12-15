import json
from types import SimpleNamespace

import pytest
from src.agents.security_agent.agent import (
    SecurityAgent,
    SecurityAgentError,
)


class FakeLLM:
    def __init__(self, responses, max_calls=10):
        self.responses = list(responses)
        self.max_calls = max_calls
        self.calls = 0

    def complete(
        self,
        system,
        prompt,
        max_tokens=1500,
        *,
        conditional=False,
    ):
        if self.calls >= self.max_calls:
            raise RuntimeError("Budget épuisé")
        self.calls += 1

        if not self.responses:
            raise RuntimeError("Aucune réponse de test disponible")

        return self.responses.pop(0)


def make_finding(finding_id):
    return SimpleNamespace(
        id=finding_id,
        status="NEW",
        severity="HIGH",
        category="injection",
        title="Commande système potentiellement dangereuse",
        file="app.py",
        line=10,
        description="Utilisation potentiellement dangereuse de subprocess.",
        evidence="subprocess.call(user_input, shell=True)",
        tool="Semgrep",
        explanation="",
        recommendation="",
    )


def make_result(findings):
    return SimpleNamespace(
        findings=findings,
        summary="Analyse déterministe de sécurité.",
    )


def valid_response(ids):
    return json.dumps(
        {
            "explanations": {item: f"Explication du constat {item}." for item in ids},
            "recommendations": {item: f"Recommandation pour le constat {item}." for item in ids},
            "overall": "Synthèse de sécurité valide.",
        }
    )


def test_gemini_called_even_without_findings():
    llm = FakeLLM(
        [
            json.dumps(
                {
                    "explanations": {},
                    "recommendations": {},
                    "overall": "Aucune alerte détectée par les règles exécutées.",
                }
            )
        ]
    )

    agent = SecurityAgent(llm=llm)
    result = make_result([])

    agent._interpret(result)

    assert llm.calls == 1
    assert "Analyse Gemini" in result.summary


def test_explanations_and_recommendations_are_applied():
    finding = make_finding("SEC-001")
    llm = FakeLLM([valid_response(["SEC-001"])])

    agent = SecurityAgent(llm=llm)
    result = make_result([finding])

    agent._interpret(result)

    assert finding.explanation == "Explication du constat SEC-001."
    assert finding.recommendation == "Recommandation pour le constat SEC-001."
    assert llm.calls == 1


def test_invalid_json_is_rejected():
    llm = FakeLLM(["ceci n'est pas du JSON"])
    agent = SecurityAgent(llm=llm)

    with pytest.raises(SecurityAgentError):
        agent._interpret(make_result([make_finding("SEC-001")]))


def test_missing_ids_trigger_one_correction_call():
    first_response = json.dumps(
        {
            "explanations": {"SEC-001": "Explication."},
            "recommendations": {},
            "overall": "Synthèse.",
        }
    )

    llm = FakeLLM(
        [
            first_response,
            valid_response(["SEC-001"]),
        ]
    )

    agent = SecurityAgent(llm=llm)
    finding = make_finding("SEC-001")

    agent._interpret(make_result([finding]))

    assert llm.calls == 2
    assert finding.explanation == "Explication du constat SEC-001."
    assert finding.recommendation == "Recommandation pour le constat SEC-001."


def test_unknown_ids_are_rejected_after_correction():
    wrong_response = json.dumps(
        {
            "explanations": {"UNKNOWN": "Explication."},
            "recommendations": {"UNKNOWN": "Recommandation."},
            "overall": "Synthèse.",
        }
    )

    llm = FakeLLM(
        [
            wrong_response,
            wrong_response,
        ]
    )

    agent = SecurityAgent(llm=llm)

    with pytest.raises(SecurityAgentError):
        agent._interpret(make_result([make_finding("SEC-001")]))

    assert llm.calls == 2


def test_no_partial_modification_when_a_later_batch_fails():
    first = make_finding("SEC-001")
    second = make_finding("SEC-002")

    llm = FakeLLM(
        [
            valid_response(["SEC-001"]),
            "réponse invalide",
        ]
    )

    agent = SecurityAgent(llm=llm)

    # Force deux lots pour vérifier l'application atomique des résultats.
    agent._build_batches = lambda findings: [[first], [second]]

    with pytest.raises(SecurityAgentError):
        agent._interpret(make_result([first, second]))

    assert first.explanation == ""
    assert first.recommendation == ""
    assert second.explanation == ""
    assert second.recommendation == ""


def test_duplicate_finding_ids_are_rejected():
    llm = FakeLLM([])
    agent = SecurityAgent(llm=llm)

    result = make_result(
        [
            make_finding("SEC-001"),
            make_finding("SEC-001"),
        ]
    )

    with pytest.raises(SecurityAgentError):
        agent._interpret(result)

    assert llm.calls == 0


def test_llm_is_mandatory():
    with pytest.raises(SecurityAgentError):
        SecurityAgent(llm=None)
