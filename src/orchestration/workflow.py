import json
import re
from pathlib import Path
from typing import Any

from config.settings import Settings
from langgraph.graph import END, START, StateGraph

from src.agents.dependency_agent.agent import DependencyAgent
from src.agents.security_agent.agent import SecurityAgent
from src.agents.synthesizer_agent.agent import SynthesizerAgent
from src.agents.technical_debt_agent.agent import TechnicalDebtAgent
from src.orchestration.state import ReviewState
from src.services.github_service import GitHubService
from src.services.llm_service import get_llm


def _to_dict(result: Any) -> dict:
    if hasattr(result, "model_dump"):
        return result.model_dump(mode="json")
    if isinstance(result, dict):
        return result
    raise TypeError(f"Resultat non supporte : {type(result)}")


def _build_changed_paths(changes: list[dict]) -> set[str]:
    paths = set()
    for item in changes:
        if item.get("filename"):
            paths.add(item["filename"])
        if item.get("previous_filename"):
            paths.add(item["previous_filename"])
    return paths


def _pr_slug(pr_url: str) -> str:
    match = re.search(
        r"github\.com/([^/]+)/([^/]+)/pull/(\d+)",
        pr_url,
    )
    if not match:
        return "pull_request"
    return "_".join(match.groups()).lower()


def _write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )


