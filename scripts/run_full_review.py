import argparse
import json
import sys

from src.orchestration.workflow import run_full_review


def main():
    parser = argparse.ArgumentParser(
        description="Revue de code multi-agents avec LangGraph"
    )
    parser.add_argument("--pr", required=True, help="URL de la Pull Request GitHub")
    parser.add_argument("--workspace", default=None, help="Nom du workspace")
    parser.add_argument("--output", default="reports", help="Dossier des rapports")

    args = parser.parse_args()

    try:
        result = run_full_review(
            pr_url=args.pr,
            workspace_name=args.workspace,
            output_dir=args.output,
        )

        print("\n========== REVUE TERMINEE ==========")
        print("Rapports sauvegardes :")

        for name, path in result.get("report_paths", {}).items():
            print(f"- {name}: {path}")

        synthesis = result.get("synthesis_report", {})
        print("\n========== SYNTHESE GLOBALE ==========")
        print(json.dumps(synthesis, ensure_ascii=False, indent=2))

    except Exception as exc:
        print(f"\nERREUR : {exc}", file=sys.stderr)
        raise


if __name__ == "__main__":
    main()
