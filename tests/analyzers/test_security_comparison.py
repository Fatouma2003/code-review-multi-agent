"""Tests de comparaison BASE/HEAD pour l'analyse de sécurité."""

from src.analyzers.security.comparison import compare_security
from src.analyzers.security.models import SecurityAnalysisResult
from src.core.schemas import Finding, RegressionStatus, Severity


def make_finding(finding_id, title, file, evidence):
    return Finding(
        id=finding_id,
        agent="security_agent",
        category="injection",
        severity=Severity.HIGH,
        title=title,
        description="Constat de sécurité de test",
        file=file,
        evidence=evidence,
        tool="semgrep",
    )


class FakeSecurityAnalyzer:
    def __init__(self, base_findings, head_findings):
        self.results = [
            SecurityAnalysisResult(
                findings=base_findings,
                files_analyzed=2,
                languages_analyzed=["python"],
                rules_executed=["p/security-audit"],
            ),
            SecurityAnalysisResult(
                findings=head_findings,
                files_analyzed=2,
                languages_analyzed=["python"],
                rules_executed=["p/security-audit"],
            ),
        ]
        self.index = 0
        self.calls = []

    def analyze(self, files):
        self.calls.append(dict(files))
        result = self.results[self.index]
        self.index += 1
        return result


def test_compare_security_limits_findings_to_changed_files():
    base_findings = [
        make_finding("F1", "SQL injection", "app.py", "execute(query)"),
        make_finding("F2", "Shell execution", "app.py", "shell=False"),
        make_finding("F3", "Hardcoded secret", "old.py", "API_KEY = 'secret'"),
        make_finding("F5", "Untouched issue", "untouched.py", "unsafe()"),
    ]

    head_findings = [
        make_finding("F1", "SQL injection", "app.py", "execute(query)"),
        make_finding("F2", "Shell execution", "app.py", "shell=True"),
        make_finding("F4", "Unsafe deserialization", "app.py", "pickle.loads(data)"),
        make_finding("F6", "Untouched new issue", "untouched.py", "unsafe_new()"),
    ]

    analyzer = FakeSecurityAnalyzer(base_findings, head_findings)

    result = compare_security(
        base_files={
            "app.py": "base app",
            "old.py": "old",
            "untouched.py": "untouched",
        },
        head_files={
            "app.py": "head app",
            "old.py": "old",
            "untouched.py": "untouched",
        },
        analyzer=analyzer,
        changed_files={"app.py"},
    )

    actual = {finding.title: finding.status for finding in result.findings}

    assert actual == {
        "SQL injection": RegressionStatus.EXISTING,
        "Shell execution": RegressionStatus.MODIFIED,
        "Unsafe deserialization": RegressionStatus.NEW,
    }

    assert analyzer.calls == [
        {"app.py": "base app"},
        {"app.py": "head app"},
    ]
    assert result.files_analyzed == 1


def test_added_and_deleted_files_are_scoped_correctly():
    base_findings = [
        make_finding("F1", "Deleted file issue", "removed.py", "unsafe_old()"),
    ]
    head_findings = [
        make_finding("F2", "Added file issue", "added.py", "unsafe_new()"),
    ]

    analyzer = FakeSecurityAnalyzer(base_findings, head_findings)

    result = compare_security(
        base_files={
            "removed.py": "old content",
            "unchanged.py": "same content",
        },
        head_files={
            "added.py": "new content",
            "unchanged.py": "same content",
        },
        analyzer=analyzer,
        changed_files={"removed.py", "added.py"},
    )

    statuses = {finding.title: finding.status for finding in result.findings}

    assert statuses == {
        "Added file issue": RegressionStatus.NEW,
        "Deleted file issue": RegressionStatus.FIXED,
    }
    assert analyzer.calls == [
        {"removed.py": "old content"},
        {"added.py": "new content"},
    ]
    assert result.files_analyzed == 2


def test_empty_changed_files_analyzes_no_files_and_returns_no_findings():
    analyzer = FakeSecurityAnalyzer(
        [make_finding("F1", "Old issue", "app.py", "old()")],
        [make_finding("F2", "New issue", "app.py", "new()")],
    )

    result = compare_security(
        base_files={"app.py": "base"},
        head_files={"app.py": "head"},
        analyzer=analyzer,
        changed_files=set(),
    )

    assert analyzer.calls == [{}, {}]
    assert result.findings == []
    assert result.files_analyzed == 0


def test_none_changed_files_preserves_full_analysis_mode():
    base_findings = [
        make_finding("F1", "Existing issue", "untouched.py", "unsafe()"),
    ]
    head_findings = [
        make_finding("F1", "Existing issue", "untouched.py", "unsafe()"),
        make_finding("F2", "New issue", "app.py", "new_unsafe()"),
    ]

    analyzer = FakeSecurityAnalyzer(base_findings, head_findings)

    result = compare_security(
        base_files={"app.py": "base", "untouched.py": "old"},
        head_files={"app.py": "head", "untouched.py": "new"},
        analyzer=analyzer,
        changed_files=None,
    )

    statuses = {finding.title: finding.status for finding in result.findings}

    assert statuses == {
        "Existing issue": RegressionStatus.EXISTING,
        "New issue": RegressionStatus.NEW,
    }
    assert analyzer.calls == [
        {"app.py": "base", "untouched.py": "old"},
        {"app.py": "head", "untouched.py": "new"},
    ]
    assert result.files_analyzed == 2


def test_changed_paths_are_normalized():
    analyzer = FakeSecurityAnalyzer(
        [],
        [make_finding("F1", "SQL injection", "backend\\app.py", "execute(query)")],
    )

    result = compare_security(
        base_files={"backend/app.py": "base"},
        head_files={"backend/app.py": "head"},
        analyzer=analyzer,
        changed_files={"./backend\\app.py"},
    )

    assert len(result.findings) == 1
    assert result.findings[0].status == RegressionStatus.NEW
    assert analyzer.calls == [
        {"backend/app.py": "base"},
        {"backend/app.py": "head"},
    ]


def test_compare_security_preserves_analysis_metadata():
    analyzer = FakeSecurityAnalyzer([], [])

    result = compare_security(
        base_files={"app.py": ""},
        head_files={"app.py": ""},
        analyzer=analyzer,
    )

    assert result.languages_analyzed == ["python"]
    assert result.rules_executed == ["p/security-audit"]
    assert result.files_analyzed == 1
    assert result.findings == []
