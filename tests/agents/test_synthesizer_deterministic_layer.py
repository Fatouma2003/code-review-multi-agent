"""Couche déterministe du Synthétiseur : recalage sur les faits, planchers, repli sans LLM."""

import json

import pytest
from src.agents.synthesizer_agent.agent import SynthesizerAgent, SynthesizerAgentError
from src.agents.synthesizer_agent.facts import build_facts, decision_floor, fallback_report
from src.services.llm_service import LLMError


def src_finding(fid, severity="HIGH", status="NEW", title="Titre", file="a.py", category="x"):
    return {
        "id": fid,
        "severity": severity,
        "status": status,
        "category": category,
        "title": title,
        "file": file,
        "line": 3,
        "description": "d",
        "evidence": "e",
        "explanation": "x",
        "recommendation": "r",
    }


def coverage(status="completed"):
    return [
        {"agent": a, "status": status, "findings_count": 0, "files_analyzed": 0, "limitations": []}
        for a in ("dependency", "technical_debt", "security")
    ]


def llm_report(findings=None, decision="human_review_required", risk="medium", cov=None):
    findings = findings or []
    counts = {
        s: sum(1 for f in findings if f["status"] == s)
        for s in ("new", "modified", "existing", "fixed")
    }
    return {
        "decision": decision,
        "risk_level": risk,
        "executive_summary": "s",
        "key_risks": [],
        "strengths": [],
        "correlated_findings": findings,
        "recommendations": [],
        "agent_coverage": cov or coverage(),
        "limitations": [],
        "total_findings": len(findings),
        "new_findings": counts["new"],
        "modified_findings": counts["modified"],
        "existing_findings": counts["existing"],
        "fixed_findings": counts["fixed"],
    }


def correlated(title, severity, status, ids=(), files=("a.py",)):
    return {
        "agents": ["security"],
        "title": title,
        "description": "d",
        "files": list(files),
        "severity": severity,
        "status": status,
        "evidence": [],
        "impact": "i",
        "recommendation": "r",
        "finding_ids": list(ids),
    }


class FakeLLM:
    max_output_tokens = 6000

    def __init__(self, *responses):
        self.responses = list(responses)
        self.calls = []

    def complete(self, system, prompt, max_tokens=None, conditional=False):
        self.calls.append({"prompt": prompt, "conditional": conditional, "max_tokens": max_tokens})
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item if isinstance(item, str) else json.dumps(item)


def reports(sec=None, debt=None, dep=None, **extra):
    return (
        {"findings": dep or []},
        {"findings": debt or [], **extra.get("debt", {})},
        {"findings": sec or [], **extra.get("security", {})},
    )


def test_omitted_blocking_finding_is_added_and_decision_raised():
    sec = [src_finding("SEC-1", "HIGH", "NEW", "Injection SQL")]
    llm = FakeLLM(llm_report([], decision="acceptable"))
    result = SynthesizerAgent(llm).run(*reports(sec=sec))
    assert result["decision"] == "human_review_required"
    assert result["new_findings"] == 1
    assert result["correlated_findings"][0]["finding_ids"] == ["SEC-1"]
    assert any("omis par le LLM" in x for x in result["limitations"])


def test_critical_finding_forces_changes_required_even_if_llm_is_lenient():
    sec = [src_finding("SEC-1", "CRITICAL", "NEW", "Secret exposé")]
    corr = [correlated("Secret exposé", "high", "new", ids=["SEC-1"])]
    llm = FakeLLM(llm_report(corr, decision="human_review_required", risk="medium"))
    result = SynthesizerAgent(llm).run(*reports(sec=sec))
    assert result["decision"] == "changes_required"
    assert result["risk_level"] == "critical"
    assert result["correlated_findings"][0]["severity"] == "critical"


def test_llm_cannot_downgrade_status_or_severity_of_linked_finding():
    sec = [src_finding("SEC-1", "HIGH", "MODIFIED", "Shell")]
    corr = [correlated("Shell", "low", "existing", ids=["SEC-1"])]
    result = SynthesizerAgent(FakeLLM(llm_report(corr, "human_review_required"))).run(
        *reports(sec=sec)
    )
    assert result["correlated_findings"][0]["severity"] == "high"
    assert result["correlated_findings"][0]["status"] == "modified"
    assert result["modified_findings"] == 1 and result["existing_findings"] == 0


