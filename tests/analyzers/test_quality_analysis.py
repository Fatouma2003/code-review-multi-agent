from src.analyzers.quality.analysis import QualityAnalyzer
from src.analyzers.quality.models import QualityThresholds


def test_detects_long_python_function_and_complexity():
    body = "\n".join(f"    if value == {i}:\n        value += 1" for i in range(30))
    source = f"def very_complex(value):\n{body}\n    return value\n"
    analyzer = QualityAnalyzer(
        thresholds=QualityThresholds(max_function_lines=20, max_cyclomatic_complexity=5)
    )
    findings, errors = analyzer.analyze({"sample.py": source}, {"sample.py": "python"})
    categories = {finding.category for finding in findings}
    assert "long_function" in categories
    assert "complexity" in categories
    assert errors == []


def test_ignores_small_function():
    source = "def add(a, b):\n    return a + b\n"
    findings, _ = QualityAnalyzer().analyze({"sample.py": source}, {"sample.py": "python"})
    assert findings == []


def test_reports_parse_errors_without_crashing():
    _, errors = QualityAnalyzer().analyze({"bad.py": "def broken(:\n  pass"}, {"bad.py": "python"})
    assert "bad.py" in errors