def create_review_graph(settings: Settings | None = None):
    settings = settings or Settings()

    llm = get_llm(settings)
    if llm is None:
        raise RuntimeError(
            "Gemini non configure. Verifie GOOGLE_API_KEY et LLM_MODEL."
        )

    # Une seule instance LLM partagee entre les quatre agents.
    dependency_agent = DependencyAgent(llm=llm)
    debt_agent = TechnicalDebtAgent(llm=llm)
    security_agent = SecurityAgent(llm=llm)
    synthesizer_agent = SynthesizerAgent(llm=llm)

    def prepare_pr(state: ReviewState) -> dict:
        service = GitHubService(token=settings.github_token)
        try:
            prepared = service.prepare_pull_request(
                pr_url=state["pr_url"],
                workspace_name=state.get("workspace_name"),
            )
        finally:
            service.close()

        changes = prepared.get("git_changed_files", [])
        pr = prepared.get("pr", {})

        metadata = {
            "pull_request": state["pr_url"],
            "repository": pr.get("full_name") or pr.get("repository"),
            "base_commit": prepared["base_sha"],
            "head_commit": prepared["head_sha"],
            "changed_files_count": len(changes),
            "source_files_base": len(prepared["base_files"]),
            "source_files_head": len(prepared["head_files"]),
            "files_by_language": prepared.get("files_by_language", {}),
            "unsupported_files": prepared.get("unsupported_files", []),
        }

        return {
            "metadata": metadata,
            "base_files": prepared["base_files"],
            "head_files": prepared["head_files"],
            "changed_files": _build_changed_paths(changes),
        }

    # PHASE 1 : preparation deterministe, sans appel Gemini.
    def prepare_dependency(state: ReviewState) -> dict:
        result = dependency_agent.prepare(
            base_files=state["base_files"],
            head_files=state["head_files"],
            changed_files=state["changed_files"],
        )
        return {"dependency_result": result}

    def prepare_debt(state: ReviewState) -> dict:
        result = debt_agent.prepare(
            base_files=state["base_files"],
            head_files=state["head_files"],
            changed_files=state["changed_files"],
        )
        batches = debt_agent.plan_interpretation(result)
        return {
            "debt_result": result,
            "debt_batches": batches,
        }

    def prepare_security(state: ReviewState) -> dict:
        result = security_agent.prepare(
            base_files=state["base_files"],
            head_files=state["head_files"],
            changed_files=state["changed_files"],
        )
        return {"security_result": result}

    def check_global_budget(state: ReviewState) -> dict:
        required_by_agent = {
            "dependency": 1,
            "technical_debt": debt_agent.required_calls(
                state["debt_batches"]
            ),
            "security": security_agent.required_calls(
                state["security_result"]
            ),
            "synthesizer": 1,
        }

        required_total = sum(required_by_agent.values())
        available = llm.max_calls - llm.calls

        if required_total > available:
            details = ", ".join(
                f"{name}={count}"
                for name, count in required_by_agent.items()
            )
            raise RuntimeError(
                "Budget Gemini global insuffisant avant interpretation : "
                f"{required_total} appel(s) requis, "
                f"{available} appel(s) disponible(s). "
                f"Detail : {details}. "
                "Aucun agent n'a encore commence son interpretation Gemini."
            )

        # Protege le budget des appels initiaux contre les retries
        # et les appels de correction des agents.
        llm.reserve_initial_calls(required_total)

        return {}

    # PHASE 2 : interpretation, uniquement apres le precontrole.
    def interpret_dependency(state: ReviewState) -> dict:
        result = dependency_agent.interpret(state["dependency_result"])
        return {"dependency_report": _to_dict(result)}

    def interpret_debt(state: ReviewState) -> dict:
        result = debt_agent.interpret(
            state["debt_result"],
            planned_batches=state["debt_batches"],
        )
        return {"debt_report": _to_dict(result)}

    def interpret_security(state: ReviewState) -> dict:
        result = security_agent.interpret(state["security_result"])
        return {"security_report": _to_dict(result)}

    def run_synthesis(state: ReviewState) -> dict:
        result = synthesizer_agent.run(
            dependency_report=state["dependency_report"],
            debt_report=state["debt_report"],
            security_report=state["security_report"],
        )
        return {"synthesis_report": result}

    def save_reports(state: ReviewState) -> dict:
        output_dir = Path(state.get("output_dir", "reports"))
        slug = _pr_slug(state["pr_url"])
        metadata = state["metadata"]

        reports = {
            "dependency": {
                **metadata,
                "result": state["dependency_report"],
            },
            "debt": {
                **metadata,
                **state["debt_report"],
            },
            "security": {
                **metadata,
                **state["security_report"],
            },
            "synthesis": {
                **metadata,
                "result": state["synthesis_report"],
            },
        }

        paths = {}
        for name, report in reports.items():
            report_path = output_dir / f"{name}_{slug}.json"
            _write_json(report_path, report)
            paths[name] = str(report_path.resolve())

        return {"report_paths": paths}

    graph = StateGraph(ReviewState)

    graph.add_node("prepare_pr", prepare_pr)
    graph.add_node("prepare_dependency", prepare_dependency)
    graph.add_node("prepare_debt", prepare_debt)
    graph.add_node("prepare_security", prepare_security)
    graph.add_node("check_global_budget", check_global_budget)
    graph.add_node("interpret_dependency", interpret_dependency)
    graph.add_node("interpret_debt", interpret_debt)
    graph.add_node("interpret_security", interpret_security)
    graph.add_node("synthesizer_agent", run_synthesis)
    graph.add_node("save_reports", save_reports)

    graph.add_edge(START, "prepare_pr")
    graph.add_edge("prepare_pr", "prepare_dependency")
    graph.add_edge("prepare_dependency", "prepare_debt")
    graph.add_edge("prepare_debt", "prepare_security")
    graph.add_edge("prepare_security", "check_global_budget")
    graph.add_edge("check_global_budget", "interpret_dependency")
    graph.add_edge("interpret_dependency", "interpret_debt")
    graph.add_edge("interpret_debt", "interpret_security")
    graph.add_edge("interpret_security", "synthesizer_agent")
    graph.add_edge("synthesizer_agent", "save_reports")
    graph.add_edge("save_reports", END)

    return graph.compile()

def run_full_review(
    pr_url: str,
    workspace_name: str | None = None,
    output_dir: str = "reports",
) -> dict:
    settings = Settings()
    graph = create_review_graph(settings)

    initial_state: ReviewState = {
        "pr_url": pr_url,
        "workspace_name": workspace_name,
        "output_dir": output_dir,
    }

    return graph.invoke(initial_state)
