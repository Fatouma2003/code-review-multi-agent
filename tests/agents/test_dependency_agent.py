
"""Tests de l'agent Analyste-Dépendances avec LLM obligatoire."""

import json

import pytest
from config.settings import Settings
from src.agents.dependency_agent.agent import (
    DependencyAgent,
    DependencyAgentError,
    _findings_payload,
)
from src.services.llm_service import BaseLLM, LLMError, get_llm

BASE = {"pkg/a.py": "import pkg.b\n", "pkg/b.py": "SECRET_TOKEN = 'abc'\n"}
HEAD = {
    "pkg/a.py": "import pkg.b\n",
    "pkg/b.py": "import pkg.a\nSECRET_TOKEN = 'abc'\n",
}


class FakeLLM(BaseLLM):
    def __init__(self, answer=None, error=None):
        super().__init__(max_calls=5)
        self.answer, self.error, self.prompts = answer, error, []

    def _complete(self, system, prompt, max_tokens):
        self.prompts.append((system, prompt))
        if self.error:
            raise self.error
        return self.answer


def valid_answer(explanations=None, overall="Analyse architecturale terminée."):
    return json.dumps(
        {
            "explanations": explanations or {},
            "overall": overall,
        }
    )


def run_agent(llm, base=BASE, head=HEAD):
    return DependencyAgent(llm=llm).run(base, head)


def test_agent_rejects_missing_llm():
    with pytest.raises(ValueError, match="LLM est obligatoire"):
        DependencyAgent(llm=None)


def test_llm_explains_without_changing_technical_findings():
    reference = run_agent(
        FakeLLM(answer=valid_answer())
    ).findings[0]

    answer = valid_answer(
        {
            reference.id: "Le cycle empêche d'isoler les modules.",
            "FAKE-1": "Explication inventée.",
        },
        "La PR couple a.py et b.py.",
    )

    llm = FakeLLM(answer=f"```json\n{answer}\n```")
    result = run_agent(llm)
    finding = result.findings[0]

    assert finding.explanation == "Le cycle empêche d'isoler les modules."
    assert finding.description == reference.description
    assert finding.severity == reference.severity
    assert "La PR couple a.py et b.py." in result.summary
    assert llm.calls == 1


def test_gemini_is_called_even_without_findings():
    llm = FakeLLM(
        answer=valid_answer(
            overall="Aucun problème de dépendance détecté par les outils."
        )
    )

    result = run_agent(llm, base={}, head={})

    assert result.findings == []
    assert llm.calls == 1
    assert "Aucun problème" in result.summary
    assert len(llm.prompts) == 1


def test_prompt_contains_findings_but_never_source_code():
    llm = FakeLLM(answer=valid_answer())
    run_agent(llm)

    system, prompt = llm.prompts[0]

    assert "circular_dependency" in prompt
    assert "SECRET_TOKEN" not in prompt
    assert "DONNÉES" in system


@pytest.mark.parametrize(
    "answer",
    [
        "pas du json",
        "[1, 2]",
        '{"explanations": "oops", "overall": "Résumé"}',
        '{"explanations": {}, "overall": ""}',
        '{"explanations": {"x": 42}, "overall": "Résumé"}',
    ],
)
def test_invalid_llm_answer_fails_analysis(answer):
    with pytest.raises(DependencyAgentError):
        run_agent(FakeLLM(answer=answer))


def test_llm_error_fails_analysis():
    llm = FakeLLM(error=LLMError("quota"))

    with pytest.raises(DependencyAgentError, match="quota"):
        run_agent(llm)


def test_llm_call_budget_is_enforced():
    llm = FakeLLM(answer=valid_answer())
    llm.max_calls = 0

    with pytest.raises(LLMError):
        llm.complete("s", "p")


def test_payload_is_capped():
    result = run_agent(FakeLLM(answer=valid_answer()))

    assert len(_findings_payload(result.findings, 10)) <= 2


def test_get_llm_returns_none_without_credentials():
    assert get_llm(Settings(google_api_key="", llm_model="")) is None
    assert get_llm(Settings(llm_provider="openai")) is None
