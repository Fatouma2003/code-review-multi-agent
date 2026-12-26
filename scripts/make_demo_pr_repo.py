"""Fabrique un petit dépôt Git avec 5 branches de PR unitaires + 1 PR complète (PR F).

  python scripts/make_demo_pr_repo.py --output D:\\Data\\demo-review-repo

Poussez ensuite le dépôt sur GitHub (dépôt vide à vous) et ouvrez une PR par branche vers `main` :
voir docs/PROTOCOLE_TEST_PR.md pour les commandes et le tableau des résultats attendus.
Aucun secret n'est écrit dans le dépôt (GitHub bloquerait le push d'une clé même factice).
"""

import argparse
import os
import subprocess
import sys
from pathlib import Path

BRANCHES = {
    "pr-a-vuln-complexity": "PR A : nouvelle injection de commande + eval + fonction trop complexe",
    "pr-b-clean-refactor": "PR B : changement propre (lignes décalées, rien de nouveau)",
    "pr-c-rename": "PR C : fichier renommé sans modification",
    "pr-d-cycle": "PR D : cycle de dépendances entre deux modules",
    "pr-e-fix": "PR E : correction d'une faille préexistante",
    "pr-f-all-agents": "PR F : toutes fonctionnalités (NEW/FIXED/EXISTANT, 3 agents)",
}


def _branches(n: int) -> str:
    return "".join(f"    if x == {i}:\n        x += {i + 1}\n" for i in range(n))


FILES_MAIN = {
    "README.md": "# Dépôt de démonstration pour la revue automatique\n",
    "shop/__init__.py": "",
    "shop/pricing.py": (
        '"""Calcul des prix."""\n\n\n'
        "def apply_tax(amount, rate=0.2):\n    return round(amount * (1 + rate), 2)\n\n\n"
        "def legacy_discount(x):\n"
        "    # Fonction historique volontairement complexe : dette technique PRÉEXISTANTE.\n"
        + _branches(12)
        + "    return x\n"
    ),
    "shop/utils.py": (
        "import subprocess\n\n\n"
        "def run_report(cmd):\n"
        "    # Appel PRÉEXISTANT avec shell=True : faille préexistante.\n"
        "    return subprocess.run(cmd, shell=True, capture_output=True)\n"
    ),
    "shop/orders.py": (
        "from shop.pricing import apply_tax\n\n\n"
        "def order_total(items):\n"
        '    return apply_tax(sum(i["price"] * i["qty"] for i in items))\n'
    ),
    "shop/inventory.py": "def stock_level(sku, stock):\n    return stock.get(sku, 0)\n",
    "shop/legacy.py": (
        '"""Outil historique volontairement vulnérable (constat PRÉEXISTANT)."""\n\n\n'
        "def legacy_filter(expr):\n"
        "    return eval(expr)\n"
    ),
}


def _git(repo: Path, *args: str) -> str:
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "demo",
        "GIT_AUTHOR_EMAIL": "demo@example.com",
        "GIT_COMMITTER_NAME": "demo",
        "GIT_COMMITTER_EMAIL": "demo@example.com",
        "GIT_CONFIG_COUNT": "1",
        "GIT_CONFIG_KEY_0": "core.autocrlf",
        "GIT_CONFIG_VALUE_0": "false",
    }
    done = subprocess.run(
        ["git", *args], cwd=repo, capture_output=True, text=True, env=env, check=True
    )
    return done.stdout.strip()


def _write(repo: Path, files: dict[str, str]) -> None:
    for name, content in files.items():
        target = repo / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8", newline="\n")


def _branch(repo: Path, name: str, message: str, edit) -> None:
    _git(repo, "checkout", "-q", "-b", name, "main")
    edit(repo)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", message)
    _git(repo, "checkout", "-q", "main")


def build_demo_repo(path: str | Path) -> Path:
    """Construit les 5 scénarios unitaires + le scénario complet PR F."""
    repo = Path(path)
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, "init", "-q", "-b", "main")
    _write(repo, FILES_MAIN)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "Base du dépôt de démonstration")

    def pr_a(r):
        _write(
            r,
            {
                "shop/export.py": (
                    "import subprocess\n\n\n"
                    "def export_report(name):\n"
                    '    subprocess.call("tar czf " + name + ".tgz data", shell=True)\n\n\n'
                    "def parse_filter(expr):\n    return eval(expr)\n\n\n"
                    "def classify(score):\n"
                    + "".join(
                        f"    if score < {10 * (i + 1)}:\n        return {i}\n" for i in range(12)
                    )
                    + "    return -1\n"
                )
            },
        )

    def pr_b(r):
        text = (r / "shop/pricing.py").read_text(encoding="utf-8")
        header = (
            "# Ajout d'un en-tête de licence.\n"
            "# Il décale toutes les lignes du fichier.\n"
            "# Aucune logique n'est modifiée.\n\n"
        )
        extra = (
            "\n\ndef apply_discount(amount, pct):\n    return round(amount * (1 - pct / 100), 2)\n"
        )
        _write(r, {"shop/pricing.py": header + text + extra})

    def pr_c(r):
        _git(r, "mv", "shop/utils.py", "shop/helpers.py")

    def pr_d(r):
        _write(
            r,
            {
                "shop/orders.py": (
                    "from shop.inventory import stock_level\n"
                    "from shop.pricing import apply_tax\n\n\n"
                    "def order_total(items):\n"
                    '    return apply_tax(sum(i["price"] * i["qty"] for i in items))\n\n\n'
                    "def available(sku, stock):\n    return stock_level(sku, stock) > 0\n"
                ),
                "shop/inventory.py": (
                    "from shop.orders import order_total\n\n\n"
                    "def stock_level(sku, stock):\n    return stock.get(sku, 0)\n\n\n"
                    "def value(items):\n    return order_total(items)\n"
                ),
            },
        )

    def pr_e(r):
        _write(
            r,
            {
                "shop/utils.py": (
                    "import shlex\nimport subprocess\n\n\n"
                    "def run_report(cmd):\n"
                    "    return subprocess.run(shlex.split(cmd), capture_output=True)\n"
                )
            },
        )

    def pr_f(r):
        pr_a(r)
        pr_b(r)
        pr_d(r)
        pr_e(r)
        legacy = (r / "shop/legacy.py").read_text(encoding="utf-8")
        _write(
            r,
            {"shop/legacy.py": legacy + "\n\ndef legacy_label(value):\n    return str(value)\n"},
        )

    for (name, message), edit in zip(
        BRANCHES.items(), [pr_a, pr_b, pr_c, pr_d, pr_e, pr_f], strict=True
    ):
        _branch(repo, name, message, edit)
    return repo


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, help="Dossier du dépôt à créer (vide ou absent)")
    args = parser.parse_args()
    target = Path(args.output)
    if target.exists() and any(target.iterdir()):
        raise SystemExit(f"{target} n'est pas vide : choisissez un nouveau dossier.")
    repo = build_demo_repo(target)
    print(f"Dépôt créé : {repo}")
    for name, message in BRANCHES.items():
        print(f"  - {name:<24} {message}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
