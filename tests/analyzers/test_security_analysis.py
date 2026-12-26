from src.analyzers.security.analysis import (
    SecurityAnalyzer,
    convert_semgrep_finding,
    detect_language,
    map_category,
    map_severity,
)
from src.analyzers.security.models import SecurityRules
from src.core.schemas import (
    Confidence,
    RegressionStatus,
    Severity,
)


def test_detect_language_supports_multiple_languages():
    assert detect_language("src/app.py") == "python"
    assert detect_language("src/app.ts") == "typescript"
    assert detect_language("src/app.js") == "javascript"
    assert detect_language("src/App.java") == "java"
    assert detect_language("src/main.go") == "go"
    assert detect_language("src/main.rs") == "rust"


def test_detect_language_returns_none_for_unknown_extension():
    assert detect_language("README.md") is None
    assert detect_language("Dockerfile") is None


def test_map_severity():
    assert map_severity("ERROR") == Severity.HIGH
    assert map_severity("WARNING") == Severity.MEDIUM
    assert map_severity("INFO") == Severity.LOW
    assert map_severity(None) == Severity.MEDIUM
    assert map_severity("UNKNOWN") == Severity.MEDIUM


def test_map_category():
    assert map_category("python.hardcoded-secret", {}) == "exposed_secret"
    assert map_category("python.sql-injection", {}) == "injection"
    assert map_category("python.weak-hash", {}) == "cryptography"
    assert map_category("python.unsafe-pickle", {}) == "deserialization"
    assert map_category("python.unsafe-yaml-load", {}) == "deserialization"
    assert map_category("python.auth-bypass", {}) == "authentication"
    assert map_category("python.insecure-config", {}) == "insecure_configuration"
    assert map_category("python.other-rule", {}) == "security"


def make_semgrep_item(**overrides):
    item = {
        "check_id": "python.lang.security.audit.sql-injection",
        "path": "src/app.py",
        "start": {"line": 2, "col": 1},
        "end": {"line": 2, "col": 20},
        "extra": {
            "message": "Possible SQL injection",
            "severity": "ERROR",
            "lines": "cursor.execute(query)",
            "metadata": {
                "category": "security",
                "shortDescription": "SQL injection",
                "fix": "Use parameterized queries.",
            },
        },
    }
    item.update(overrides)
    return item


def test_convert_semgrep_finding_preserves_security_evidence():
    finding = convert_semgrep_finding(make_semgrep_item())

    assert finding is not None
    assert finding.agent == "Reviewer-Sécurité"
    assert finding.language == "python"
    assert finding.file == "src/app.py"
    assert finding.line == 2
    assert finding.end_line == 2
    assert finding.category == "injection"
    assert finding.severity == Severity.HIGH
    assert finding.title == "SQL injection"
    assert finding.description == "Possible SQL injection"
    assert finding.evidence == "cursor.execute(query)"
    assert finding.tool == "Semgrep"
    assert finding.status == RegressionStatus.UNKNOWN
    assert finding.recommendation == "Use parameterized queries."
    assert finding.confidence == Confidence.CONFIRMED
    assert finding.id.startswith("SEC-")


def test_convert_semgrep_finding_uses_source_when_evidence_is_missing():
    source = "first line\ncursor.execute(query)\nthird line"

    finding = convert_semgrep_finding(
        make_semgrep_item(
            extra={
                "message": "Possible SQL injection",
                "severity": "WARNING",
                "lines": "",
                "metadata": {},
            }
        ),
        source=source,
    )

    assert finding is not None
    assert finding.evidence == "cursor.execute(query)"
    assert finding.recommendation.startswith("Examiner le constat")


def test_convert_semgrep_finding_normalizes_windows_path():
    finding = convert_semgrep_finding(
        make_semgrep_item(path=r"src\app.py")
    )

    assert finding is not None
    assert finding.file == "src/app.py"


def test_convert_semgrep_finding_rejects_invalid_items():
    assert convert_semgrep_finding({}) is None

    assert convert_semgrep_finding(
        make_semgrep_item(start={"line": 0})
    ) is None

    assert convert_semgrep_finding(
        make_semgrep_item(path=None)
    ) is None


def test_security_analyzer_normalizes_report():
    class FakeRunner:
        def run(self, files):
            return {
                "results": [
                    make_semgrep_item(),
                    {"invalid": "finding"},
                ],
                "paths": {"scanned": ["src/app.py"]},
                "errors": [],
            }

    analyzer = SecurityAnalyzer(runner=FakeRunner())
    result = analyzer.analyze({
        "src/app.py": "first line\ncursor.execute(query)",
        "src/app.ts": "const value = 1;",
        "README.md": "documentation",
    })

    assert len(result.findings) == 1
    assert result.files_analyzed == 1
    assert result.languages_analyzed == ["python", "typescript"]
    assert result.unsupported_languages == [".md"]
    assert result.analysis_errors == []
    assert result.rules_executed == ["config/semgrep/local_rules.yaml"]
    assert "1 constat(s)" in result.summary


def test_security_analyzer_preserves_semgrep_errors():
    class FakeRunner:
        def run(self, files):
            return {
                "results": [],
                "paths": {"scanned": []},
                "errors": [{"message": "Semgrep warning"}],
            }

    result = SecurityAnalyzer(runner=FakeRunner()).analyze(
        {"src/app.py": "print('hello')"}
    )

    assert result.findings == []
    assert result.analysis_errors == ["Semgrep warning"]
    assert result.files_analyzed == 0


def test_security_analyzer_respects_max_findings():
    class FakeRunner:
        def run(self, files):
            return {
                "results": [
                    make_semgrep_item(
                        path="src/first.py",
                        start={"line": 1},
                    ),
                    make_semgrep_item(
                        path="src/second.py",
                        start={"line": 1},
                    ),
                ],
                "paths": {"scanned": ["src/first.py", "src/second.py"]},
                "errors": [],
            }

    rules = SecurityRules(max_findings=1)
    result = SecurityAnalyzer(
        rules=rules,
        runner=FakeRunner(),
    ).analyze({
        "src/first.py": "unsafe()",
        "src/second.py": "unsafe()",
    })

    assert len(result.findings) == 1
