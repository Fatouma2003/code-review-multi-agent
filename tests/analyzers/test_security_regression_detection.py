"""Non-régression : une occurrence ajoutée par la PR ne doit jamais être masquée."""

from src.analyzers.security.analysis import SecurityAnalyzer, convert_semgrep_finding
from src.analyzers.security.comparison import compare_security
from src.analyzers.security.models import SecurityRules
from src.core.schemas import RegressionStatus, Severity

RULE = "python.lang.security.audit.subprocess-shell-true.subprocess-shell-true"


def _item(line, code, rule=RULE, path="app.py", severity="ERROR", metadata=None):
    return {
        "check_id": rule,
        "path": path,
        "start": {"line": line},
        "end": {"line": line},
        "extra": {
            "severity": severity,
            "message": "Utilisation de shell=True",
            "lines": code,
            "metadata": metadata or {},
        },
    }


class FakeRunner:
    def __init__(self, base_items, head_items):
        self._reports = [base_items, head_items]
        self._i = 0

    def run(self, files):
        items = self._reports[self._i]
        self._i += 1
        return {"results": items, "errors": [], "paths": {"scanned": list(files)}}


def _compare(base_items, head_items):
    analyzer = SecurityAnalyzer(runner=FakeRunner(base_items, head_items))
    return compare_security(
        {"app.py": "base"}, {"app.py": "head"}, analyzer, changed_files={"app.py"}
    )


def test_second_occurrence_of_same_rule_in_same_file_is_new():
    base = [_item(10, "subprocess.run(a, shell=True)")]
    head = [
        _item(14, "subprocess.run(a, shell=True)"),  # décalée de 4 lignes : préexistante
        _item(40, "subprocess.run(b, shell=True)"),  # ajoutée par la PR
    ]
    result = _compare(base, head)
    statuses = sorted(f.status for f in result.findings)
    assert statuses == [RegressionStatus.EXISTING, RegressionStatus.NEW]
    new = next(f for f in result.findings if f.status == RegressionStatus.NEW)
    assert "b," in new.evidence


def test_line_shift_alone_does_not_create_new_or_fixed():
    base = [_item(10, "subprocess.run(a, shell=True)")]
    head = [_item(25, "subprocess.run(a, shell=True)")]
    result = _compare(base, head)
    assert [f.status for f in result.findings] == [RegressionStatus.EXISTING]


def test_edited_vulnerable_line_is_modified_not_hidden():
    base = [_item(10, "subprocess.run(a, shell=True)")]
    head = [_item(10, "subprocess.run(a, shell=True, timeout=3)")]
    result = _compare(base, head)
    assert [f.status for f in result.findings] == [RegressionStatus.MODIFIED]


def test_removed_occurrence_is_fixed_when_another_remains():
    base = [_item(10, "run(a, shell=True)"), _item(30, "run(b, shell=True)")]
    head = [_item(10, "run(a, shell=True)")]
    result = _compare(base, head)
    assert sorted(f.status for f in result.findings) == [
        RegressionStatus.EXISTING,
        RegressionStatus.FIXED,
    ]


def test_identical_alerts_returned_twice_are_deduplicated():
    head = [_item(10, "x"), _item(10, "x")]
    result = _compare([], head)
    assert len(result.findings) == 1


def test_secret_with_high_confidence_is_critical():
    item = _item(
        3,
        'API_KEY = "AKIA..."',
        rule="generic.secrets.security.detected-aws-access-key-id-value",
        metadata={"confidence": "HIGH", "category": "secrets"},
    )
    assert convert_semgrep_finding(item).severity == Severity.CRITICAL
    assert convert_semgrep_finding(item, escalate_secrets=False).severity == Severity.HIGH


def test_secret_with_low_confidence_stays_high():
    item = _item(3, "x", rule="generic.secrets.password", metadata={"confidence": "LOW"})
    assert convert_semgrep_finding(item).severity == Severity.HIGH


def test_truncation_by_max_findings_is_reported():
    items = [_item(i, f"run({i}, shell=True)") for i in range(1, 6)]
    analyzer = SecurityAnalyzer(rules=SecurityRules(max_findings=2), runner=FakeRunner(items, []))
    result = analyzer.analyze({"app.py": "head"})
    assert len(result.findings) == 2
    assert any("max_findings=2" in message for message in result.analysis_errors)


def test_explicit_semgrep_configs_replace_registry_packs():
    rules = SecurityRules(semgrep_configs=["rules/local.yaml"])
    assert rules.configured_rules() == ["rules/local.yaml"]
    assert SecurityRules().configured_rules() == ["config/semgrep/local_rules.yaml"]
