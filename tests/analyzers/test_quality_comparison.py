
from src.analyzers.quality.analysis import QualityAnalyzer
from src.analyzers.quality.comparison import compare_quality
from src.analyzers.quality.models import QualityThresholds
from src.core.schemas import RegressionStatus


def test_new_finding_is_classified():
    base = {"sample.py": "def short():\n    return 1\n"}
    head_source = (
        "def long_function():\n"
        + "\n".join(f"    value_{i} = {i}" for i in range(60))
        + "\n    return 1\n"
    )
    result = compare_quality(
        base,
        {"sample.py": head_source},
        QualityAnalyzer(thresholds=QualityThresholds(max_function_lines=20)),
        {"sample.py"},
    )
    assert any(item.status == RegressionStatus.NEW for item in result.findings)


def test_fixed_finding_is_reported():
    long_source = (
        "def long_function():\n"
        + "\n".join(f"    value_{i} = {i}" for i in range(60))
        + "\n    return 1\n"
    )
    result = compare_quality(
        {"sample.py": long_source},
        {"sample.py": "def short():\n    return 1\n"},
        QualityAnalyzer(thresholds=QualityThresholds(max_function_lines=20)),
    )
    assert any(item.status == RegressionStatus.FIXED for item in result.findings)


def test_unchanged_files_do_not_generate_findings():
    long_source = (
        "def long_function():\n"
        + "\n".join(f"    value_{i} = {i}" for i in range(60))
        + "\n    return 1\n"
    )

    result = compare_quality(
        {
            "changed.py": "def short():\n    return 1\n",
            "unchanged.py": long_source,
        },
        {
            "changed.py": "def short():\n    return 1\n",
            "unchanged.py": long_source,
        },
        QualityAnalyzer(thresholds=QualityThresholds(max_function_lines=20)),
        {"changed.py"},
    )

    assert all(item.file == "changed.py" for item in result.findings)
    assert not any(
        item.category in {"long_function", "complexity", "large_class"}
        and item.file == "unchanged.py"
        for item in result.findings
    )


def test_unchanged_file_can_be_reference_for_duplication():
    duplicated_block = "\n".join(
        [
            "    alpha = 1",
            "    beta = 2",
            "    gamma = 3",
            "    delta = 4",
            "    epsilon = 5",
            "    zeta = 6",
        ]
    )

    unchanged_source = f"def unchanged():\n{duplicated_block}\n    return 1\n"
    changed_source = f"def changed():\n{duplicated_block}\n    return 2\n"

    result = compare_quality(
        {"unchanged.py": unchanged_source},
        {
            "unchanged.py": unchanged_source,
            "changed.py": changed_source,
        },
        QualityAnalyzer(
            thresholds=QualityThresholds(
                min_duplicate_lines=6,
                max_function_lines=100,
            )
        ),
        {"changed.py"},
    )

    duplication_findings = [
        item for item in result.findings
        if item.category == "code_duplication"
    ]

    assert duplication_findings
    assert all(item.file == "changed.py" for item in duplication_findings)
    assert all(
        "unchanged.py" in item.head_state
        for item in duplication_findings
    )


def test_empty_changed_files_produce_no_findings():
    long_source = (
        "def long_function():\n"
        + "\n".join(f"    value_{i} = {i}" for i in range(60))
        + "\n    return 1\n"
    )

    result = compare_quality(
        {"sample.py": long_source},
        {"sample.py": long_source},
        QualityAnalyzer(thresholds=QualityThresholds(max_function_lines=20)),
        set(),
    )

    assert result.findings == []
    assert result.files_analyzed == 0
    assert result.parse_errors == []


def test_existing_finding_remains_existing():
    long_source = (
        "def long_function():\n"
        + "\n".join(f"    value_{i} = {i}" for i in range(60))
        + "\n    return 1\n"
    )

    result = compare_quality(
        {"sample.py": long_source},
        {"sample.py": long_source},
        QualityAnalyzer(thresholds=QualityThresholds(max_function_lines=20)),
        {"sample.py"},
    )

    assert any(item.status == RegressionStatus.EXISTING for item in result.findings)


def test_added_file_finding_is_classified_as_new():
    long_source = (
        "def long_function():\n"
        + "\n".join(f"    value_{i} = {i}" for i in range(60))
        + "\n    return 1\n"
    )

    result = compare_quality(
        {},
        {"new_file.py": long_source},
        QualityAnalyzer(thresholds=QualityThresholds(max_function_lines=20)),
        {"new_file.py"},
    )

    assert any(
        item.file == "new_file.py" and item.status == RegressionStatus.NEW
        for item in result.findings
    )


def test_deleted_file_finding_is_classified_as_fixed():
    long_source = (
        "def long_function():\n"
        + "\n".join(f"    value_{i} = {i}" for i in range(60))
        + "\n    return 1\n"
    )

    result = compare_quality(
        {"deleted_file.py": long_source},
        {},
        QualityAnalyzer(thresholds=QualityThresholds(max_function_lines=20)),
        {"deleted_file.py"},
    )

    assert any(
        item.file == "deleted_file.py" and item.status == RegressionStatus.FIXED
        for item in result.findings
    )
