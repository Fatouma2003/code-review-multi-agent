"""Affiche un dossier de rapports de revue de façon lisible.

python scripts/show_review.py --dir reports/real1
python scripts/show_review.py --dir reports/real1 --existing     # inclut les constats préexistants
"""

import argparse
import sys

import _bootstrap  # noqa: F401
from src.evaluation.review_acceptance import load_reports
from src.evaluation.review_view import render_review


def main() -> int:
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--dir", required=True)
    p.add_argument("--existing", action="store_true", help="Inclure les constats préexistants")
    args = p.parse_args()
    reports = load_reports(args.dir)
    if "synthesis" not in reports:
        raise SystemExit(f"Aucun rapport de synthèse trouvé dans {args.dir}")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    print(render_review(reports, args.existing))
    return 0


if __name__ == "__main__":
    sys.exit(main())
