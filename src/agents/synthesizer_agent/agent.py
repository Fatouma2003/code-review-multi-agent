
import json
import logging
import re
from collections.abc import Mapping
from typing import Any

from .facts import (
    ACTIVE_STATUSES,
    DECISION_ORDER,
    RISK_ORDER,
    SEVERITY_ORDER,
    STATUS_PRIORITY,
    Facts,
    build_facts,
    compact_reports,
    correlated_from_sources,
    decision_floor,
    evidence_with_location,
    fallback_report,
    max_by,
    risk_floor,
)
from .prompts import SYSTEM_PROMPT, USER_PROMPT_TEMPLATE
from .schemas import SynthesisReport

logger = logging.getLogger(__name__)

# Taille maximale (caractères) des rapports insérés dans le prompt ; au-delà, la vue est réduite.
MAX_PROMPT_REPORT_CHARS = 60000
DEFAULT_MAX_OUTPUT_TOKENS = 5000


class SynthesizerAgentError(RuntimeError):
    """Error during global report synthesis."""


class SynthesizerAgent:
    """Combines and interprets the reports from the three previous agents."""

    REQUIRED_AGENTS = {
        "dependency": {
            "dependency",
            "dependency_agent",
            "analyste-dependances",
        },
        "technical_debt": {
            "technical_debt",
            "technical_debt_agent",
            "dette-technique",
        },
        "security": {
            "security",
            "security_agent",
            "reviewer-securite",
        },
    }

    VALID_STATUSES = {"new", "modified", "existing", "fixed"}
    INCOMPLETE_COVERAGE_STATUSES = {
        "partial",
        "incomplete",
        "failed",
        "error",
        "not_started",
        "skipped",
    }

    def __init__(
        self,
        llm: Any,
        *,
        fallback_on_failure: bool = False,
        max_retries: int = 0,
    ):
        """
        fallback_on_failure : si le LLM échoue ou produit une synthèse invalide, retourne une
            synthèse déterministe (décision minimale imposée par les faits) au lieu de lever
            une erreur. Désactivé par défaut pour conserver le comportement historique.
        max_retries : nombre de nouvelles demandes de correction adressées au LLM après une
            réponse invalide (appels « conditionnels » : ils ne consomment que le budget libre).
        """
        if llm is None:
            raise SynthesizerAgentError(
                "A language model is required to run the synthesizer."
            )
        if not callable(getattr(llm, "complete", None)):
            raise SynthesizerAgentError(
                "The supplied LLM must expose a complete() method."
            )
        self.llm = llm
        self.fallback_on_failure = fallback_on_failure
        self.max_retries = max(0, max_retries)

    @property
    def _max_output_tokens(self) -> int:
        limit = getattr(self.llm, "max_output_tokens", None)
        return limit if isinstance(limit, int) and limit > 0 else DEFAULT_MAX_OUTPUT_TOKENS

    @staticmethod
    def _serialize_report(report: Any, name: str) -> str:
        if hasattr(report, "model_dump"):
            report = report.model_dump(mode="json")

        if not isinstance(report, dict):
            raise SynthesizerAgentError(
                f"Report {name} must be a dictionary or a Pydantic model."
            )

        return json.dumps(report, ensure_ascii=False, default=str)

    @staticmethod
    def _extract_json(raw: str) -> str:
        if not isinstance(raw, str) or not raw.strip():
            raise SynthesizerAgentError("Gemini returned an empty response.")

        content = raw.strip()
        content = re.sub(r"^```(?:json)?\s*", "", content, flags=re.IGNORECASE)
        content = re.sub(r"\s*```$", "", content)
        start = content.find("{")
        end = content.rfind("}")

        if start < 0 or end <= start:
            raise SynthesizerAgentError(
                "Gemini response does not contain a valid JSON object."
            )

        return content[start:end + 1]

    @classmethod
    def _validate_business_rules(cls, report: dict) -> None:
        """Validate objective consistency rules after Pydantic validation."""

        findings = report["correlated_findings"]

        # 1. Every finding must have a recognized lifecycle status.
        invalid_statuses = sorted({
            str(item["status"]).strip().lower()
            for item in findings
            if str(item["status"]).strip().lower() not in cls.VALID_STATUSES
        })
        if invalid_statuses:
            raise SynthesizerAgentError(
                "Invalid finding status values: "
                + ", ".join(invalid_statuses)
            )

        # 2. All counters must match the actual synthesized findings.
        actual_counts = {
            status: sum(
                1 for item in findings
                if str(item["status"]).strip().lower() == status
            )
            for status in cls.VALID_STATUSES
        }

        expected_counts = {
            "new": report["new_findings"],
            "modified": report["modified_findings"],
            "existing": report["existing_findings"],
            "fixed": report["fixed_findings"],
        }

        if report["total_findings"] != len(findings):
            raise SynthesizerAgentError(
                "Counter inconsistency: total_findings must equal "
                "the number of correlated_findings."
            )

        for status, expected in expected_counts.items():
            actual = actual_counts[status]
            if expected != actual:
                raise SynthesizerAgentError(
                    f"Counter inconsistency for {status}: "
                    f"expected {actual}, received {expected}."
                )

        if report["total_findings"] != sum(expected_counts.values()):
            raise SynthesizerAgentError(
                "Counter inconsistency: total_findings must equal "
                "new + modified + existing + fixed."
            )

        # 3. The coverage must represent all three required agents.
        coverage = report["agent_coverage"]
        covered_agents = set()

        for item in coverage:
            agent_name = str(item["agent"]).strip().lower()
            matched = False

            for canonical_name, aliases in cls.REQUIRED_AGENTS.items():
                if agent_name in aliases:
                    covered_agents.add(canonical_name)
                    matched = True
                    break

            if not matched:
                raise SynthesizerAgentError(
                    f"Unknown agent in coverage: {item['agent']}."
                )

        missing_agents = set(cls.REQUIRED_AGENTS) - covered_agents
        if missing_agents:
            raise SynthesizerAgentError(
                "Missing agent coverage: " + ", ".join(sorted(missing_agents))
            )

        if len(covered_agents) != len(coverage):
            raise SynthesizerAgentError(
                "Duplicate agent entries detected in agent_coverage."
            )

        # 4. An incomplete agent analysis cannot support an acceptable decision.
        incomplete_agents = [
            item["agent"]
            for item in coverage
            if str(item["status"]).strip().lower()
            in cls.INCOMPLETE_COVERAGE_STATUSES
        ]

        # Unknown coverage statuses are also treated conservatively.
        completed_statuses = {"completed", "complete", "success", "succeeded"}
        uncertain_agents = [
            item["agent"]
            for item in coverage
            if str(item["status"]).strip().lower() not in completed_statuses
            and str(item["status"]).strip().lower()
            not in cls.INCOMPLETE_COVERAGE_STATUSES
        ]

        if report["decision"] == "acceptable" and (
            incomplete_agents or uncertain_agents
        ):
            affected = incomplete_agents + uncertain_agents
            raise SynthesizerAgentError(
                "Decision 'acceptable' is forbidden because agent coverage "
                "is incomplete or uncertain: " + ", ".join(affected)
            )

        # 5. High and critical NEW/MODIFIED findings cannot be accepted.
        blocking_findings = [
            item
            for item in findings
            if str(item["status"]).strip().lower() in {"new", "modified"}
            and str(item["severity"]).strip().lower() in {"high", "critical"}
        ]

        if report["decision"] == "acceptable" and blocking_findings:
            details = [
                f"{item['severity']} - {item['title']}"
                for item in blocking_findings
            ]
            raise SynthesizerAgentError(
                "Decision 'acceptable' conflicts with high or critical "
                "new/modified findings: " + "; ".join(details)
            )

    @classmethod
    def _canonical_agent(cls, name: Any) -> str | None:
        lowered = str(name).strip().lower()
        for canonical, aliases in cls.REQUIRED_AGENTS.items():
            if lowered in aliases:
                return canonical
        return None

    def reconcile(self, report: dict, facts: Facts) -> tuple[dict, list[str]]:
        """Recale la synthèse du LLM sur les faits des rapports sources (jamais l'inverse).

        - gravité et statut d'un constat corrélé = ceux de ses constats sources (via finding_ids) ;
        - tout constat NEW/MODIFIED de gravité >= medium omis par le LLM est ajouté tel quel ;
        - couverture (statut, nombre de constats, fichiers) recalée sur les rapports ;
        - décision et risque ne peuvent pas être inférieurs aux planchers déterministes ;
        - compteurs recalculés à partir de la liste finale.
        """
        notes: list[str] = []
        sources = facts.all_findings()
        by_id = {item.id: item for item in sources if item.id}
        correlated_in = [dict(item) for item in report["correlated_findings"]]
        correlated: list[dict] = []
        dropped = 0

        for item in correlated_in:
            ids = item.get("finding_ids") or []
            linked = [by_id[i] for i in ids if i in by_id]
            if not linked and not ids:
                # Rattachement de secours par titre + fichier exacts lorsque le LLM omet les IDs.
                title = str(item.get("title", "")).strip().lower()
                files = {str(f) for f in item.get("files", [])}
                linked = [
                    s for s in sources
                    if s.title.strip().lower() == title and (not files or s.file in files)
                ][:1]
            if not linked:
                # Anti-invention : aucun constat sans source vérifiable n'est conservé.
                dropped += 1
                continue
            item["finding_ids"] = [s.id for s in linked]
            item["severity"] = max_by(SEVERITY_ORDER, *(s.severity for s in linked))
            item["status"] = min((s.status for s in linked), key=lambda s: STATUS_PRIORITY[s])
            # Emplacement exact (fichier:ligne) repris des agents : jamais laissé à la discrétion du LLM.  # noqa: E501
            known = list(item.get("evidence", []))
            for source in linked:
                known += [e for e in evidence_with_location(source)[:1] if e not in known]
            item["evidence"] = known
            files = list(item.get("files", []))
            item["files"] = files + [s.file for s in linked if s.file and s.file not in files]
            correlated.append(item)

        if dropped:
            notes.append(
                f"{dropped} constat(s) de synthèse sans référence source valide écarté(s) "
                "(aucun constat inventé n'est conservé)."
            )

        covered_ids = {i for item in correlated for i in item.get("finding_ids", [])}
        covered_titles = {
            (str(item["title"]).strip().lower(), f) for item in correlated for f in item["files"]
        }
        missing = [
            s
            for s in sources
            if s.status in ACTIVE_STATUSES
            and SEVERITY_ORDER.get(s.severity, 0) >= SEVERITY_ORDER["medium"]
            and s.id not in covered_ids
            and (s.title.strip().lower(), s.file) not in covered_titles
        ]
        if missing:
            correlated.extend(correlated_from_sources(missing))
            notes.append(
                f"{len(missing)} constat(s) nouveau(x)/aggravé(s) omis par le LLM ont été ajoutés "
                "automatiquement depuis les rapports des agents."
            )

        counts = {s: 0 for s in STATUS_PRIORITY}
        for item in correlated:
            counts[str(item["status"]).strip().lower()] += 1

        coverage = [dict(entry) for entry in report["agent_coverage"]]
        for entry in coverage:
            canonical = self._canonical_agent(entry["agent"])
            agent = facts.agents.get(canonical) if canonical else None
            if agent is None:
                continue
            entry["agent"] = canonical
            # Toujours recalculer depuis les constats sources réellement conservés.
            entry["findings_count"] = len(agent.findings)
            if agent.files_analyzed is not None:
                entry["files_analyzed"] = agent.files_analyzed
            if agent.status == "partial":
                entry["status"] = "partial"
                for reason in agent.partial_reasons:
                    if reason not in entry["limitations"]:
                        entry["limitations"] = [*entry["limitations"], reason]

        limitations = list(report["limitations"])
        for text in [*facts.input_limitations, *notes]:
            if text not in limitations:
                limitations.append(text)

        decision = max_by(DECISION_ORDER, str(report["decision"]).strip().lower(), decision_floor(facts))  # noqa: E501
        risk = max_by(RISK_ORDER, str(report["risk_level"]).strip().lower(), risk_floor(facts))
        if decision != report["decision"]:
            notes.append(f"Décision relevée de « {report['decision']} » à « {decision} » par les faits.")  # noqa: E501
            limitations.append(notes[-1])

        merged = dict(report)
        merged.update(
            decision=decision,
            risk_level=risk,
            correlated_findings=correlated,
            agent_coverage=coverage,
            limitations=limitations,
            total_findings=len(correlated),
            new_findings=counts["new"],
            modified_findings=counts["modified"],
            existing_findings=counts["existing"],
            fixed_findings=counts["fixed"],
        )
        return merged, notes

    def _build_prompt(self, facts: Facts, reports: Mapping[str, Any]) -> str:
        """Prompt borné : la vue compacte est réduite jusqu'à tenir dans MAX_PROMPT_REPORT_CHARS."""
        attempts = ((15, 80, 300), (8, 50, 200), (3, 30, 120), (0, 15, 80))
        for max_existing, max_active, field_limit in attempts:
            compact = compact_reports(facts, reports, max_existing, max_active, field_limit)
            serialized = {
                key: json.dumps(value, ensure_ascii=False, default=str)
                for key, value in compact.items()
            }
            if sum(len(v) for v in serialized.values()) <= MAX_PROMPT_REPORT_CHARS:
                break
        return USER_PROMPT_TEMPLATE.format(
            dependency_report=serialized["dependency"],
            debt_report=serialized["technical_debt"],
            security_report=serialized["security"],
        )

    def _synthesize_with_llm(self, prompt: str) -> dict:
        """Appelle le LLM, valide le schéma et les règles métier ; relance sur contenu invalide."""
        last_error: SynthesizerAgentError | None = None
        for attempt in range(1 + self.max_retries):
            current = prompt
            kwargs: dict[str, Any] = {}
            if attempt:
                current = (
                    f"{prompt}\n\nCORRECTION OBLIGATOIRE : ta réponse précédente est invalide "
                    f"({last_error}). Réponds uniquement avec un objet JSON valide respectant "
                    "toutes les règles."
                )
                kwargs["conditional"] = True
            try:
                if hasattr(self.llm, "ensure_prompt_fits"):
                    self.llm.ensure_prompt_fits(SYSTEM_PROMPT, current)
                raw_response = self.llm.complete(
                    system=SYSTEM_PROMPT,
                    prompt=current,
                    max_tokens=self._max_output_tokens,
                    **kwargs,
                )
                json_response = self._extract_json(raw_response)
                validated = SynthesisReport.model_validate_json(json_response)
                result = validated.model_dump(mode="json")
                self._validate_business_rules(result)
                return result
            except SynthesizerAgentError as exc:
                last_error = exc
            except Exception as exc:  # noqa: BLE001 - erreur de schéma ou d'appel
                if type(exc).__name__ == "LLMError":
                    # Quota, réseau, budget : un nouvel appel ne changerait rien.
                    raise SynthesizerAgentError(f"Synthesis or JSON validation failed: {exc}") from exc  # noqa: E501
                last_error = SynthesizerAgentError(f"Synthesis or JSON validation failed: {exc}")
        assert last_error is not None
        raise last_error

    def run(
        self,
        dependency_report: dict,
        debt_report: dict,
        security_report: dict,
        metadata: Mapping[str, Any] | None = None,
    ) -> dict:
        """Produit une synthèse validée et recalée sur les rapports, sans les modifier.

        `metadata` (facultatif) porte les limites d'entrée connues du workflow : fichiers trop
        volumineux, binaires ou illisibles, qui n'ont été analysés par aucun agent.
        """
        reports = {
            "dependency": dependency_report,
            "technical_debt": debt_report,
            "security": security_report,
        }
        for name, report in reports.items():
            # Validation de type conservée : un rapport doit être un dict ou un modèle Pydantic.
            self._serialize_report(report, name)

        facts = build_facts(dependency_report, debt_report, security_report, metadata)

        try:
            prompt = self._build_prompt(facts, reports)
            candidate = self._synthesize_with_llm(prompt)
            result, notes = self.reconcile(candidate, facts)
            self._validate_business_rules(result)
            for note in notes:
                logger.warning("Synthèse recalée sur les faits : %s", note)
            return result
        except SynthesizerAgentError as exc:
            if not self.fallback_on_failure:
                raise
            logger.error(
                "Synthèse LLM invalide, repli déterministe (type=%s).", type(exc).__name__
            )
            result = fallback_report(facts, str(exc))
            self._validate_business_rules(result)
            return result