def test_coverage_is_recomputed_from_sources():
    debt = [src_finding("TD-1", "LOW", "EXISTING", category="complexity")]
    rep = reports(
        debt=debt, security={"analysis_errors": ["Semgrep a échoué"], "files_analyzed": 7}
    )
    llm = FakeLLM(llm_report([], decision="human_review_required"))
    result = SynthesizerAgent(llm).run(*rep)
    cov = {c["agent"]: c for c in result["agent_coverage"]}
    assert cov["security"]["status"] == "partial"
    assert cov["security"]["files_analyzed"] == 7
    assert cov["technical_debt"]["findings_count"] == 1
    assert cov["dependency"]["status"] == "completed"


def test_incomplete_analysis_floor_is_human_review():
    facts = build_facts(
        {"findings": []}, {"findings": []}, {"findings": [], "analysis_errors": ["x"]}
    )
    assert decision_floor(facts) == "human_review_required"


def test_skipped_inputs_from_metadata_make_coverage_partial():
    facts = build_facts(
        {"findings": []},
        {"findings": []},
        {"findings": []},
        {"oversized_files": [{"path": "big.py"}]},
    )
    assert facts.incomplete
    assert "big.py" in facts.input_limitations[0]


def test_prompt_is_bounded_and_reports_omitted_existing_findings():
    debt = [src_finding(f"TD-{i}", "LOW", "EXISTING", title=f"t{i}") for i in range(300)]
    llm = FakeLLM(llm_report([], decision="acceptable"))
    SynthesizerAgent(llm).run(*reports(debt=debt))
    prompt = llm.calls[0]["prompt"]
    assert len(prompt) < 70000
    assert '"findings_total_in_source": 300' in prompt
    assert '"findings_omitted_from_this_view"' in prompt


def test_retry_after_invalid_json_uses_conditional_call():
    llm = FakeLLM("pas du json", llm_report([], decision="acceptable"))
    result = SynthesizerAgent(llm, max_retries=1).run(*reports())
    assert result["decision"] == "acceptable"
    assert [c["conditional"] for c in llm.calls] == [False, True]
    assert "CORRECTION OBLIGATOIRE" in llm.calls[1]["prompt"]


def test_fallback_returns_deterministic_report_when_llm_fails():
    sec = [src_finding("SEC-1", "HIGH", "NEW", "Injection SQL")]
    debt = [src_finding("TD-1", "LOW", "EXISTING", category="complexity")]
    llm = FakeLLM(LLMError("quota épuisé"))
    result = SynthesizerAgent(llm, fallback_on_failure=True).run(*reports(sec=sec, debt=debt))
    assert result["decision"] == "human_review_required"
    assert result["new_findings"] == 1
    assert any("repli déterministe" in x for x in result["limitations"])
    assert result["existing_findings"] == 0  # préexistant non détaillé, mais signalé
    assert any("préexistant" in x for x in result["limitations"])


def test_fallback_clean_pr_is_acceptable_with_caveat():
    result = SynthesizerAgent(FakeLLM(LLMError("hors ligne")), fallback_on_failure=True).run(
        *reports()
    )
    assert result["decision"] == "acceptable"
    assert any("absence d'alerte" in x for x in result["limitations"])


def test_without_fallback_llm_failure_still_raises():
    with pytest.raises(SynthesizerAgentError):
        SynthesizerAgent(FakeLLM(LLMError("quota"))).run(*reports())


def test_fallback_report_is_valid_against_business_rules():
    facts = build_facts(
        {"findings": [src_finding("D-1", "MEDIUM", "NEW", "Cycle")]},
        {"findings": []},
        {"findings": [src_finding("S-1", "CRITICAL", "MODIFIED", "Secret")]},
    )
    report = fallback_report(facts, "test")
    assert report["decision"] == "changes_required"
    SynthesizerAgent._validate_business_rules(report)


def test_exact_location_of_source_findings_is_added_to_the_synthesis():
    sec = [src_finding("SEC-1", "HIGH", "NEW", "Injection SQL")]
    sec[0]["line"], sec[0]["end_line"] = 12, 14
    corr = [correlated("Injection SQL", "high", "new", ids=["SEC-1"], files=())]
    result = SynthesizerAgent(FakeLLM(llm_report(corr))).run(*reports(sec=sec))
    item = result["correlated_findings"][0]
    assert item["files"] == ["a.py"]
    assert any("a.py:12-14" in e for e in item["evidence"])


def test_fallback_report_also_carries_exact_location():
    sec = [src_finding("SEC-1", "HIGH", "NEW", "Injection SQL")]
    result = SynthesizerAgent(FakeLLM(LLMError("hors ligne")), fallback_on_failure=True).run(
        *reports(sec=sec)
    )
    assert any("a.py:3" in e for e in result["correlated_findings"][0]["evidence"])
