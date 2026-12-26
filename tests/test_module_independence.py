"""Les modules de datasets/évaluation et le workflow de revue des PR sont indépendants."""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def loaded_modules(import_statement: str, prefixes: tuple[str, ...]) -> list[str]:
    code = (
        f"import sys; {import_statement}; "
        f"print('\\n'.join(sorted(m for m in sys.modules if m.startswith({prefixes!r}))))"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=120
    )
    assert result.returncode == 0, result.stderr
    return [line for line in result.stdout.splitlines() if line]


def test_review_workflow_never_imports_evaluation_or_datasets():
    leaked = loaded_modules("import src.orchestration.workflow", ("src.evaluation", "src.datasets"))
    assert leaked == []


def test_evaluation_and_datasets_do_not_import_the_workflow():
    statement = (
        "import src.datasets.code_reviewer.evaluate, "
        "src.datasets.code_reviewer.evaluate_msg, "
        "src.datasets.code_reviewer.evaluate_cls, "
        "src.datasets.code_reviewer.evaluate_ref, "
        "src.datasets.code_reviewer.refinement, "
        "src.datasets.swe_bench.diagnose, src.datasets.swe_bench.resolution, "
        "src.datasets.swe_bench.harness, src.evaluation.report"
    )
    leaked = loaded_modules(statement, ("src.orchestration", "langgraph", "src.agents"))
    assert leaked == []


def test_agents_do_not_import_datasets():
    leaked = loaded_modules(
        "import src.agents.dependency_agent.agent, src.agents.technical_debt_agent.agent, "
        "src.agents.security_agent.agent, src.agents.synthesizer_agent.agent",
        ("src.evaluation", "src.datasets"),
    )
    assert leaked == []


def test_dataset_pipeline_does_not_import_evaluation_modules():
    leaked = loaded_modules(
        "import src.pipeline.dataset_suite",
        ("src.evaluation", "src.datasets", "src.orchestration", "langgraph"),
    )
    assert leaked == []
