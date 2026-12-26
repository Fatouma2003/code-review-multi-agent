"""Évalue la tâche MSG (Comment Generation) de CodeReviewer, sans appel LLM par défaut.

Exemples :
  python scripts/run_codereviewer_msg_eval.py --data data/msg-test.jsonl --limit 200 --seed 1 \
      --agents technical_debt --output reports/eval/codereviewer_msg
"""  # noqa: E501

import argparse
import json
import sys
from pathlib import Path

import _bootstrap  # noqa: F401  (doit précéder les imports du projet)
from src.analyzers.security.analysis import SecurityAnalyzer
from src.analyzers.security.models import SecurityRules
from src.datasets.code_reviewer.evaluate_msg import evaluate_msg
from src.datasets.code_reviewer.loader import load_samples
from src.evaluation.matching import MatchConfig
from src.evaluation.report import write_report
from src.evaluation.runner import StaticAgentRunner
from src.evaluation.schemas import AgentOutcome, PredictedFinding
from src.evaluation.similarity import LLMJudgeScorer


def parse_field_map(items):
    mapping = {}
    for item in items or []:
        key, _, value = item.partition("=")
        if not value:
            raise SystemExit(f"--field-map attend CLE=NOM_DU_CHAMP, reçu : {item!r}")
        mapping[key] = value
    return mapping or None


class ReplayRunner:
    """Rejoue les constats persistés d'une évaluation précédente (ré-évaluation du matching).

    Utilisé uniquement avec `--from-results` : aucun agent n'est réexécuté, les sorties réelles
    déjà persistées sont reprises telles quelles pour appliquer la nouvelle stratégie de matching.
    """

    def __init__(self, report: dict):
        self.agents = tuple(report.get("meta", {}).get("agents_evaluated", ()))
        self._rows = {row["sample_id"]: row for row in report.get("samples", [])}

    def run(self, sample_id, path, old_code, new_code):
        outcome = AgentOutcome(sample_id=sample_id)
        row = self._rows.get(sample_id)
        if row:
            outcome.findings = [PredictedFinding(**f) for f in row.get("findings", [])]
            outcome.agent_errors = dict(row.get("agent_errors", {}))
        return outcome


def main() -> int:
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--data", required=True, help="Fichier .jsonl/.json ou dossier de .jsonl")
    p.add_argument("--limit", type=int, default=None, help="Tirage reproductible")
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--agents", default="technical_debt,security",
                   help="Liste séparée par des virgules (technical_debt, security)")  # fmt: skip
    p.add_argument(
        "--semgrep-config",
        action="append",
        default=None,
        help="Règles Semgrep locales ou pack (répétable ; défaut : règles locales)",
    )
    p.add_argument(
        "--min-severity", default="MEDIUM", choices=["LOW", "MEDIUM", "HIGH", "CRITICAL"]
    )
    p.add_argument("--line-tolerance", type=int, default=0)
    p.add_argument("--min-similarity", type=float, default=0.15)
    p.add_argument("--unknown-category-similarity", type=float, default=0.35)
    p.add_argument("--cross-category-similarity", type=float, default=0.60)
    p.add_argument(
        "--strategy",
        choices=["one_to_one", "many_to_many"],
        default="one_to_one",
        help="Affectation par défaut un pour un ; many_to_many doit être justifié explicitement",
    )
    p.add_argument("--bootstrap", type=int, default=1000)
    p.add_argument(
        "--from-results",
        default=None,
        help=(
            "Ré-évalue le matching sur les constats persistés d'un results.json "
            "(aucun agent réexécuté ; tracé dans meta.replayed_from_results)"
        ),
    )
    p.add_argument("--field-map", action="append", help="CLE=NOM (ex. patch=diff_hunk), répétable")
    p.add_argument(
        "--llm-judge",
        action="store_true",
        help="Active un juge LLM (PAYANT) à la place de la similarité TF-IDF",
    )
    p.add_argument("--judge-max-calls", type=int, default=50)
    p.add_argument("--output", default="reports/eval/codereviewer_msg")
    args = p.parse_args()

    replayed = None
    if args.from_results:
        source = json.loads(Path(args.from_results).read_text(encoding="utf-8"))
        runner = ReplayRunner(source)
        agents = runner.agents or tuple(
            a.strip() for a in args.agents.split(",") if a.strip()
        )
        replayed = str(Path(args.from_results))
    else:
        agents = tuple(a.strip() for a in args.agents.split(",") if a.strip())
        security = None
        if args.semgrep_config:
            security = SecurityAnalyzer(rules=SecurityRules(semgrep_configs=args.semgrep_config))
        runner = StaticAgentRunner(security_analyzer=security, agents=agents)

    scorer = None
    if args.llm_judge:
        from config.settings import Settings
        from src.services.llm_service import get_llm

        settings = Settings()
        settings.llm_max_calls_per_analysis = args.judge_max_calls
        llm = get_llm(settings)
        if llm is None:
            raise SystemExit("LLM non configuré (GOOGLE_API_KEY / LLM_MODEL) : juge indisponible.")
        llm.max_calls = args.judge_max_calls
        print(f"[!] Juge LLM actif : au plus {args.judge_max_calls} appels payants.")
        scorer = LLMJudgeScorer(llm)

    samples = load_samples(args.data, args.limit, args.seed, parse_field_map(args.field_map))
    print(f"{len(samples)} échantillon(s) chargé(s) ; agents : {', '.join(agents)}")
    report = evaluate_msg(
        samples,
        runner=runner,
        scorer=scorer,
        config=MatchConfig(
            strategy=args.strategy,
            allow_many_to_many=args.strategy == "many_to_many",
            min_similarity=args.min_similarity,
            unknown_category_similarity=args.unknown_category_similarity,
            cross_category_similarity=args.cross_category_similarity,
            line_tolerance=args.line_tolerance,
        ),
        flag_min_severity=args.min_severity,
        bootstrap_resamples=args.bootstrap,
        seed=args.seed,
    )
    if replayed:
        report["meta"]["replayed_from_results"] = replayed
        report["meta"]["replay_note"] = (
            "constats d'agents persistés repris sans réexécution ; seule la stratégie de matching "
            "est réévaluée"
        )
    paths = write_report(report, args.output)
    print("Rapports :", *(f"\n- {k}: {v}" for k, v in paths.items()))
    counts = report["meta"]["counts"]
    print("Exclusions :", counts["samples_excluded"] or "aucune",
          "| erreurs agents :", counts["agent_errors_by_agent"] or "aucune")  # fmt: skip
    if scorer is not None and scorer.failures:
        print(f"[!] {scorer.failures} appel(s) du juge LLM en échec (score 0.0 attribué).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
