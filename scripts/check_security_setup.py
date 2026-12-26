# ruff: noqa: E501
"""Contrôle de l'agent Sécurité AVANT une vraie revue : Semgrep installé, règles actives, détection.

Soumet à l'analyseur des extraits Python volontairement vulnérables et un extrait propre, puis
indique pour chacun s'il a été détecté. Aucun appel LLM, aucun accès à GitHub.

  python scripts/check_security_setup.py                       # règles de SEMGREP_CONFIGS (.env)
  python scripts/check_security_setup.py --config config/semgrep/local_rules.yaml
  python scripts/check_security_setup.py --config p/security-audit --config p/secrets --config p/python

Code de sortie : 0 = contrôle réussi, 1 = fichier propre signalé ou erreur d'analyse,
2 = au moins un extrait vulnérable non détecté (--strict seulement).
"""

import argparse
import os
import shutil
import subprocess
import sys

import _bootstrap  # noqa: F401
from dotenv import load_dotenv
from src.analyzers.security.analysis import SecurityAnalyzer
from src.analyzers.security.models import SecurityRules
from src.analyzers.security.semgrep_runner import semgrep_executable

# (nom, vulnérable ?, couvert par les règles locales ?, code)
SNIPPETS = [
    ("shell_true.py", True, True, "import subprocess\n\ndef run(cmd):\n    subprocess.run(cmd, shell=True)\n"),
    ("eval_input.py", True, True, "def calc(user_input):\n    return eval(user_input)\n"),
    ("exec_input.py", True, True, "def run(code):\n    exec(code)\n"),
    ("os_system.py", True, True, "import os\n\ndef run(cmd):\n    os.system(cmd)\n"),
    ("aws_key.py", True, True, 'AWS_ACCESS_KEY_ID = "AKIAABCDEFGHIJKLMNOP"\n'),
    ("private_key.py", True, True, 'KEY = "-----BEGIN RSA PRIVATE KEY-----\\nMIIE..."\n'),
    ("sql_format.py", True, True, "def get(cursor, user_id):\n    cursor.execute(\"SELECT * FROM users WHERE id = %s\" % user_id)\n"),
    ("pickle_loads.py", True, True, "import pickle\n\ndef load(data):\n    return pickle.loads(data)\n"),
    ("yaml_load.py", True, True, "import yaml\n\ndef load(data):\n    return yaml.load(data)\n"),
    ("weak_hash.py", True, True, "import hashlib\n\ndef h(p):\n    return hashlib.md5(p.encode()).hexdigest()\n"),
    ("tls_off.py", True, True, "import requests\n\ndef get(url):\n    return requests.get(url, verify=False)\n"),
    ("ssl_unverified.py", True, True, "import ssl\n\nctx = ssl._create_unverified_context()\n"),
    ("clean.py", False, False, "import subprocess\n\ndef run(args):\n    return subprocess.run(args, check=True)\n"),
]  # fmt: skip


def main() -> int:
    load_dotenv()
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--config", action="append", help="Règle ou pack Semgrep (répétable)")
    p.add_argument(
        "--strict", action="store_true", help="Échoue si un extrait vulnérable n'est pas détecté"
    )
    args = p.parse_args()

    configs = args.config or [
        c.strip() for c in os.environ.get("SEMGREP_CONFIGS", "").split(",") if c.strip()
    ]
    rules = SecurityRules(semgrep_configs=configs or None)
    local_only = bool(configs) and all(
        c.endswith((".yaml", ".yml")) or os.path.isdir(c) for c in configs
    )

    executable = semgrep_executable()
    found = shutil.which(executable) or os.path.exists(executable)
    print(f"Semgrep : {executable if found else 'INTROUVABLE'}")
    if not found:
        print("  -> installez-le (pip install semgrep ; sous Windows, préférez WSL2).")
        return 1
    version = subprocess.run([executable, "--version"], capture_output=True, text=True, check=False)
    print(f"Version : {version.stdout.strip() or version.stderr.strip()[:120]}")
    print(
        f"Règles  : {rules.configured_rules()}"
        + ("  (locales : couverture étendue hors ligne)" if local_only else "  (registre : réseau requis)")
    )

    analyzer = SecurityAnalyzer(rules=rules)
    try:
        result = analyzer.analyze({name: code for name, _, _, code in SNIPPETS})
    except Exception as exc:  # noqa: BLE001 - message lisible plutôt qu'une trace Python
        print(f"\nÉCHEC de l'analyse Semgrep : {exc}")
        print("  -> vérifiez le nom des règles (fichier existant, ou pack du registre p/...) et")
        print("     l'accès Internet si vous utilisez des packs du registre.")
        return 1
    by_file: dict[str, list[str]] = {}
    for f in result.findings:
        by_file.setdefault(f.file or "?", []).append(f"{f.severity}:{f.title[:50]}")

    print("\nExtrait          Attendu     Résultat")
    exit_code = 0
    for name, vulnerable, local_ok, _ in SNIPPETS:
        hits = by_file.get(name, [])
        expected = "vulnérable" if vulnerable else "propre"
        if not vulnerable:
            verdict = "OK (rien)" if not hits else "FAUX POSITIF"
            exit_code = exit_code or (0 if not hits else 1)
        elif local_only and not local_ok:
            verdict = f"détecté ({len(hits)})" if hits else "non couvert par les règles locales"
        else:
            verdict = f"détecté ({len(hits)})" if hits else "NON DÉTECTÉ"
            if not hits and args.strict:
                exit_code = exit_code or 2
        print(f"{name:<16} {expected:<11} {verdict}")
        for hit in hits[:2]:
            print(f"{'':<28}- {hit}")
    if result.analysis_errors:
        print("\nErreurs d'analyse :")
        for error in result.analysis_errors[:5]:
            print(f"  - {error}")
        exit_code = exit_code or 1
    print("\nContrôle", "RÉUSSI" if exit_code == 0 else f"À CORRIGER (code {exit_code})")
    return exit_code


if __name__ == "__main__":
    sys.exit(main())