from __future__ import annotations

import inspect
import json
import logging
import re
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from config.settings import Settings
from langgraph.graph import END, START, StateGraph

from src.agents.dependency_agent.agent import DependencyAgent
from src.agents.security_agent.agent import SecurityAgent
from src.agents.synthesizer_agent.agent import SynthesizerAgent
from src.agents.synthesizer_agent.agent import SynthesizerAgent as _SynthesizerAgentClass
from src.agents.synthesizer_agent.facts import build_facts, fallback_report
from src.agents.technical_debt_agent.agent import TechnicalDebtAgent
from src.analyzers.dependency.models import DependencyAnalysisResult, load_rules
from src.analyzers.quality.models import QualityAnalysisResult
from src.analyzers.security.analysis import SecurityAnalyzer
from src.analyzers.security.models import SecurityAnalysisResult, SecurityRules
from src.core.redaction import (
    install_redacting_filter,
    mask_finding_payload,
    mask_secrets,
)
from src.orchestration.state import ReviewState
from src.services.file_alignment import align_base_files, build_rename_map
from src.services.github_service import GitHubService
from src.services.llm_service import LLMError, get_llm

logger = logging.getLogger(__name__)

_DEGRADED_MESSAGE = (
    "Interprétation LLM indisponible ({exc}) : constats déterministes conservés sans explication."
)
# Politique déterministe d'allocation du budget LLM : les agents à plus fort enjeu de constats
# sont financés en premier ; l'allocation est tout-ou-rien par agent pour ne pas laisser un lot
# partiellement interprété. Un agent non financé conserve ses résultats déterministes.
BUDGET_PRIORITY = ("security", "technical_debt", "synthesizer", "dependency")
_AGENT_LABELS = {
    "dependency": "DependencyAgent",
    "technical_debt": "TechnicalDebtAgent",
    "security": "SecurityAgent",
    "synthesizer": "SynthesizerAgent",
}


class ReviewTimeoutError(RuntimeError):
    """Délai global d'analyse dépassé (annulation coopérative entre étapes)."""


def _supported(callable_: Any, **kwargs: Any) -> dict[str, Any]:
    """Ne conserve que les arguments acceptés par `callable_` (compatibilité avec les doublures)."""
    try:
        params = inspect.signature(callable_).parameters
    except (TypeError, ValueError):
        return kwargs
    if any(p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values()):
        return kwargs
    return {key: value for key, value in kwargs.items() if key in params}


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


def _note_degradation(result: Any, field: str, message: str) -> None:
    """Ajoute l'avis de dégradation au résultat (liste `field`), s'il expose ce champ."""
    notes = getattr(result, field, None)
    if isinstance(notes, list) and message not in notes:
        notes.append(message)


def _report_payload(name: str, state: ReviewState, report: dict) -> dict:
    metadata = {
        **state.get("metadata", {}),
        "degraded_agents": list(state.get("degraded_agents", [])),
        "agent_errors": list(state.get("agent_errors", [])),
        "llm_calls": state.get("llm_calls"),
    }
    if name in {"dependency", "synthesis"}:
        return {**metadata, "result": report}
    return {**metadata, **report}


def _minimal_result(agent: str, message: str) -> Any:
    if agent == "dependency":
        return DependencyAnalysisResult(warnings=[message], summary=message)
    if agent == "technical_debt":
        return QualityAnalysisResult(warnings=[message], summary=message)
    return SecurityAnalysisResult(analysis_errors=[message], summary=message)


def _delta(state: ReviewState, field: str, value: str) -> list[str]:
    return [] if value in state.get(field, []) else [value]


def _configure_logging(settings: Settings) -> None:
    level = getattr(logging, str(settings.log_level or "INFO").upper(), None)
    if isinstance(level, int):
        logging.getLogger("src").setLevel(level)
    install_redacting_filter(logging.getLogger("src"))
    install_redacting_filter()


