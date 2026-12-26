from __future__ import annotations

import operator
from typing import Annotated, Any, TypedDict


def merge_dicts(a: dict[str, Any] | None, b: dict[str, Any] | None) -> dict[str, Any]:
    return {**(a or {}), **(b or {})}


class ReviewState(TypedDict, total=False):
    pr_url: str
    workspace_name: str
    output_dir: str
    metadata: dict[str, Any]
    base_files: dict[str, str]
    head_files: dict[str, str]
    changed_files: set[str]
    renames: dict[str, str]
    base_files_aligned: dict[str, str]
    # Champs écrits par des branches parallèles : réducteurs pour ne rien perdre.
    degraded_agents: Annotated[list[str], operator.add]
    agent_errors: Annotated[list[dict[str, str]], operator.add]
    failed_agents: Annotated[list[str], operator.add]
    budget_unfunded_agents: Annotated[list[str], operator.add]
    report_paths: Annotated[dict[str, str], merge_dicts]
    review_index_path: str
    review_index: dict[str, Any]
    llm_calls: int
    started_at: float
    deadline_ts: float | None
    dependency_result: Any
    dependency_batches: list[list[Any]]
    debt_result: Any
    debt_batches: list[list[Any]]
    security_result: Any
    security_batches: list[list[Any]]
    llm_funded_agents: list[str]
    budget_plan: dict[str, Any]
    dependency_report: dict[str, Any]
    debt_report: dict[str, Any]
    security_report: dict[str, Any]
    synthesis_report: dict[str, Any]
