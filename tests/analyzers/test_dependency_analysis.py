"""Tests de l'analyse BASE/HEAD sur des cas contrôlés (cahier des charges, phase 11)."""

import pytest
from src.analyzers.dependency.analysis import analyze_dependencies
from src.analyzers.dependency.models import DependencyRules, load_rules
from src.core.schemas import RegressionStatus, Severity
from src.language_engine.registry import AdapterRegistry, build_default_registry


@pytest.fixture(scope="module")
def registry():
    return build_default_registry()


def by_category(result, category):
    return [f for f in result.findings if f.category == category]


def test_new_circular_dependency_is_detected(registry):
    base = {"pkg/a.py": "import pkg.b\n", "pkg/b.py": "X = 1\n"}
    head = {"pkg/a.py": "import pkg.b\n", "pkg/b.py": "import pkg.a\n"}
    result = analyze_dependencies(base, head, registry)

    [finding] = by_category(result, "circular_dependency")
    assert finding.status == RegressionStatus.NEW and finding.introduced_by_pr
    assert finding.severity == Severity.MEDIUM  # cycle dans un seul dossier
    assert finding.file == "pkg/b.py" and finding.line == 1  # arête introduite par la PR
    assert "pkg/a.py" in finding.evidence and "pkg/b.py" in finding.evidence
    assert result.base_stats.cycles == 0 and result.head_stats.cycles == 1
    assert result.structural_changes["added_edges"] == ["pkg/b.py -> pkg/a.py"]


def test_cross_package_cycle_is_high(registry):
    base = {"api/a.py": "import core.b\n", "core/b.py": "X = 1\n"}
    head = {"api/a.py": "import core.b\n", "core/b.py": "import api.a\n"}
    [finding] = by_category(analyze_dependencies(base, head, registry), "circular_dependency")
    assert finding.severity == Severity.HIGH


def test_existing_cycle_is_not_reported_unless_touched(registry):
    files = {"pkg/a.py": "import pkg.b\n", "pkg/b.py": "import pkg.a\n", "pkg/c.py": "Y = 1\n"}
    untouched = analyze_dependencies(files, {**files, "pkg/c.py": "Y = 2\n"}, registry)
    assert by_category(untouched, "circular_dependency") == []

    touched = analyze_dependencies(files, {**files, "pkg/a.py": "import pkg.b\nZ = 1\n"}, registry)
    [finding] = by_category(touched, "circular_dependency")
    assert finding.status == RegressionStatus.EXISTING and finding.severity == Severity.LOW


def test_fixed_cycle_is_reported_as_fixed(registry):
    base = {"pkg/a.py": "import pkg.b\n", "pkg/b.py": "import pkg.a\n"}
    head = {"pkg/a.py": "import pkg.b\n", "pkg/b.py": "X = 1\n"}
    [finding] = by_category(analyze_dependencies(base, head, registry), "circular_dependency")
    assert finding.status == RegressionStatus.FIXED


RULES = DependencyRules.model_validate(
    {
        "layers": [
            {"name": "controllers", "patterns": ["app/controllers/*"]},
            {"name": "services", "patterns": ["app/services/*"]},
            {"name": "repositories", "patterns": ["app/repositories/*"]},
        ],
        "forbidden": [
            {"from": "controllers", "to": "repositories", "reason": "Passer par un service"}
        ],
    }
)
LAYERED = {
    "app/services/user.py": "import app.repositories.user\n",
    "app/repositories/user.py": "X = 1\n",
}


def test_layer_violation_is_detected_with_configured_rule(registry):
    base = {**LAYERED, "app/controllers/user.py": "import app.services.user\n"}
    head = {
        **LAYERED,
        "app/controllers/user.py": "import app.services.user\nimport app.repositories.user\n",
    }
    result = analyze_dependencies(base, head, registry, RULES)

    [finding] = by_category(result, "architecture_violation")
    assert finding.status == RegressionStatus.NEW
    assert finding.file == "app/controllers/user.py" and finding.line == 2
    assert "controllers -> repositories" in finding.description
    assert "Passer par un service" in finding.description
    assert finding.base_state == "dépendance absente"


def test_no_layer_rules_means_no_violation(registry):
    base = {**LAYERED, "app/controllers/user.py": "X = 1\n"}
    head = {**LAYERED, "app/controllers/user.py": "import app.repositories.user\n"}
    assert by_category(analyze_dependencies(base, head, registry), "architecture_violation") == []


def test_allowed_mode_flags_unlisted_dependencies(registry):
    rules = DependencyRules.model_validate(
        {
            **RULES.model_dump(by_alias=True),
            "forbidden": [],
            "allowed": {"controllers": ["services"]},
        }
    )
    base = {**LAYERED, "app/controllers/user.py": "X = 1\n"}
    head = {**LAYERED, "app/controllers/user.py": "import app.repositories.user\n"}
    [finding] = by_category(
        analyze_dependencies(base, head, registry, rules), "architecture_violation"
    )
    assert (
        finding.status == RegressionStatus.NEW
        and "ne peut dépendre que de services" in finding.description
    )


def test_fixed_layer_violation(registry):
    base = {**LAYERED, "app/controllers/user.py": "import app.repositories.user\n"}
    head = {**LAYERED, "app/controllers/user.py": "import app.services.user\n"}
    [finding] = by_category(
        analyze_dependencies(base, head, registry, RULES), "architecture_violation"
    )
    assert finding.status == RegressionStatus.FIXED


