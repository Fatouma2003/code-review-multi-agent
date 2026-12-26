"""Prépare un sous-ensemble SWE-bench compatible avec le harness officiel 5.x.

Le sous-ensemble historique `subset.json` (extrait des Parquet locaux) ne contient pas les champs
`image`, `eval_script`, `eval_type` et `log_parser` requis par `swebench.harness.run_evaluation`.
Ce script sélectionne les mêmes `instance_id` dans le dataset Hugging Face officiel (schéma
complet) et écrit un JSON local dérivé, sans modifier les archives Parquet originales.

Exemple (le paquet `datasets` est installé dans `.venv-swebench`) :
  .venv-swebench/Scripts/python.exe scripts/prepare_swebench_harness_subset.py \
      --ids-from workspaces/eval/swebench/subset.json \
      --output workspaces/eval/swebench/harness_subset.json
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

REQUIRED_HARNESS_FIELDS = (
    "instance_id",
    "repo",
    "version",
    "image",
    "eval_script",
    "eval_type",
    "log_parser",
    "FAIL_TO_PASS",
    "PASS_TO_PASS",
    "base_commit",
    "test_patch",
)


def load_wanted_ids(ids_from: str | Path) -> set[str]:
    data = json.loads(Path(ids_from).read_text(encoding="utf-8"))
    if isinstance(data, dict) and "data" in data:
        data = data["data"]
    if not isinstance(data, list):
        raise ValueError(f"Format attendu : liste d'instances dans {ids_from}")
    identifiers = {
        str(item["instance_id"])
        for item in data
        if isinstance(item, dict) and item.get("instance_id")
    }
    if not identifiers:
        raise ValueError(f"Aucun instance_id trouvé dans {ids_from}")
    return identifiers


def select_harness_records(source_name: str, split: str, wanted: set[str]) -> list[dict]:
    try:
        from datasets import load_dataset
    except ImportError as exc:  # pragma: no cover - dépend de l'environnement
        raise RuntimeError(
            "Le paquet `datasets` est requis (pip install datasets dans l'environnement "
            "d'évaluation, p. ex. .venv-swebench)."
        ) from exc

    found: dict[str, dict] = {}
    dataset = load_dataset(source_name, split=split, streaming=True)
    for row in dataset:
        instance_id = str(row.get("instance_id", ""))
        if instance_id in wanted and instance_id not in found:
            missing = [field for field in REQUIRED_HARNESS_FIELDS if row.get(field) in (None, "")]
            if missing:
                raise ValueError(
                    f"Champs harness manquants pour {instance_id} dans {source_name} : {missing}"
                )
            found[instance_id] = dict(row)
            if len(found) == len(wanted):
                break
    missing_ids = sorted(wanted - set(found))
    if missing_ids:
        raise KeyError(f"Instances introuvables dans {source_name}/{split} : {missing_ids}")
    return [found[instance_id] for instance_id in sorted(found)]


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "--ids-from",
        default="workspaces/eval/swebench/subset.json",
        help="JSON local contenant les instances à conserver (clé instance_id)",
    )
    parser.add_argument(
        "--source-name",
        default="SWE-bench/SWE-bench",
        help="Dataset Hugging Face officiel (défaut : SWE-bench/SWE-bench)",
    )
    parser.add_argument("--split", default="test")
    parser.add_argument(
        "--output",
        default="workspaces/eval/swebench/harness_subset.json",
        help="JSON local dérivé au schéma complet pour le harness",
    )
    args = parser.parse_args()

    wanted = load_wanted_ids(args.ids_from)
    records = select_harness_records(args.source_name, args.split, wanted)
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(records, ensure_ascii=False, indent=2, default=str) + "\n",
        encoding="utf-8",
    )
    print(f"{len(records)} instance(s) -> {output}")
    for record in records:
        print(f"- {record['instance_id']} : {record['image']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
