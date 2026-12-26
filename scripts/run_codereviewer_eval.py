"""Façade de compatibilité : évaluation combinée CodeReviewer (MSG + quality estimation).

Les évaluations indépendantes recommandées sont :
  - scripts/run_codereviewer_msg_eval.py (MSG)
  - scripts/run_codereviewer_cls_eval.py (CLS)
  - scripts/run_codereviewer_ref_eval.py (REF)
Aucun téléchargement, aucun appel LLM par défaut. Les fichiers du dataset doivent déjà être sur
disque (voir docs/EVALUATION_CODEREVIEWER.md).

Exemples :
  python scripts/run_codereviewer_eval.py --data tests/datasets/fixtures/codereviewer_synthetic.jsonl \
      --agents technical_debt --output reports/eval/codereviewer_demo
  python scripts/run_codereviewer_eval.py --data data/msg-test.jsonl --limit 200 --seed 1 \
      --semgrep-config rules/local --output reports/eval/codereviewer_200
"""  # noqa: E501

import argparse
import sys

import _bootstrap  # noqa: F401  (doit précéder les imports du projet)
from src.analyzers.security.analysis import SecurityAnalyzer
from src.analyzers.security.models import SecurityRules
from src.datasets.code_reviewer.evaluate import evaluate_codereviewer
from src.datasets.code_reviewer.loader import load_samples
from src.evaluation.matching import MatchConfig
from src.evaluation.report import write_report
from src.evaluation.runner import StaticAgentRunner
from src.evaluation.similarity import LLMJudgeScorer


def parse_field_map(items):
    mapping = {}
    for item in items or []:
        key, _, value = item.partition("=")
        if not value:
            raise SystemExit(f"--field-map attend CLE=NOM_DU_CHAMP, reçu : {item!r}")
        mapping[key] = value
    return mapping or None


def main() -> int:
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--data", required=True, help="Fichier .jsonl/.json ou dossier de .jsonl")
    p.add_argument(
        "--limit", type=int, default=None, help="Nombre d'échantillons (tirage reproductible)"
    )
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--agents", default="technical_debt,security",
                   help="Liste séparée par des virgules (technical_debt, security)")  # fmt: skip
    p.add_argument("--semgrep-config", action="append", default=None,
                   help="Règles Semgrep locales ou pack (répétable). Sans cela : règles locales hors ligne.")  # fmt: skip  # noqa: E501
    p.add_argument(
        "--min-severity", default="MEDIUM", choices=["LOW", "MEDIUM", "HIGH", "CRITICAL"]
    )
    p.add_argument("--line-tolerance", type=int, default=0)
    p.add_argument("--bootstrap", type=int, default=1000)
    p.add_argument("--field-map", action="append", help="CLE=NOM (ex. patch=diff_hunk), répétable")
    p.add_argument("--llm-judge", action="store_true",
                   help="Active un juge LLM (PAYANT) à la place de la similarité TF-IDF")  # fmt: skip  # noqa: E501
    p.add_argument("--judge-max-calls", type=int, default=50)
    p.add_argument("--output", default="reports/eval/codereviewer")
    args = p.parse_args()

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
    report = evaluate_codereviewer(
        samples,
        runner=runner,
        scorer=scorer,
        config=MatchConfig(line_tolerance=args.line_tolerance),
        flag_min_severity=args.min_severity,
        bootstrap_resamples=args.bootstrap,
        seed=args.seed,
    )
    paths = write_report(report, args.output)
    print("Rapports :", *(f"\n- {k}: {v}" for k, v in paths.items()))
    counts = report["meta"]["counts"]
    print("Exclusions :", counts["samples_excluded"] or "aucune", "| erreurs agents :", counts["agent_errors_by_agent"] or "aucune")  # fmt: skip  # noqa: E501
    if scorer is not None and scorer.failures:
        print(f"[!] {scorer.failures} appel(s) du juge LLM en échec (score 0.0 attribué).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
