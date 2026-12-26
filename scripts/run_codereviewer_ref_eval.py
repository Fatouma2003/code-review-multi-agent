"""Évalue la tâche REF (Code Refinement) de CodeReviewer avec le moteur indépendant.

Le mode déterministe n'utilise aucune correction cible pour générer les éditions : sans éditions
structurées, il renvoie no_change. Le mode LLM exige un fournisseur configuré et un budget borné.
Un raffinement valide n'est PAS un bug résolu.

Exemple :
  python scripts/run_codereviewer_ref_eval.py --data data/ref-test.jsonl --limit 50 --seed 1 \
      --mode deterministic --output reports/eval/codereviewer_ref
"""

import argparse
import sys

import _bootstrap  # noqa: F401
from src.datasets.code_reviewer.evaluate_ref import evaluate_ref, load_refinement_samples
from src.datasets.code_reviewer.refinement import CodeRefinementEngine
from src.evaluation.report import write_report


def main() -> int:
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--data", required=True, help="Fichier ref-*.jsonl/.json ou dossier")
    p.add_argument("--limit", type=int, default=None, help="Tirage reproductible")
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--mode", default="deterministic", choices=["deterministic", "llm", "auto"])
    p.add_argument("--max-llm-calls", type=int, default=5,
                   help="Plafond d'appels LLM en mode llm/auto")  # fmt: skip
    p.add_argument("--output", default="reports/eval/codereviewer_ref")
    args = p.parse_args()

    engine = CodeRefinementEngine()
    if args.mode in {"llm", "auto"}:
        from config.settings import Settings
        from src.services.llm_service import get_llm

        settings = Settings()
        settings.llm_max_calls_per_analysis = max(1, args.max_llm_calls)
        llm = get_llm(settings)
        if llm is None and args.mode == "llm":
            raise SystemExit(
                "LLM non configuré (GOOGLE_API_KEY / LLM_MODEL) : mode llm impossible."
            )
        if llm is not None:
            llm.max_calls = max(1, args.max_llm_calls)
            engine.llm = llm
            print(f"[!] Mode {args.mode} avec LLM : au plus {llm.max_calls} appel(s).")
        else:
            print("[i] Aucun LLM configuré : mode auto = déterministe sans édition fournie.")

    samples = load_refinement_samples(args.data, args.limit, args.seed)
    print(f"{len(samples)} échantillon(s) REF chargé(s) ; mode={args.mode}")
    report = evaluate_ref(samples, engine=engine, mode=args.mode, seed=args.seed)
    paths = write_report(report, args.output)
    print("Rapports :", *(f"\n- {k}: {v}" for k, v in paths.items()))
    metrics = report["metrics"]
    counts = report["meta"]["counts"]
    print(
        f"Tentés : {metrics['attempted']} | valides : {metrics['valid_refinements']} "
        f"({metrics['valid_refinement_rate']}) | no_change : {counts['statuses']['no_change']} "
        f"| syntaxe valide : {metrics['syntax_valid_rate']}"
    )
    print(
        "Rappel : valid_refinement_rate mesure un raffinement valide, pas une résolution de bug."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
