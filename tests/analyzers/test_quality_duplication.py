from src.analyzers.quality.duplication import find_duplicate_blocks


def test_detects_duplicate_block_between_files():
    block = "\n".join(f"    operation_{i} = value + {i}" for i in range(7))
    findings = find_duplicate_blocks({"a.py": block, "b.py": block}, min_lines=6)
    assert len(findings) == 2
    assert {item["file"] for item in findings} == {"a.py", "b.py"}


def test_does_not_report_duplicate_within_one_file():
    block = "\n".join(f"operation_{i} = value + {i}" for i in range(6))
    assert find_duplicate_blocks({"a.py": block + "\n" + block}, min_lines=6) == []


def test_reports_duplicate_only_for_target_file():
    block = "\n".join(f"operation_{i} = value + {i}" for i in range(7))

    findings = find_duplicate_blocks(
        {
            "modified.py": block,
            "unchanged.py": block,
        },
        min_lines=6,
        target_files={"modified.py"},
    )

    assert len(findings) == 1
    assert findings[0]["file"] == "modified.py"
    assert findings[0]["other_files"] == ["unchanged.py"]


def test_empty_targets_produce_no_findings():
    block = "\n".join(f"operation_{i} = value + {i}" for i in range(7))

    findings = find_duplicate_blocks(
        {
            "a.py": block,
            "b.py": block,
        },
        min_lines=6,
        target_files=set(),
    )

    assert findings == []


def test_reports_duplicates_for_both_target_files():
    block = "\n".join(f"operation_{i} = value + {i}" for i in range(7))

    findings = find_duplicate_blocks(
        {
            "a.py": block,
            "b.py": block,
        },
        min_lines=6,
        target_files={"a.py", "b.py"},
    )

    assert len(findings) == 2
    assert {item["file"] for item in findings} == {"a.py", "b.py"}


def test_unchanged_duplicates_do_not_consume_target_findings_limit():
    block = "\n".join(f"operation_{i} = value + {i}" for i in range(7))

    findings = find_duplicate_blocks(
        {
            "a_reference.py": block,
            "b_reference.py": block,
            "target.py": block,
        },
        min_lines=6,
        max_findings=1,
        target_files={"target.py"},
    )

    assert len(findings) == 1
    assert findings[0]["file"] == "target.py"
    assert set(findings[0]["other_files"]) == {
        "a_reference.py",
        "b_reference.py",
    }
