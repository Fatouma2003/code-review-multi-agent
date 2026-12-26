
import json

import pytest
from src.agents.synthesizer_agent.agent import (
    SynthesizerAgent,
    SynthesizerAgentError,
)


class FakeLLM:
    """Fake LLM: returns a predefined JSON response without API calls."""

    def __init__(self, response):
        self.response = response
        self.calls = []

    def complete(self, system, prompt, max_tokens=None):
        self.calls.append({
            "system": system,
            "prompt": prompt,
            "max_tokens": max_tokens,
        })
        return self.response


def make_coverage():
    return [
        {
            "agent": "dependency",
            "status": "completed",
            "findings_count": 0,
            "files_analyzed": 5,
            "limitations": [],
        },
        {
            "agent": "technical_debt",
            "status": "completed",
            "findings_count": 0,
            "files_analyzed": 5,
            "limitations": [],
        },
        {
            "agent": "security",
            "status": "completed",
            "findings_count": 0,
            "files_analyzed": 5,
            "limitations": [],
        },
    ]


def make_finding(status="existing", severity="low", title="Test finding"):
    return {
        "agents": ["technical_debt"],
        "title": title,
        "description": "Finding used for unit testing.",
        "files": ["src/example.ts"],
        "severity": severity,
        "status": status,
        "evidence": ["Evidence from the source report."],
        "impact": "Test impact.",
        "recommendation": "Test recommendation.",
    }


def make_report(
    findings=None,
    decision="acceptable",
    coverage=None,
):
    findings = findings or []
    counts = {
        status: sum(1 for item in findings if item["status"] == status)
        for status in ("new", "modified", "existing", "fixed")
    }

    return {
        "decision": decision,
        "risk_level": "low",
        "executive_summary": "Unit test synthesis.",
        "key_risks": [],
        "strengths": [],
        "correlated_findings": findings,
        "recommendations": [],
        "agent_coverage": coverage if coverage is not None else make_coverage(),
        "limitations": [],
        "total_findings": len(findings),
        "new_findings": counts["new"],
        "modified_findings": counts["modified"],
        "existing_findings": counts["existing"],
        "fixed_findings": counts["fixed"],
    }


def run_with_report(report):
    """Relie chaque constat du LLM à un constat source synthétique (anti-invention)."""
    report = json.loads(json.dumps(report))
    source_findings = []
    for index, item in enumerate(report.get("correlated_findings", [])):
        source_id = f"TD-SYN-{index}"
        item["finding_ids"] = [source_id]
        source_findings.append(
            {
                "id": source_id,
                "severity": str(item.get("severity", "low")).upper(),
                "status": str(item.get("status", "existing")).upper(),
                "category": "maintainability",
                "title": item.get("title", "Test finding"),
                "file": (item.get("files") or ["src/example.ts"])[0],
                "line": 1,
                "description": item.get("description", ""),
                "evidence": "Evidence from the source report.",
                "explanation": "",
                "recommendation": item.get("recommendation", ""),
            }
        )
    fake_llm = FakeLLM(json.dumps(report))
    agent = SynthesizerAgent(fake_llm)

    result = agent.run(
        dependency_report={"findings": []},
        debt_report={"findings": source_findings},
        security_report={"findings": []},
    )
    return result, fake_llm


def test_existing_findings_alone_can_be_acceptable():
    findings = [
        make_finding("existing", "high", "Pre-existing high debt"),
        make_finding("existing", "low", "Pre-existing low debt"),
    ]
    report = make_report(findings=findings, decision="acceptable")

    result, fake_llm = run_with_report(report)

    assert result["decision"] == "acceptable"
    assert result["total_findings"] == 2
    assert result["existing_findings"] == 2
    assert len(fake_llm.calls) == 1


def test_new_critical_finding_cannot_be_acceptable():
    findings = [make_finding("new", "critical", "Critical regression")]
    report = make_report(findings=findings, decision="acceptable")

    with pytest.raises(SynthesizerAgentError, match="high or critical"):
        run_with_report(report)


def test_modified_high_finding_cannot_be_acceptable():
    findings = [make_finding("modified", "high", "Aggravated high debt")]
    report = make_report(findings=findings, decision="acceptable")

    with pytest.raises(SynthesizerAgentError, match="high or critical"):
        run_with_report(report)


def test_high_finding_can_require_human_review():
    findings = [make_finding("new", "high", "High regression")]
    report = make_report(
        findings=findings,
        decision="human_review_required",
    )

    result, _ = run_with_report(report)

    assert result["decision"] == "human_review_required"


def test_critical_finding_can_require_changes():
    findings = [make_finding("new", "critical", "Critical regression")]
    report = make_report(
        findings=findings,
        decision="changes_required",
    )

    result, _ = run_with_report(report)

    assert result["decision"] == "changes_required"


def test_counter_inconsistency_is_rejected():
    findings = [make_finding("new", "medium")]
    report = make_report(findings=findings)
    report["new_findings"] = 0

    with pytest.raises(SynthesizerAgentError, match="Counter inconsistency"):
        run_with_report(report)


def test_total_findings_inconsistency_is_rejected():
    findings = [make_finding("existing", "low")]
    report = make_report(findings=findings)
    report["total_findings"] = 0

    with pytest.raises(SynthesizerAgentError, match="total_findings"):
        run_with_report(report)


def test_missing_agent_coverage_is_rejected():
    report = make_report(coverage=make_coverage()[:2])

    with pytest.raises(SynthesizerAgentError, match="Missing agent coverage"):
        run_with_report(report)


def test_incomplete_coverage_cannot_be_acceptable():
    coverage = make_coverage()
    coverage[2]["status"] = "partial"
    report = make_report(decision="acceptable", coverage=coverage)

    with pytest.raises(SynthesizerAgentError, match="coverage is incomplete"):
        run_with_report(report)


def test_invalid_finding_status_is_rejected():
    findings = [make_finding("unknown", "low")]
    report = make_report(findings=findings)

    with pytest.raises(SynthesizerAgentError, match="Invalid finding status"):
        run_with_report(report)


def test_invalid_json_is_rejected():
    fake_llm = FakeLLM("This is not JSON.")
    agent = SynthesizerAgent(fake_llm)

    with pytest.raises(SynthesizerAgentError, match="does not contain"):
        agent.run({}, {}, {})


def test_missing_llm_is_rejected():
    with pytest.raises(SynthesizerAgentError, match="required"):
        SynthesizerAgent(None)


def test_llm_without_complete_method_is_rejected():
    with pytest.raises(SynthesizerAgentError, match="complete"):
        SynthesizerAgent(object())


def test_synthesis_finding_without_valid_source_is_dropped():
    fake_llm = FakeLLM(json.dumps(make_report(findings=[make_finding("existing", "low", "Inventé")])))
    agent = SynthesizerAgent(fake_llm)
    result = agent.run(
        dependency_report={"findings": []},
        debt_report={"findings": []},
        security_report={"findings": []},
    )
    assert result["total_findings"] == 0
    assert result["correlated_findings"] == []
    assert any("sans référence source valide" in x for x in result["limitations"])
