"""Recette automatique d'un dossier de rapports produit par run_full_review.

  python scripts/check_review_report.py --dir reports/demo_llm/pr1 --mode llm --demo-pr 1
  python scripts/check_review_report.py --dir reports/demo/pr2 --mode offline --demo-pr 2

Code de sortie 0 : aucun contrôle bloquant en échec ; 1 sinon.
"""

import argparse
import sys

import _bootstrap  # noqa: F401
from src.evaluation.review_acceptance import check_review, exit_code, load_reports


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument(
        "--dir", required=True, help="Dossier contenant dependency_*.json, debt_*.json, ..."
    )
    p.add_argument("--mode", choices=["llm", "offline"], default="llm")
    p.add_argument(
        "--demo-pr",
        type=int,
        choices=[1, 2, 3, 4, 5, 6],
        help="Compare à la vérité terrain du dépôt de démonstration (6 = scénario complet)",
    )
    args = p.parse_args()

    checks = check_review(load_reports(args.dir), args.mode, args.demo_pr)
    for c in checks:
        print(
            f"[{c.status:<4}] {c.id:<22} {c.label}"
            + (f"\n         -> {c.detail}" if c.detail else "")
        )
    failed = sum(c.status == "FAIL" for c in checks)
    warned = sum(c.status == "WARN" for c in checks)
    print(
        f"\nRésultat : {len(checks) - failed - warned - sum(c.status == 'INFO' for c in checks)} réussis, {warned} avertissement(s), {failed} échec(s)"  # noqa: E501
    )
    return exit_code(checks)


if __name__ == "__main__":
    sys.exit(main())
