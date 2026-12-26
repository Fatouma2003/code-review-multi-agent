"""Évalue la RÉSOLUTION sur SWE-bench : génération de patchs puis harness officiel (Docker).

Modes :
  --check-env                       vérifie Docker / swebench / ressources, ne lance rien d'autre
  (par défaut)                      génère les patchs (appels LLM PAYANTS, plafonnés) et écrit
                                    predictions.jsonl ; ajoutez --run-harness pour les juger
  --evaluate-only --predictions F   juge un predictions.jsonl existant avec le harness
  --gold-check                      lance le harness sur les patchs de référence (valide l'installation)

« Résolu » n'est affirmé que sur la base du rapport du harness officiel.
"""  # noqa: E501

import argparse
import json
import sys
from pathlib import Path

import _bootstrap  # noqa: F401
from src.datasets.swe_bench.harness import (
    HarnessConfig,
    HarnessUnavailable,
    check_prerequisites,
    run_harness,
)
from src.datasets.swe_bench.loader import load_instances
from src.datasets.swe_bench.patch_generator import PatchGenerator
from src.datasets.swe_bench.resolution import run_resolution
from src.datasets.swe_bench.workspace import RepoCache


def print_prerequisites(report) -> None:
    print("Prérequis du harness :", "OK" if report.ok else "NON SATISFAITS")
    for key, value in report.info.items():
        print(f"  {key}: {value}")
    for item in report.problems:
        print(f"  [BLOQUANT] {item}")
    for item in report.warnings:
        print(f"  [attention] {item}")


def harness_config(args) -> HarnessConfig:
    return HarnessConfig(
        dataset_name=args.harness_dataset, split=args.split, max_workers=args.max_workers,
        run_id=args.run_id, timeout=args.timeout, report_dir=str(Path(args.output) / "harness"),
    )  # fmt: skip


def main() -> int:
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument(
        "--dataset", help="Fichier local (Parquet, JSON ou JSONL) d'instances (génération)"
    )
    p.add_argument("--instance-ids", nargs="*", default=None)
    p.add_argument("--repos-dir", default="workspaces/swe")
    p.add_argument("--repo-source", action="append", help="DEPOT=CHEMIN_OU_URL, répétable")
    p.add_argument("--output", default="reports/eval/swebench_resolution")
    p.add_argument("--model-name", default="agents-patchgen")
    p.add_argument("--max-llm-calls", type=int, default=10, help="Plafond d'appels LLM payants")
    p.add_argument("--run-harness", action="store_true")
    p.add_argument("--check-env", action="store_true")
    p.add_argument("--evaluate-only", action="store_true")
    p.add_argument("--gold-check", action="store_true")
    p.add_argument("--predictions", help="predictions.jsonl (avec --evaluate-only)")
    p.add_argument("--harness-dataset", default="SWE-bench/SWE-bench_Lite",
                   help="Nom Hugging Face ou chemin JSON passé au harness")  # fmt: skip
    p.add_argument("--split", default="test")
    p.add_argument("--max-workers", type=int, default=1)
    p.add_argument("--timeout", type=int, default=1800)
    p.add_argument("--run-id", default="agents-eval")
    p.add_argument("--harness-python", default=None, help="Interpréteur où swebench est installé")
    args = p.parse_args()

    prerequisites = check_prerequisites(args.output, args.harness_python)
    if args.check_env:
        print_prerequisites(prerequisites)
        return 0 if prerequisites.ok else 2

    if args.gold_check or args.evaluate_only:
        print_prerequisites(prerequisites)
        predictions = "gold" if args.gold_check else args.predictions
        if not predictions:
            raise SystemExit("--evaluate-only exige --predictions")
        ids = args.instance_ids
        if predictions != "gold" and not ids:
            ids = [json.loads(line)["instance_id"] for line in Path(predictions).read_text(encoding="utf-8").splitlines() if line.strip()]  # fmt: skip  # noqa: E501
        try:
            _, metrics = run_harness(
                predictions, harness_config(args), ids,
                "gold" if args.gold_check else args.model_name, args.harness_python, prerequisites,
            )  # fmt: skip
        except (HarnessUnavailable, RuntimeError) as exc:
            print(f"[ERREUR] {exc}", file=sys.stderr)
            return 2
        print(json.dumps(metrics, ensure_ascii=False, indent=2))
        return 0

    if not args.dataset:
        raise SystemExit("--dataset est requis pour générer des patchs")
    from config.settings import Settings
    from src.services.llm_service import get_llm

    settings = Settings()
    settings.llm_max_calls_per_analysis = args.max_llm_calls
    llm = get_llm(settings)
    if llm is None:
        raise SystemExit("LLM non configuré (GOOGLE_API_KEY / LLM_MODEL dans .env).")
    llm.max_calls = args.max_llm_calls
    instances = load_instances(args.dataset, instance_ids=args.instance_ids)
    sources = dict(i.partition("=")[::2] for i in (args.repo_source or []))
    print(
        f"[!] {len(instances)} instance(s) ; au plus {args.max_llm_calls} appel(s) LLM payant(s)."
    )
    generator = PatchGenerator(llm, RepoCache(args.repos_dir), sources)
    report = run_resolution(
        instances, generator, args.output, args.model_name, args.run_harness, harness_config(args),
        args.harness_python,
    )  # fmt: skip
    print(
        json.dumps(
            {k: report[k] for k in ("generation", "resolution")}, ensure_ascii=False, indent=2
        )[:4000]
    )
    print(f"Rapport : {Path(args.output) / 'results.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
