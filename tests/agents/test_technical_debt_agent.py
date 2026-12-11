import json
from types import SimpleNamespace

import pytest
from src.agents.technical_debt_agent import agent as agent_module
from src.agents.technical_debt_agent.agent import TechnicalDebtAgent, TechnicalDebtAgentError
from src.services.llm_service import BaseLLM, LLMError


class FakeLLM(BaseLLM):
    def __init__(self, response):
        super().__init__(max_calls=5)
        self.response = response
        self.called = 0

    def _complete(self, system, prompt, max_tokens):
        self.called += 1
        return self.response


def test_gemini_called_even_when_no_findings():
    llm = FakeLLM(json.dumps({"explanations": {}, "overall": "Aucun constat."}))
    result = TechnicalDebtAgent(llm).run(
        {"a.py": "def add(a, b):\\n    return a + b\\n"},
        {"a.py": "def add(a, b):\\n    return a + b\\n"},
    )
    assert llm.called == 1
    assert "Aucun constat" in result.summary


def test_invalid_json_fails_agent():
    llm = FakeLLM("not-json")
    with pytest.raises(TechnicalDebtAgentError):
        TechnicalDebtAgent(llm).run({}, {})
    assert llm.called == 1


def test_llm_error_fails_agent():
    class BrokenLLM(BaseLLM):
        def __init__(self):
            super().__init__(max_calls=1)

        def _complete(self, system, prompt, max_tokens):
            raise LLMError("offline")

    with pytest.raises(TechnicalDebtAgentError):
        TechnicalDebtAgent(BrokenLLM()).run({}, {})


def make_finding(finding_id):
    """Construit un constat minimal pour tester l'agent."""
    return SimpleNamespace(
        id=finding_id,
        status=SimpleNamespace(value="NEW"),
        severity=SimpleNamespace(value="MEDIUM"),
        category="complexity",
        title=f"ComplexitÃ© excessive {finding_id}",
        file=f"module_{finding_id}.py",
        description="Fonction trop complexe.",
        evidence="Plusieurs branches conditionnelles.",
        recommendation="DÃ©couper la fonction.",
        explanation=None,
    )


class DynamicFakeLLM(BaseLLM):
    """Faux LLM qui simule les rÃ©ponses Gemini par lots."""

    def __init__(self, max_calls=10, omit_last=False):
        super().__init__(max_calls=max_calls)
        self.called = 0
        self.omit_last = omit_last
        self.batch_sizes = []
        self.prompts = []
        self.generated_explanations = {}

    def _complete(self, system, prompt, max_tokens):
        self.called += 1
        self.prompts.append(prompt)

        marker = "Constats JSON : "
        end_marker = "\n\nContexte des lots précédents :"

        if marker not in prompt or end_marker not in prompt:
            raise ValueError("Format de prompt inattendu dans le test")

        payload_text = prompt.split(marker, 1)[1].split(end_marker, 1)[0].strip()

        findings = json.loads(payload_text)
        self.batch_sizes.append(len(findings))

        explanations = {
            finding["id"]: (f"Explication technique validÃ©e du constat {finding['id']}.")
            for finding in findings
        }

        if self.omit_last and explanations:
            explanations.pop(next(reversed(explanations)))

        self.generated_explanations.update(explanations)

        if "DERNIER LOT" in prompt:
            overall = "SynthÃ¨se globale unique de toute l'analyse."
        else:
            overall = "Observation intermÃ©diaire du lot."

        return json.dumps(
            {
                "explanations": explanations,
                "overall": overall,
            }
        )


def test_multiple_batches_explain_all_findings():
    findings = [make_finding(f"F{i}") for i in range(12)]
    result = SimpleNamespace(
        findings=findings,
        summary="Analyse dÃ©terministe terminÃ©e.",
    )

    llm = DynamicFakeLLM(max_calls=10)
    agent = TechnicalDebtAgent(llm, max_context_chars=5000)

    agent._explain(result)

    assert llm.called > 1
    assert len(llm.batch_sizes) == llm.called
    assert sum(llm.batch_sizes) == len(findings)

    # Tous les constats possÃ¨dent une explication.
    assert all(finding.explanation for finding in findings)

    # Les explications affectÃ©es correspondent exactement
    # Ã  celles produites par les lots.
    for finding in findings:
        assert finding.explanation == (llm.generated_explanations[finding.id])

    # Une seule synthÃ¨se finale est intÃ©grÃ©e au rapport.
    assert result.summary.count("Analyse Gemini") == 1
    assert result.summary.endswith("Analyse Gemini : SynthÃ¨se globale unique de toute l'analyse.")

    # Le dernier lot reÃ§oit les observations prÃ©cÃ©dentes.
    last_prompt = llm.prompts[-1]
    assert "DERNIER LOT" in last_prompt
    assert "Observation intermÃ©diaire du lot." in last_prompt


