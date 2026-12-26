"""Prépare de petits sous-ensembles CodeReviewer depuis les ZIP locaux, sans les extraire.

Lit en flux les premières lignes de chaque membre JSONL, effectue un tirage réservoir reproductible
et écrit un JSONL compact dans un dossier de travail. Les archives brutes ne sont jamais modifiées
et ne sont jamais envoyées intégralement à un service externe.
"""

from __future__ import annotations

import argparse
import json
import random
import zipfile
from collections.abc import Iterator
from pathlib import Path

DEFAULT_MEMBERS = {
    "msg": ("Comment_Generation.zip", "Comment_Generation/msg-test.jsonl"),
    "cls": ("Diff_Quality_Estimation.zip", "Diff_Quality_Estimation/cls-test.jsonl"),
    "ref": ("Code_Refinement.zip", "Code_Refinement/ref-test.jsonl"),
}


def iter_zip_jsonl(archive: Path, member: str, scan: int) -> Iterator[dict]:
    with zipfile.ZipFile(archive) as bundle:
        with bundle.open(member) as handle:
            for position, raw in enumerate(handle):
                if position >= scan:
                    return
                line = raw.decode("utf-8").strip()
                if not line:
                    continue
                yield json.loads(line)


def reserve(records: Iterator[dict], limit: int, seed: int) -> list[dict]:
    rng = random.Random(seed)
    reservoir: list[tuple[int, dict]] = []
    for position, record in enumerate(records):
        if len(reservoir) < limit:
            reservoir.append((position, record))
        else:
            slot = rng.randint(0, position)
            if slot < limit:
                reservoir[slot] = (position, record)
    reservoir.sort(key=lambda item: item[0])
    return [record for _, record in reservoir]


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--raw-dir", default="datasets/raw/codereviewer")
    p.add_argument("--output-dir", default="workspaces/eval/codereviewer")
    p.add_argument("--tasks", default="msg,cls,ref")
    p.add_argument("--limit", type=int, default=30)
    p.add_argument("--scan", type=int, default=300, help="Nombre de lignes lues en flux par tâche")
    p.add_argument("--seed", type=int, default=0)
    args = p.parse_args()

    raw_dir = Path(args.raw_dir)
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    for task in (item.strip() for item in args.tasks.split(",") if item.strip()):
        if task not in DEFAULT_MEMBERS:
            raise SystemExit(f"Tâche inconnue : {task!r} (attendu : msg, cls, ref)")
        archive_name, member = DEFAULT_MEMBERS[task]
        archive = raw_dir / archive_name
        if not archive.is_file():
            raise SystemExit(f"Archive absente : {archive}")
        records = reserve(iter_zip_jsonl(archive, member, args.scan), args.limit, args.seed)
        target = output_dir / f"{task}_test_subset.jsonl"
        with target.open("w", encoding="utf-8") as handle:
            for record in records:
                handle.write(json.dumps(record, ensure_ascii=False) + "\n")
        print(
            f"{task}: {len(records)} enregistrement(s) depuis {member} "
            f"(scan={args.scan}) -> {target}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
