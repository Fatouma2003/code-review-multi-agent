try:
    import _bootstrap  # noqa: F401  (rend `src` importable avec `python scripts/x.py`)
except ImportError:  # lancé avec `python -m scripts.x` depuis la racine
    pass
import argparse
import json
import sys

from src.orchestration.workflow import run_full_review


def main():
    parser = argparse.ArgumentParser(description="Revue de code multi-agents avec LangGraph")
    parser.add_argument("--pr", required=True, help="URL de la Pull Request GitHub")
    parser.add_argument("--workspace", default=None, help="Nom du workspace")
    parser.add_argument("--output", default="reports", help="Dossier des rapports")
    parser.add_argument(
        "--no-llm",
        action="store_true",
        help="Aucun appel LLM (0 quota) : constats déterministes + synthèse de repli",
    )
    parser.add_argument(
        "--max-llm-calls",
        type=int,
        default=None,
        help="Plafond d'appels LLM pour cette revue (écrase LLM_MAX_CALLS_PER_ANALYSIS)",
    )

    args = parser.parse_args()

    llm = None
    if args.no_llm:
        import logging

        from src.services.llm_service import OfflineLLM

        logging.disable(logging.CRITICAL)  # les échecs LLM sont attendus : pas de traces
        llm = OfflineLLM()
        print(
            "[mode --no-llm] aucun appel LLM ; la couverture sera « partielle » par construction."
        )

    try:
        result = run_full_review(
            pr_url=args.pr,
            workspace_name=args.workspace,
            output_dir=args.output,
            llm=llm,
            max_llm_calls=args.max_llm_calls,
        )

        print("\n========== REVUE TERMINEE ==========")
        print("Rapports sauvegardes :")

        for name, path in result.get("report_paths", {}).items():
            print(f"- {name}: {path}")

        print(f"Appels LLM utilisés : {result.get('llm_calls')}")
        synthesis = result.get("synthesis_report", {})
        print("\n========== SYNTHESE GLOBALE ==========")
        print(json.dumps(synthesis, ensure_ascii=False, indent=2))

    except Exception as exc:
        print(f"\nERREUR : {exc}", file=sys.stderr)
        raise


if __name__ == "__main__":
    main()
