"""Non-régression : stabilité de la comparaison BASE/HEAD de la dette technique."""

from src.analyzers.quality.analysis import QualityAnalyzer
from src.analyzers.quality.comparison import compare_quality
from src.analyzers.quality.models import QualityThresholds
from src.core.schemas import RegressionStatus

BLOCK = "\n".join(f"value_{i} = compute({i}) + helper({i})" for i in range(8)) + "\n"


def _analyzer(**kwargs):
    return QualityAnalyzer(thresholds=QualityThresholds(**kwargs))


def _by_status(result):
    out = {}
    for finding in result.findings:
        out.setdefault(finding.status, []).append(finding)
    return out


def test_duplicate_block_shifted_by_inserted_lines_is_not_new_nor_fixed():
    base = {"a.py": BLOCK, "b.py": BLOCK}
    head = {"a.py": "# en-tête\nimport os\nimport sys\n" + BLOCK, "b.py": BLOCK}
    result = compare_quality(base, head, _analyzer(), changed_files={"a.py"})
    statuses = _by_status(result)
    assert RegressionStatus.NEW not in statuses
    assert RegressionStatus.FIXED not in statuses
    assert RegressionStatus.EXISTING in statuses


def test_two_functions_with_same_name_are_both_tracked():
    func = (
        "def _(x):\n"
        + "".join(f"    if x == {i}:\n        x += {i}\n" for i in range(12))
        + "    return x\n"
    )
    source = func + "\n" + func
    analyzer = _analyzer(max_cyclomatic_complexity=5)
    base = {"m.py": func}
    head = {"m.py": source}
    result = compare_quality(base, head, analyzer, changed_files={"m.py"})
    complexity = [f for f in result.findings if f.category == "complexity"]
    assert len(complexity) == 2
    assert len({f.id for f in complexity}) == 2
    assert sorted(f.status for f in complexity) == [RegressionStatus.EXISTING, RegressionStatus.NEW]


def test_methods_with_same_name_in_different_classes_do_not_collide():
    def method(cls):
        body = "".join(f"        if x == {i}:\n            x += 1\n" for i in range(12))
        return f"class {cls}:\n    def run(self, x):\n{body}        return x\n"

    source = method("A") + "\n" + method("B")
    result = compare_quality({}, {"m.py": source}, _analyzer(max_cyclomatic_complexity=5), None)
    titles = sorted(f.title for f in result.findings if f.category == "complexity")
    assert titles == ["Complexité excessive : A.run", "Complexité excessive : B.run"]


def test_lower_metric_is_not_reported_as_aggravated():
    def make(n):
        return "def big():\n" + "".join(f"    x{i} = {i}\n" for i in range(n)) + "    return 1\n"

    analyzer = _analyzer(max_function_lines=10)
    result = compare_quality({"m.py": make(30)}, {"m.py": make(25)}, analyzer, {"m.py"})
    finding = next(f for f in result.findings if f.category == "long_function")
    assert finding.status == RegressionStatus.EXISTING
    assert "amélioration partielle" in finding.description


def test_higher_metric_is_reported_as_modified():
    def make(n):
        return "def big():\n" + "".join(f"    x{i} = {i}\n" for i in range(n)) + "    return 1\n"

    analyzer = _analyzer(max_function_lines=10)
    result = compare_quality({"m.py": make(25)}, {"m.py": make(30)}, analyzer, {"m.py"})
    finding = next(f for f in result.findings if f.category == "long_function")
    assert finding.status == RegressionStatus.MODIFIED


def test_function_moved_down_keeps_existing_status():
    body = (
        "def heavy(x):\n"
        + "".join(f"    if x == {i}:\n        x += 1\n" for i in range(15))
        + "    return x\n"
    )
    analyzer = _analyzer(max_cyclomatic_complexity=5)
    result = compare_quality(
        {"m.py": body}, {"m.py": "import os\n\n\n\n" + body}, analyzer, {"m.py"}
    )
    assert {f.status for f in result.findings if f.category == "complexity"} == {
        RegressionStatus.EXISTING
    }


def test_logical_operator_in_string_is_not_counted():
    from src.analyzers.quality.metrics import extract_declarations
    from src.language_engine.parser import TreeSitterParser

    source = 'def f(x):\n    return "a and b or c" + x\n'
    tree = TreeSitterParser().parse(source, "python")
    functions, _ = extract_declarations(tree.root_node, "python")
    assert functions[0][3] == 1


def test_javascript_arrow_function_is_named_after_its_variable():
    from src.analyzers.quality.metrics import extract_declarations
    from src.language_engine.parser import TreeSitterParser

    tree = TreeSitterParser().parse(
        "const load = () => { if (a && b) { return 1 } };", "javascript"
    )
    functions, _ = extract_declarations(tree.root_node, "javascript")
    assert functions[0][0] == "load"
    assert functions[0][3] == 3
