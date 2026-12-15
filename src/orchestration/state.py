from typing import Any, TypedDict


class ReviewState(TypedDict, total=False):
    pr_url: str
    workspace_name: str
    output_dir: str
    metadata: dict[str, Any]
    base_files: dict[str, str]
    head_files: dict[str, str]
    changed_files: set[str]
    dependency_result: Any
    debt_result: Any
    debt_batches: list[list[Any]]
    security_result: Any
    dependency_report: dict[str, Any]
    debt_report: dict[str, Any]
    security_report: dict[str, Any]
    synthesis_report: dict[str, Any]
    report_paths: dict[str, str]
