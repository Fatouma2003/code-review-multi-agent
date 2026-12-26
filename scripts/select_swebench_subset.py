"""Sélectionne un petit sous-ensemble reproductible d'instances SWE-bench (démarrage réaliste).

  python scripts/select_swebench_subset.py --dataset data/swe-bench-lite.json --count 5 --seed 0 \
      --output data/subset5.json
"""

import argparse
import json
import sys
from pathlib import Path

import _bootstrap  # noqa: F401
from src.datasets.swe_bench.loader import load_instances, select_subset


def main() -> int:
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument(
        "--dataset", required=True, help="Fichier local SWE-bench (Parquet, JSON ou JSONL)"
    )
    p.add_argument("--count", type=int, default=5)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument(
        "--repos", nargs="*", default=None, help="Limiter à ces dépôts (ex. psf/requests)"
    )
    p.add_argument("--max-patch-files", type=int, default=1)
    p.add_argument("--max-changed-lines", type=int, default=30)
    p.add_argument("--output", required=True)
    args = p.parse_args()

    instances = load_instances(args.dataset, repos=args.repos)
    subset = select_subset(
        instances, args.count, args.seed, args.max_patch_files, args.max_changed_lines
    )
    Path(args.output).parent.mkdir(parents=True, exist_ok=True)
    Path(args.output).write_text(
        json.dumps([i.model_dump(mode="json") for i in subset], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"{len(subset)} instance(s) sur {len(instances)} -> {args.output}")
    for i in subset:
        print(
            f"- {i.instance_id} ({i.repo}) : {len(i.patch_paths)} fichier(s), {i.patch_changed_lines} ligne(s)"  # noqa: E501
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