def test_deleted_file_still_imported_is_a_regression(registry):
    base = {"main.py": "import util\n", "util.py": "X = 1\n"}
    head = {"main.py": "import util\n"}
    [finding] = by_category(analyze_dependencies(base, head, registry), "broken_dependency")
    assert finding.severity == Severity.HIGH and finding.file == "main.py"


def test_deleted_file_with_updated_importer_is_not_flagged(registry):
    base = {"main.py": "import util\n", "util.py": "X = 1\n"}
    head = {"main.py": "X = 2\n"}
    assert by_category(analyze_dependencies(base, head, registry), "broken_dependency") == []


def test_forbidden_external_import(registry):
    rules = DependencyRules(forbidden_imports=["requests"])
    base = {"a.py": "import os\n"}
    head = {"a.py": "import os\nimport requests.adapters\n"}
    result = analyze_dependencies(base, head, registry, rules)
    [finding] = by_category(result, "forbidden_dependency")
    assert finding.status == RegressionStatus.NEW and finding.line == 2
    assert result.new_external_modules == ["requests.adapters"]


def test_high_coupling_threshold_crossing(registry):
    rules = DependencyRules(fan_out_warning=3)
    modules = {f"m{i}.py": "X = 1\n" for i in range(3)}
    base = {**modules, "hub.py": "import m0\n"}
    head = {**modules, "hub.py": "import m0\nimport m1\nimport m2\n"}
    [finding] = by_category(analyze_dependencies(base, head, registry, rules), "high_coupling")
    assert finding.status == RegressionStatus.NEW and finding.head_state == "fan_out=3"


def test_impact_lists_dependents_of_changed_files(registry):
    base = {"core.py": "X = 1\n", "a.py": "import core\n", "b.py": "import a\n", "c.py": "Z = 1\n"}
    head = {**base, "core.py": "X = 2\n"}
    result = analyze_dependencies(base, head, registry)
    assert result.impact.changed_files == ["core.py"]
    assert result.impact.direct_dependents == ["a.py"]
    assert result.impact.transitive_dependents == 2  # a.py et b.py


def test_harmless_change_produces_no_regression(registry):
    base = {"a.py": "import b\n", "b.py": "X = 1\n"}
    head = {"a.py": "import b\nY = 2\n", "b.py": "X = 1\n"}
    result = analyze_dependencies(base, head, registry)
    assert [f for f in result.findings if f.status == RegressionStatus.NEW] == []
    assert "0 régression" in result.summary


def test_multi_language_project(registry):
    base = {"web/app.ts": "export const a = 1;\n", "svc/Main.java": "class Main {}\n"}
    head = {
        "web/app.ts": "import { b } from './b';\n",
        "web/b.ts": "import { a } from './app';\n",
        "svc/Main.java": "class Main {}\n",
    }
    result = analyze_dependencies(base, head, registry)
    [finding] = by_category(result, "circular_dependency")
    assert finding.language == "typescript" and finding.status == RegressionStatus.NEW


def test_unsupported_language_is_reported_not_invented():
    head = {"a.py": "import b\n", "b.py": "X = 1\n", "notes.md": "# doc\n"}
    result = analyze_dependencies(head, head, AdapterRegistry())
    assert result.unsupported_languages == {"python": ["a.py", "b.py"]}
    assert result.findings == [] and result.head_stats.files == 0


def test_syntax_error_and_large_file_do_not_stop_analysis(registry):
    head = {"bad.py": "def (:\n", "ok.py": "import bad\n", "big.py": "X = 1\n" * 100}
    result = analyze_dependencies(head, head, registry, max_file_bytes=200)
    assert any("bad.py" in w for w in result.warnings)
    assert result.skipped_files == ["big.py"]
    assert result.head_stats.files == 2


def test_result_is_reproducible_and_traceable(registry):
    base = {"pkg/a.py": "import pkg.b\n", "pkg/b.py": "X = 1\n"}
    head = {"pkg/a.py": "import pkg.b\n", "pkg/b.py": "import pkg.a\n"}
    first = analyze_dependencies(base, head, registry)
    second = analyze_dependencies(base, head, registry)
    assert [f.id for f in first.findings] == [f.id for f in second.findings]
    assert first.findings[0].tool and "networkx" in first.tool_versions


def test_load_rules_defaults_and_yaml(tmp_path):
    assert load_rules(None).layers == []
    assert load_rules(tmp_path / "missing.yaml").fan_out_warning == 15
    rules_file = tmp_path / "rules.yaml"
    rules_file.write_text("layers:\n  - {name: ui, patterns: ['ui/*']}\nfan_out_warning: 5\n")
    rules = load_rules(rules_file)
    assert rules.layers[0].name == "ui" and rules.fan_out_warning == 5


def test_known_unsupported_language_is_reported(registry):
    base = {"src/Parser.kt": "class Parser"}
    head = {"src/Parser.kt": "class Parser { fun parse() = Unit }"}
    result = analyze_dependencies(base, head, registry)
    assert "Kotlin" in result.unsupported_languages
    assert "src/Parser.kt" in result.unsupported_languages["Kotlin"]