def test_incomplete_gemini_response_fails():
    findings = [make_finding("F1"), make_finding("F2")]
    result = SimpleNamespace(
        findings=findings,
        summary="Analyse dÃ©terministe terminÃ©e.",
    )

    llm = DynamicFakeLLM(omit_last=True)
    agent = TechnicalDebtAgent(llm)

    with pytest.raises(TechnicalDebtAgentError, match="n'a pas expliqu\u00e9"):
        agent._explain(result)


def test_insufficient_call_budget_fails_before_gemini_call():
    findings = [make_finding(f"F{i}") for i in range(12)]
    result = SimpleNamespace(
        findings=findings,
        summary="Analyse dÃ©terministe terminÃ©e.",
    )

    llm = DynamicFakeLLM(max_calls=1)
    agent = TechnicalDebtAgent(llm, max_context_chars=5000)

    with pytest.raises(TechnicalDebtAgentError, match="Budget Gemini insuffisant"):
        agent._explain(result)

    assert llm.called == 0


def test_empty_findings_still_call_gemini():
    result = SimpleNamespace(
        findings=[],
        summary="Aucun constat dÃ©terministe.",
    )

    llm = DynamicFakeLLM()
    agent = TechnicalDebtAgent(llm)

    agent._explain(result)

    assert llm.called == 1
    assert result.summary.count("Analyse Gemini") == 1


def test_empty_explanation_fails():
    class EmptyExplanationLLM(BaseLLM):
        def __init__(self):
            super().__init__(max_calls=5)

        def _complete(self, system, prompt, max_tokens):
            marker = "Constats JSON : "
            end_marker = "\n\nContexte des lots précédents :"

            payload = prompt.split(marker, 1)[1].split(end_marker, 1)[0].strip()

            findings = json.loads(payload)

            explanations = {finding["id"]: "   " for finding in findings}

            return json.dumps(
                {
                    "explanations": explanations,
                    "overall": "SynthÃ¨se de test.",
                }
            )

    findings = [make_finding("F1")]
    result = SimpleNamespace(
        findings=findings,
        summary="Analyse dÃ©terministe terminÃ©e.",
    )

    agent = TechnicalDebtAgent(EmptyExplanationLLM())

    with pytest.raises(
        TechnicalDebtAgentError,
        match="Explication vide",
    ):
        agent._explain(result)


def test_transient_503_is_retried_successfully(monkeypatch):
    monkeypatch.setattr(agent_module.time, "sleep", lambda _: None)

    class RetryLLM(BaseLLM):
        def __init__(self):
            super().__init__(max_calls=5)
            self.attempts = 0

        def _complete(self, system, prompt, max_tokens):
            self.attempts += 1
            if self.attempts == 1:
                raise LLMError("503 UNAVAILABLE")
            return json.dumps({"explanations": {}, "overall": "Analyse rÃ©ussie."})

    llm = RetryLLM()
    result = TechnicalDebtAgent(llm).run({}, {})

    assert llm.attempts == 2
    assert "Analyse rÃ©ussie" in result.summary


def test_transient_504_retry_failure_fails_agent(monkeypatch):
    monkeypatch.setattr(agent_module.time, "sleep", lambda _: None)

    class FailingLLM(BaseLLM):
        def __init__(self):
            super().__init__(max_calls=5)
            self.attempts = 0

        def _complete(self, system, prompt, max_tokens):
            self.attempts += 1
            raise LLMError("504 DEADLINE_EXCEEDED")

    llm = FailingLLM()

    with pytest.raises(TechnicalDebtAgentError):
        TechnicalDebtAgent(llm).run({}, {})

    assert llm.attempts == 2


def test_429_is_not_retried(monkeypatch):
    monkeypatch.setattr(agent_module.time, "sleep", lambda _: None)

    class QuotaLLM(BaseLLM):
        def __init__(self):
            super().__init__(max_calls=5)
            self.attempts = 0

        def _complete(self, system, prompt, max_tokens):
            self.attempts += 1
            raise LLMError("429 RESOURCE_EXHAUSTED")

    llm = QuotaLLM()

    with pytest.raises(TechnicalDebtAgentError):
        TechnicalDebtAgent(llm).run({}, {})

    assert llm.attempts == 1
