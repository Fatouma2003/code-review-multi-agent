
import json
import re
from typing import Any

from .prompts import SYSTEM_PROMPT, USER_PROMPT_TEMPLATE
from .schemas import SynthesisReport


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

    def __init__(self, llm: Any):
        if llm is None:
            raise SynthesizerAgentError(
                "A language model is required to run the synthesizer."
            )
        if not callable(getattr(llm, "complete", None)):
            raise SynthesizerAgentError(
                "The supplied LLM must expose a complete() method."
            )
        self.llm = llm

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

    def run(
        self,
        dependency_report: dict,
        debt_report: dict,
        security_report: dict,
    ) -> dict:
        """Produces a validated global synthesis without modifying source reports."""

        try:
            dependency_json = self._serialize_report(
                dependency_report, "Analyst-Dependencies"
            )
            debt_json = self._serialize_report(
                debt_report, "Technical-Debt"
            )
            security_json = self._serialize_report(
                security_report, "Security"
            )

            prompt = USER_PROMPT_TEMPLATE.format(
                dependency_report=dependency_json,
                debt_report=debt_json,
                security_report=security_json,
            )

            raw_response = self.llm.complete(
                system=SYSTEM_PROMPT,
                prompt=prompt,
                max_tokens=5000,
            )

            json_response = self._extract_json(raw_response)
            validated = SynthesisReport.model_validate_json(json_response)
            result = validated.model_dump(mode="json")

            self._validate_business_rules(result)

            return result

        except SynthesizerAgentError:
            raise
        except Exception as exc:
            raise SynthesizerAgentError(
                f"Synthesis or JSON validation failed: {exc}"
            ) from exc
