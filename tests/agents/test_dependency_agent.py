"""Tests de l'agent Analyste-Dépendances avec LLM obligatoire."""

import json
import re

import pytest
from config.settings import Settings
from src.agents.dependency_agent.agent import (
    DependencyAgent,
    DependencyAgentError,
    _findings_payload,
)
from src.analyzers.dependency.models import DependencyAnalysisResult
from src.core.schemas import Finding, RegressionStatus, Severity
from src.services.llm_service import BaseLLM, LLMError, get_llm

BASE = {"pkg/a.py": "import pkg.b\n", "pkg/b.py": "SECRET_TOKEN = 'abc'\n"}
HEAD = {
    "pkg/a.py": "import pkg.b\n",
    "pkg/b.py": "import pkg.a\nSECRET_TOKEN = 'abc'\n",
}


class DynamicFakeLLM(BaseLLM):
    """Répond uniquement pour les identifiants présents dans le prompt (format strict)."""

    def __init__(self, answer=None, error=None, max_input_tokens=12000, max_calls=5):
        super().__init__(max_calls=max_calls, max_input_tokens=max_input_tokens)
        self.answer, self.error, self.prompts = answer, error, []

    def _complete(self, system, prompt, max_tokens):
        self.prompts.append((system, prompt))
        if self.error:
            raise self.error
        if self.answer is not None:
            return self.answer
        ids = re.findall(r'"id":\s*"([^"]+)"', prompt)
        return json.dumps(
            {
                "explanations": {fid: f"Explication de {fid}." for fid in ids},
                "overall": "Analyse architecturale terminée.",
            }
        )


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
    return json.dumps({"explanations": explanations or {}, "overall": overall})


def run_agent(llm, base=BASE, head=HEAD):
    return DependencyAgent(llm=llm).run(base, head)


def test_agent_rejects_missing_llm():
    with pytest.raises(ValueError, match="LLM est obligatoire"):
        DependencyAgent(llm=None)


def test_llm_explains_without_changing_technical_findings():
    reference = run_agent(DynamicFakeLLM()).findings[0]
    llm = DynamicFakeLLM()
    result = run_agent(llm)
    finding = result.findings[0]

    assert finding.explanation == f"Explication de {reference.id}."
    assert finding.description == reference.description
    assert finding.severity == reference.severity
    assert "Analyse architecturale terminée." in result.summary
    assert llm.calls == 1


def test_no_llm_call_without_findings():
    llm = DynamicFakeLLM()
    result = run_agent(llm, base={}, head={})

    assert result.findings == []
    assert llm.calls == 0
    assert "Aucun constat" in result.summary
    assert llm.prompts == []


def test_prompt_contains_findings_but_never_source_code():
    llm = DynamicFakeLLM()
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


def test_unknown_ids_trigger_one_corrective_call_then_fail():
    wrong = valid_answer({"FAKE-1": "Explication inventée."})
    llm = FakeLLM(answer=wrong)

    with pytest.raises(DependencyAgentError, match="Couverture des identifiants incorrecte"):
        run_agent(llm)

    assert llm.calls == 2
    assert "CORRECTION OBLIGATOIRE" in llm.prompts[1][1]


def test_corrective_call_recovers_exact_ids():
    reference = run_agent(DynamicFakeLLM()).findings[0]
    answers = [valid_answer({"FAKE-1": "inventé"}), valid_answer({reference.id: "Corrigé."})]

    class SequenceLLM(BaseLLM):
        def __init__(self):
            super().__init__(max_calls=5)
            self.answers = list(answers)

        def _complete(self, system, prompt, max_tokens):
            return self.answers.pop(0)

    llm = SequenceLLM()
    result = run_agent(llm)
    assert result.findings[0].explanation == "Corrigé."
    assert llm.calls == 2


def test_dependency_batches_when_prompt_exceeds_token_budget():
    findings = [
        Finding(
            id=f"DEP-{i}",
            agent="Analyste-Dépendances",
            category="circular_dependency",
            severity=Severity.MEDIUM,
            title=f"Cycle {i}",
            description="d" * 400,
            evidence="e" * 400,
            tool="DependencyAnalyzer",
            file=f"pkg/m{i}.py",
            status=RegressionStatus.NEW,
        )
        for i in range(6)
    ]
    result = DependencyAnalysisResult(findings=findings, summary="Résumé.")
    llm = DynamicFakeLLM(max_input_tokens=900, max_calls=20)
    agent = DependencyAgent(llm=llm)
    planned = agent.plan_interpretation(result)
    assert len(planned) > 1
    agent.interpret(result, planned_batches=planned)
    assert all(f.explanation for f in findings)
    assert llm.calls == len(planned)


def test_oversized_single_finding_is_rejected():
    finding = Finding(
        id="DEP-BIG",
        agent="Analyste-Dépendances",
        category="circular_dependency",
        severity=Severity.MEDIUM,
        title="Cycle",
        description="d" * 400,
        evidence="e" * 400,
        tool="DependencyAnalyzer",
        file="pkg/m.py",
        status=RegressionStatus.NEW,
    )
    result = DependencyAnalysisResult(findings=[finding], summary="Résumé.")
    llm = DynamicFakeLLM(max_input_tokens=50)
    with pytest.raises(DependencyAgentError, match="dépasse la limite"):
        DependencyAgent(llm=llm).plan_interpretation(result)


def test_llm_error_fails_analysis():
    llm = DynamicFakeLLM(error=LLMError("quota"))

    with pytest.raises(DependencyAgentError, match="quota"):
        run_agent(llm)


def test_llm_call_budget_is_enforced():
    llm = FakeLLM(answer=valid_answer())
    llm.max_calls = 0

    with pytest.raises(LLMError):
        llm.complete("s", "p")


def test_payload_is_capped():
    result = run_agent(DynamicFakeLLM())
    assert len(_findings_payload(result.findings, 10)) <= 2


def test_get_llm_returns_none_without_credentials():
    assert get_llm(Settings(_env_file=None, google_api_key="", llm_model="")) is None
    assert get_llm(Settings(_env_file=None, llm_provider="openai")) is None