def create_review_graph(settings: Settings | None = None, llm: Any = None):
    settings = settings or Settings()
    _configure_logging(settings)

    llm = llm if llm is not None else get_llm(settings)
    if llm is None:
        raise RuntimeError(
            "Gemini non configure. Verifie GOOGLE_API_KEY et LLM_MODEL."
        )

    # Règles de couches (le fichier peut être vide) et configurations Semgrep éventuelles.
    rules_path = Path(settings.architecture_rules_path)
    dependency_rules = load_rules(rules_path) if rules_path.exists() else None
    semgrep_configs = [c.strip() for c in settings.semgrep_configs.split(",") if c.strip()]
    # Sans configuration explicite, SecurityRules utilise les règles locales hors ligne.
    security_analyzer = SecurityAnalyzer(
        rules=SecurityRules(
            semgrep_configs=semgrep_configs or None,
            max_file_size_kb=max(1, int(settings.max_file_size_kb)),
            semgrep_timeout_seconds=max(1, int(settings.tool_timeout_seconds)),
        )
    )

    # Une seule instance LLM partagée entre les quatre agents (budget thread-safe).
    dependency_agent = DependencyAgent(
        **_supported(DependencyAgent, llm=llm, rules=dependency_rules)
    )
    debt_agent = TechnicalDebtAgent(
        **_supported(
            TechnicalDebtAgent, llm=llm, explain_existing=settings.llm_explain_existing
        )
    )
    security_agent = SecurityAgent(
        **_supported(
            SecurityAgent,
            llm=llm,
            analyzer=security_analyzer,
            explain_existing=settings.llm_explain_existing,
        )
    )
    synthesizer_agent = SynthesizerAgent(
        **_supported(SynthesizerAgent, llm=llm, fallback_on_failure=True, max_retries=1)
    )

    def _check_deadline(state: ReviewState) -> None:
        deadline = state.get("deadline_ts")
        if isinstance(deadline, (int, float)) and time.time() > deadline:
            elapsed = time.time() - float(state.get("started_at", time.time()))
            raise ReviewTimeoutError(
                "Délai global d'analyse dépassé : "
                f"{elapsed:.1f}s écoulées (limite {settings.analysis_timeout_seconds}s). "
                "L'annulation est coopérative entre les étapes ; les appels réseau en cours "
                "restent bornés par leurs propres timeouts."
            )

    def _persist(state: ReviewState, name: str, report: dict) -> None:
        """Sauvegarde immédiate d'un rapport masqué : un échec ultérieur ne fait rien perdre."""
        try:
            output_dir = Path(state.get("output_dir") or settings.reports_dir)
            slug = _pr_slug(state["pr_url"])
            payload = _report_payload(name, state, mask_finding_payload(report))
            _write_json(output_dir / f"{name}_{slug}.json", payload)
        except Exception as exc:  # noqa: BLE001 - la sauvegarde intermédiaire ne doit jamais bloquer
            logger.error(
                "Sauvegarde intermédiaire du rapport %s impossible (type=%s).",
                name,
                type(exc).__name__,
            )

    def _error_entry(agent: str, stage: str, exc: Exception) -> dict[str, str]:
        return {
            "agent": agent,
            "stage": stage,
            "type": type(exc).__name__,
            "message": mask_secrets(str(exc))[:500],
        }

    def _degrade(state: ReviewState, name: str, exc: Exception) -> list[str]:
        if not settings.degrade_on_llm_failure:
            raise exc
        logger.error(
            "Interprétation LLM de l'agent %s impossible, résultats déterministes conservés : %s",
            name,
            mask_secrets(str(exc))[:300],
        )
        return _delta(state, "degraded_agents", name)

    def prepare_pr(state: ReviewState) -> dict:
        _check_deadline(state)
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
        for key in ("oversized_files", "binary_files", "extraction_errors"):
            values = [
                *(prepared.get("base_snapshot", {}) or {}).get(key, []),
                *(prepared.get("head_snapshot", {}) or {}).get(key, []),
            ]
            metadata[key] = values

        renames = build_rename_map(changes)
        metadata["renamed_files"] = renames

        return {
            "metadata": metadata,
            "base_files": prepared["base_files"],
            "head_files": prepared["head_files"],
            "renames": renames,
            "base_files_aligned": align_base_files(prepared["base_files"], renames),
            "changed_files": _build_changed_paths(changes),
        }

    # PHASE 1 : préparation déterministe parallèle, sans appel Gemini.
    def prepare_dependency(state: ReviewState) -> dict:
        _check_deadline(state)
        try:
            result = dependency_agent.prepare(
                base_files=state["base_files"],
                head_files=state["head_files"],
                changed_files=state["changed_files"],
            )
            if hasattr(dependency_agent, "plan_interpretation"):
                batches = dependency_agent.plan_interpretation(result)
            else:
                # Doublure historique sans planification : un appel prévu par défaut.
                batches = [[]]
            return {"dependency_result": result, "dependency_batches": batches}
        except Exception as exc:  # noqa: BLE001 - isolation d'un agent
            message = f"Analyse DependencyAgent indisponible : {exc}"
            logger.error(
                "Préparation de l'agent DependencyAgent échouée (type=%s).",
                type(exc).__name__,
            )
            return {
                "dependency_result": _minimal_result("dependency", message),
                "dependency_batches": [],
                "failed_agents": _delta(state, "failed_agents", "dependency"),
                "degraded_agents": _delta(state, "degraded_agents", "dependency"),
                "agent_errors": [_error_entry("dependency", "prepare", exc)],
            }

    def prepare_debt(state: ReviewState) -> dict:
        _check_deadline(state)
        try:
            result = debt_agent.prepare(
                base_files=state.get("base_files_aligned", state["base_files"]),
                head_files=state["head_files"],
                changed_files=state["changed_files"],
            )
            batches = debt_agent.plan_interpretation(result)
            return {"debt_result": result, "debt_batches": batches}
        except Exception as exc:  # noqa: BLE001 - isolation d'un agent
            message = f"Analyse TechnicalDebtAgent indisponible : {exc}"
            logger.error(
                "Préparation de l'agent TechnicalDebtAgent échouée (type=%s).",
                type(exc).__name__,
            )
            return {
                "debt_result": _minimal_result("technical_debt", message),
                "debt_batches": [],
                "failed_agents": _delta(state, "failed_agents", "technical_debt"),
                "degraded_agents": _delta(state, "degraded_agents", "technical_debt"),
                "agent_errors": [_error_entry("technical_debt", "prepare", exc)],
            }

    def prepare_security(state: ReviewState) -> dict:
        _check_deadline(state)
        try:
            result = security_agent.prepare(
                base_files=state.get("base_files_aligned", state["base_files"]),
                head_files=state["head_files"],
                changed_files=state["changed_files"],
            )
            analysis_errors = list(getattr(result, "analysis_errors", []) or [])
            unavailable = [
                str(err)
                for err in analysis_errors
                if "indisponible" in str(err).lower() or "introuvable" in str(err).lower()
            ]
            if unavailable:
                message = "Analyse SecurityAgent indisponible : " + "; ".join(unavailable)
                _note_degradation(result, "warnings", message)
                result.summary = f"{result.summary} {message}".strip()
                return {
                    "security_result": result,
                    "security_batches": [],
                    "failed_agents": _delta(state, "failed_agents", "security"),
                    "degraded_agents": _delta(state, "degraded_agents", "security"),
                    "agent_errors": [
                        {
                            "agent": "security",
                            "stage": "prepare",
                            "type": "SecurityUnavailable",
                            "message": mask_secrets(message)[:500],
                        }
                    ],
                }
            if hasattr(security_agent, "plan_interpretation"):
                batches = security_agent.plan_interpretation(result)
            else:
                batches = [[]]
            return {"security_result": result, "security_batches": batches}
        except Exception as exc:  # noqa: BLE001 - isolation d'un agent
            message = f"Analyse SecurityAgent indisponible : {exc}"
            logger.error(
                "Préparation de l'agent SecurityAgent échouée (type=%s).",
                type(exc).__name__,
            )
            return {
                "security_result": _minimal_result("security", message),
                "security_batches": [],
                "failed_agents": _delta(state, "failed_agents", "security"),
                "degraded_agents": _delta(state, "degraded_agents", "security"),
                "agent_errors": [_error_entry("security", "prepare", exc)],
            }

    def join_prepare(state: ReviewState) -> dict:
        _check_deadline(state)
        return {}

    def check_global_budget(state: ReviewState) -> dict:
        _check_deadline(state)
        failed = set(state.get("failed_agents", []))

        dependency_calls = 0
        if "dependency" not in failed:
            if "dependency_batches" in state:
                dependency_calls = len(state.get("dependency_batches") or [])
            elif hasattr(dependency_agent, "required_calls"):
                dependency_calls = int(dependency_agent.required_calls(state["dependency_result"]))
            else:
                dependency_calls = 1
        debt_calls = 0
        if "technical_debt" not in failed:
            debt_calls = int(debt_agent.required_calls(state.get("debt_batches") or []))
        security_calls = 0
        if "security" not in failed:
            if hasattr(security_agent, "plan_interpretation"):
                security_calls = int(
                    security_agent.required_calls(state.get("security_batches") or [])
                )
            else:
                security_calls = int(security_agent.required_calls(state["security_result"]))
        synthesizer_calls = 1

        required_by_agent = {
            "dependency": dependency_calls,
            "technical_debt": debt_calls,
            "security": security_calls,
            "synthesizer": synthesizer_calls,
        }
        available = max(0, int(getattr(llm, "max_calls", 0)) - int(getattr(llm, "calls", 0)))

        remaining = available
        funded: list[str] = []
        unfunded: list[str] = []
        for name in BUDGET_PRIORITY:
            needed = required_by_agent[name]
            if needed <= 0:
                continue
            if needed <= remaining:
                funded.append(name)
                remaining -= needed
            else:
                unfunded.append(name)

        funded_total = sum(required_by_agent[name] for name in funded)
        if funded_total > 0:
            try:
                llm.reserve_initial_calls(funded_total)
            except LLMError as exc:
                logger.error("Réservation du budget LLM impossible : %s", exc)
                unfunded = [n for n in BUDGET_PRIORITY if required_by_agent[n] > 0]
                funded = []
                funded_total = 0

        if unfunded:
            logger.warning(
                "Budget LLM insuffisant (%s disponible(s)) : agents non financés=%s.",
                available,
                unfunded,
            )

        return {
            "llm_funded_agents": funded,
            "budget_unfunded_agents": unfunded,
            "budget_plan": {
                "required_by_agent": required_by_agent,
                "available": available,
                "funded": funded,
                "unfunded": unfunded,
                "reserved": funded_total,
                "priority": list(BUDGET_PRIORITY),
            },
        }

    # PHASE 2 : interprétation parallèle, chaque branche écrit sa propre clé.
    def _agent_status(name: str, state: ReviewState, extra: dict[str, Any]) -> str:
        degraded = state.get("degraded_agents", []) + extra.get("degraded_agents", [])
        return "degraded" if name in degraded else "ok"

    def _interpret_agent(
        state: ReviewState,
        *,
        name: str,
        result_key: str,
        report_key: str,
        report_name: str,
        note_field: str,
        run,
    ) -> dict:
        _check_deadline(state)
        result = state[result_key]
        started = time.perf_counter()
        extra_updates: dict[str, Any] = {}

        if name in state.get("failed_agents", []):
            logger.info(
                "Agent %s non exécuté (préparation échouée) : rapport minimal conservé.", name
            )
        elif name in state.get("budget_unfunded_agents", []):
            message = (
                f"Interprétation LLM de {_AGENT_LABELS[name]} non financée : budget insuffisant. "
                "Constat déterministe conservé sans explication."
            )
            _note_degradation(result, note_field, message)
            extra_updates["degraded_agents"] = _delta(state, "degraded_agents", name)
        else:
            try:
                result = run(result)
            except Exception as exc:  # noqa: BLE001
                degraded_delta = _degrade(state, name, exc)
                _note_degradation(result, note_field, _DEGRADED_MESSAGE.format(exc=exc))
                extra_updates["degraded_agents"] = degraded_delta
                extra_updates["agent_errors"] = [_error_entry(name, "interpret", exc)]

        report = mask_finding_payload(_to_dict(result))
        _persist(state, report_name, report)
        logger.info(
            "Agent %s terminé : statut=%s, durée=%.3fs, constats=%s.",
            name,
            _agent_status(name, state, extra_updates),
            time.perf_counter() - started,
            len(report.get("findings", [])) if isinstance(report, dict) else "n/a",
        )
        return {report_key: report, **extra_updates}

    def interpret_dependency(state: ReviewState) -> dict:
        return _interpret_agent(
            state,
            name="dependency",
            result_key="dependency_result",
            report_key="dependency_report",
            report_name="dependency",
            note_field="warnings",
            run=lambda result: dependency_agent.interpret(
                result,
                **_supported(
                    dependency_agent.interpret,
                    planned_batches=state.get("dependency_batches"),
                ),
            ),
        )

    def interpret_debt(state: ReviewState) -> dict:
        return _interpret_agent(
            state,
            name="technical_debt",
            result_key="debt_result",
            report_key="debt_report",
            report_name="debt",
            note_field="warnings",
            run=lambda result: debt_agent.interpret(
                result, planned_batches=state.get("debt_batches")
            ),
        )

    def interpret_security(state: ReviewState) -> dict:
        return _interpret_agent(
            state,
            name="security",
            result_key="security_result",
            report_key="security_report",
            report_name="security",
            note_field="analysis_errors",
            run=lambda result: security_agent.interpret(
                result,
                **_supported(
                    security_agent.interpret,
                    planned_batches=state.get("security_batches"),
                ),
            ),
        )

    def _deterministic_synthesis(state: ReviewState, reason: str) -> dict:
        facts = build_facts(
            state["dependency_report"],
            state["debt_report"],
            state["security_report"],
            state.get("metadata", {}),
        )
        report = fallback_report(facts, reason)
        _SynthesizerAgentClass._validate_business_rules(report)
        return report

    def run_synthesis(state: ReviewState) -> dict:
        _check_deadline(state)
        state = {**state, "llm_calls": getattr(llm, "calls", None)}
        started = time.perf_counter()
        unfunded = "synthesizer" in state.get("budget_unfunded_agents", [])
        if unfunded:
            result = _deterministic_synthesis(
                state, "Budget LLM insuffisant : synthèse déterministe sans appel LLM."
            )
        else:
            try:
                result = synthesizer_agent.run(
                    **_supported(
                        synthesizer_agent.run,
                        dependency_report=state["dependency_report"],
                        debt_report=state["debt_report"],
                        security_report=state["security_report"],
                        metadata=state.get("metadata", {}),
                    )
                )
            except Exception as exc:  # noqa: BLE001 - repli contrôlé
                if not settings.degrade_on_llm_failure:
                    raise
                masked_error = mask_secrets(str(exc))
                logger.error("Synthèse LLM impossible, repli déterministe : %s", masked_error)
                result = _deterministic_synthesis(
                    state,
                    f"Synthèse LLM indisponible ({masked_error}) : repli déterministe.",
                )
        calls = getattr(llm, "calls", None)
        result = mask_finding_payload(result)
        _persist({**state, "llm_calls": calls}, "synthesis", result)
        logger.info(
            "Synthèse terminée : décision=%s, risque=%s, durée=%.3fs, llm_calls=%s.",
            result.get("decision") if isinstance(result, dict) else "n/a",
            result.get("risk_level") if isinstance(result, dict) else "n/a",
            time.perf_counter() - started,
            calls,
        )
        return {"synthesis_report": result, "llm_calls": calls}

    def save_reports(state: ReviewState) -> dict:
        _check_deadline(state)
        output_dir = Path(state.get("output_dir") or settings.reports_dir)
        slug = _pr_slug(state["pr_url"])
        reports = {
            "dependency": mask_finding_payload(
                _report_payload("dependency", state, state["dependency_report"])
            ),
            "debt": mask_finding_payload(
                _report_payload("debt", state, state["debt_report"])
            ),
            "security": mask_finding_payload(
                _report_payload("security", state, state["security_report"])
            ),
            "synthesis": mask_finding_payload(
                _report_payload("synthesis", state, state["synthesis_report"])
            ),
        }

        paths = {}
        for name, report in reports.items():
            report_path = output_dir / f"{name}_{slug}.json"
            _write_json(report_path, report)
            paths[name] = str(report_path.resolve())

        synthesis = state.get("synthesis_report", {})
        metadata = state.get("metadata", {})
        started_at = float(state.get("started_at", time.time()))
        degraded = list(state.get("degraded_agents", []))
        errors = list(state.get("agent_errors", []))
        index = {
            "review_id": f"{slug}_{int(started_at)}",
            "pr_url": state["pr_url"],
            "generated_at": datetime.now(UTC).isoformat(),
            "status": "completed_with_degradation" if (degraded or errors) else "completed",
            "decision": synthesis.get("decision"),
            "risk_level": synthesis.get("risk_level"),
            "agents_executed": ["dependency", "technical_debt", "security", "synthesizer"],
            "degraded_agents": degraded,
            "agent_errors": errors,
            "errors": errors,
            "budget_unfunded_agents": list(state.get("budget_unfunded_agents", [])),
            "budget_plan": state.get("budget_plan", {}),
            "llm_calls": state.get("llm_calls", getattr(llm, "calls", None)),
            "report_paths": paths,
            "coverage": synthesis.get("agent_coverage", []),
            "limitations": synthesis.get("limitations", []),
            "repository": metadata.get("repository"),
            "base_commit": metadata.get("base_commit"),
            "head_commit": metadata.get("head_commit"),
            "duration_seconds": round(time.time() - started_at, 3),
            "source_files": {
                "base": metadata.get("source_files_base"),
                "head": metadata.get("source_files_head"),
            },
            "changed_files_count": metadata.get("changed_files_count"),
            "skipped_inputs": {
                "oversized_files": metadata.get("oversized_files", []),
                "binary_files": metadata.get("binary_files", []),
                "extraction_errors": metadata.get("extraction_errors", []),
            },
        }
        index_path = output_dir / f"review_{slug}.json"
        _write_json(index_path, index)

        logger.info(
            "Revue %s terminée : durée=%.3fs, llm_calls=%s, dégradés=%s, erreurs=%s, "
            "constats=(dep=%s, dette=%s, sécu=%s), décision=%s.",
            index["review_id"],
            index["duration_seconds"],
            index["llm_calls"],
            degraded,
            len(errors),
            len(state["dependency_report"].get("findings", [])),
            len(state["debt_report"].get("findings", [])),
            len(state["security_report"].get("findings", [])),
            synthesis.get("decision"),
        )

        return {
            "report_paths": paths,
            "review_index_path": str(index_path.resolve()),
            "review_index": index,
        }

    graph = StateGraph(ReviewState)

    graph.add_node("prepare_pr", prepare_pr)
    graph.add_node("prepare_dependency", prepare_dependency)
    graph.add_node("prepare_debt", prepare_debt)
    graph.add_node("prepare_security", prepare_security)
    graph.add_node("join_prepare", join_prepare)
    graph.add_node("check_global_budget", check_global_budget)
    graph.add_node("interpret_dependency", interpret_dependency)
    graph.add_node("interpret_debt", interpret_debt)
    graph.add_node("interpret_security", interpret_security)
    graph.add_node("synthesizer_agent", run_synthesis)
    graph.add_node("save_reports", save_reports)

    graph.add_edge(START, "prepare_pr")
    graph.add_edge("prepare_pr", "prepare_dependency")
    graph.add_edge("prepare_pr", "prepare_debt")
    graph.add_edge("prepare_pr", "prepare_security")
    graph.add_edge("prepare_dependency", "join_prepare")
    graph.add_edge("prepare_debt", "join_prepare")
    graph.add_edge("prepare_security", "join_prepare")
    graph.add_edge("join_prepare", "check_global_budget")
    graph.add_edge("check_global_budget", "interpret_dependency")
    graph.add_edge("check_global_budget", "interpret_debt")
    graph.add_edge("check_global_budget", "interpret_security")
    graph.add_edge("interpret_dependency", "synthesizer_agent")
    graph.add_edge("interpret_debt", "synthesizer_agent")
    graph.add_edge("interpret_security", "synthesizer_agent")
    graph.add_edge("synthesizer_agent", "save_reports")
    graph.add_edge("save_reports", END)

    return graph.compile()


def run_full_review(
    pr_url: str,
    workspace_name: str | None = None,
    output_dir: str | None = None,
    llm: Any = None,
    max_llm_calls: int | None = None,
) -> dict:
    """`llm` : instance à utiliser à la place de Gemini (ex. OfflineLLM pour 0 appel).
    `max_llm_calls` : plafond d'appels LLM pour cette revue (protège un quota gratuit)."""
    settings = Settings()
    if max_llm_calls is not None:
        settings.llm_max_calls_per_analysis = max_llm_calls

    started = time.time()
    timeout = int(settings.analysis_timeout_seconds or 0)
    initial_state: ReviewState = {
        "pr_url": pr_url,
        "workspace_name": workspace_name,
        "output_dir": output_dir or settings.reports_dir,
        "degraded_agents": [],
        "agent_errors": [],
        "failed_agents": [],
        "budget_unfunded_agents": [],
        "report_paths": {},
        "started_at": started,
        "deadline_ts": started + timeout if timeout > 0 else None,
    }
    graph = create_review_graph(settings, llm=llm)
    return graph.invoke(initial_state)
