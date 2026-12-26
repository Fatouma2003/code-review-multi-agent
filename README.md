# Code Review Multi-Agent

Projet 18 — Agent orchestrateur de revue de code et détection de régressions architecturales.

Quatre agents analysent une Pull Request GitHub (comparaison BASE/HEAD) et un synthétiseur produit la
décision finale, orchestrés par LangGraph avec Gemini. Une interface Flask locale permet de soumettre
une PR, suivre le job en arrière-plan et consulter/télécharger les rapports. Trois évaluateurs
CodeReviewer indépendants (MSG, CLS, REF) et une évaluation SWE-bench locale — diagnostic, génération
de patchs, validation statique et harness officiel Docker — sont fournis. Dans l'interface Flask,
une revue terminée peut enchaîner automatiquement ces évaluations datasets locales et publier leurs
rapports dédiés dans `/benchmarks`.

| Agent | Rôle | Partie déterministe | Rôle du LLM |
|---|---|---|---|
| Dépendances | régressions architecturales | graphes BASE/HEAD (Tree-sitter + NetworkX) | explications |
| Dette technique | complexité, taille, duplication | métriques Tree-sitter | explications |
| Sécurité | vulnérabilités, secrets | Semgrep | explications + recommandations |
| Synthétiseur | décision, risque, corrélation | faits, planchers de décision, couverture | corrélation et rédaction |

Les correctifs, l'architecture, les preuves d'exécution et les limites sont détaillés dans :
[`docs/AMELIORATIONS.md`](docs/AMELIORATIONS.md), [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md),
[`docs/IMPLEMENTATION_LOG.md`](docs/IMPLEMENTATION_LOG.md),
[`docs/VALIDATION_REPORT.md`](docs/VALIDATION_REPORT.md),
[`docs/EVALUATION_CODEREVIEWER.md`](docs/EVALUATION_CODEREVIEWER.md),
[`docs/EVALUATION_SWEBENCH.md`](docs/EVALUATION_SWEBENCH.md),
[`docs/RECETTE_COMPLETE.md`](docs/RECETTE_COMPLETE.md).

## Installation (Python 3.12)

Windows PowerShell :

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

Linux / macOS :

```bash
python3 -m venv .venv && source .venv/bin/activate
python -m pip install --upgrade pip && pip install -r requirements.txt
```

`requirements.txt` inclut les dépendances runtime (`Flask`, `pyarrow`, `google-genai`, `langgraph`,
parseurs Tree-sitter) et de test (`pytest`, `ruff`). Extras facultatifs : `pip install -e ".[dev]"`,
`".[security]"` (Semgrep local), `".[evaluation]"` (`datasets`, `swebench`, `pyarrow`).

## Configuration

Copier `.env.example` vers `.env` et renseigner `GITHUB_TOKEN`, `GOOGLE_API_KEY`, `LLM_MODEL`.
**Ne jamais versionner `.env` ni y écrire de secrets dans un rapport ou un log.** Les logs applicatifs
passent par un filtre de masquage (`src/core/redaction.py`). Réglages utiles (tous facultatifs) :
`LLM_MAX_CALLS_PER_ANALYSIS`, `LLM_MAX_INPUT_TOKENS`, `LLM_TIMEOUT_SECONDS`, `LLM_RETRY_ATTEMPTS`,
`LLM_THINKING_LEVEL`, `LLM_EXPLAIN_EXISTING`, `DEGRADE_ON_LLM_FAILURE`, `ARCHITECTURE_RULES_PATH`,
`SEMGREP_CONFIGS`, `DATASET_PIPELINE_ENABLED`, `DATASET_PIPELINE_LIMIT`, `DATASET_PIPELINE_SEED`,
`DATASET_PIPELINE_BOOTSTRAP`, `DATASET_PIPELINE_TIMEOUT_SECONDS`, `DATASET_PIPELINE_AGENTS`,
`DATASET_PIPELINE_CLS_ABLATIONS`, `DATASET_EVAL_DIR`, `SWEBENCH_RESOLUTION_DIR`,
`SWEBENCH_HARNESS_DIR`, `SWEBENCH_HARNESS_REPORT`.

## Revue d'une Pull Request (CLI)

```bash
# avec LLM (Gemini)
python -m scripts.run_full_review --pr https://github.com/OWNER/REPO/pull/123 --output reports/reviews

# mode sans LLM : 0 quota, 4 rapports déterministes + synthèse de repli
python -m scripts.run_full_review --pr https://github.com/OWNER/REPO/pull/123 --no-llm --output reports/offline
python scripts/check_review_report.py --dir reports/offline --mode offline
python scripts/show_review.py --dir reports/offline
```

Les rapports sont écrits dès qu'ils sont prêts (`dependency_*.json`, `debt_*.json`, `security_*.json`,
`synthesis_*.json`, plus `review_*.json`). Si le LLM échoue ou si le budget est insuffisant, la revue
aboutit avec les constats déterministes, les agents concernés dégradés et une synthèse de repli.
Scripts par agent : `scripts/run_dependency_pr.py`, `scripts/run_technical_debt.py`,
`scripts/run_security_pr.py`.

## Application web CodeGuard AI (React + API Flask)

Une application web autonome `frontend/` (React 18, Vite, React Router, Tailwind CSS, Axios,
Lucide React, i18next) consomme l'API REST Flask existante sans remplacer le moteur ni les
rapports persistés. L'interface historique Flask reste disponible en repli.

```bash
# 1) API Flask (dans le dépôt, venv Python déjà installé)
python scripts/run_ui.py --host 127.0.0.1 --port 5000

# 2) Frontend React (autre terminal)
cd frontend
npm install
npm run dev        # http://127.0.0.1:5173 (proxy /api vers Flask)
# ou : npm run build && npm run preview
```

Pages : Vue d'ensemble, Nouvelle analyse (suivi réel des 6 étapes), Problèmes détectés (filtres
et détails), Rapports (4 sections + détails techniques + PDF/JSON/ZIP), Historique, Paramètres,
et section secondaire « Évaluation du système » (CodeReviewer et SWE-bench séparés, lecture seule).
Langues : français par défaut, anglais, arabe avec RTL automatique. Notifications email
désactivées par défaut, activables par analyse ; SMTP configuré uniquement via `.env`
(voir `.env.example`). La génération PDF utilise reportlab à partir des rapports persistés,
dans la langue sélectionnée, sans modifier les originaux.

Documentation complète (architecture, routes API, fichiers créés/modifiés, variables, SMTP, PDF,
validation exécutée et limites) : [`docs/CODEGUARD_AI.md`](docs/CODEGUARD_AI.md).

## Interface Flask locale

```bash
python scripts/run_ui.py --host 127.0.0.1 --port 5000
# ouvrir http://127.0.0.1:5000
```

Fonctionnalités : formulaire PR/workspace/budget/mode sans LLM, case « Enchaîner automatiquement les
évaluations datasets après la revue » (cochée par défaut), réponse immédiate (303) et traitement
en arrière-plan, persistance `reports/{slug}/job.json` avec reprise signalée en erreur si le processus
s'est arrêté en cours de route, suivi d'avancement, affichage du rapport consolidé et téléchargement
sécurisé des quatre JSON (liste blanche + contrôle de chemin). Validation locale de l'URL GitHub, du
workspace et du budget ; en-têtes de sécurité (CSP, X-Frame-Options, X-Content-Type-Options,
Referrer-Policy). **Ne pas exposer ce serveur de développement sur une interface publique.**

### Pipeline automatique post-revue

Quand la revue d'une PR réussit et que l'option est demandée, `src/pipeline/dataset_suite.py`
lance **successivement** cinq évaluations locales dans un sous-processus par tâche, sérialisées entre
jobs par un verrou partagé :

1. CodeReviewer MSG sur `workspaces/eval/codereviewer/msg_test_subset.jsonl` ;
2. CodeReviewer CLS avec ablations réelles ;
3. CodeReviewer REF en mode déterministe (aucun appel LLM) ;
4. SWE-bench diagnostic des agents (sous-ensemble local) ;
5. SWE-bench validation statique des patchs persistés, combinée au dernier rapport harness officiel
   trouvé sous `reports/eval/swebench_resolution_harness/` s'il existe.

Chaque tâche écrit son rapport dans `reports/eval/<report_id>/` avec un identifiant propre au job
(`<préfixe>_<slug>_<jeton>`), sans jamais écraser un rapport existant, et son journal masqué dans
`reports/<slug>/eval_logs/<tâche>.log`. Les métriques portent sur des sous-ensembles locaux de
référence et sont **indépendantes de la PR soumise** : elles ne lui sont pas attribuées. Le nombre
d'échantillons CodeReviewer est borné par `DATASET_PIPELINE_LIMIT` (5 par défaut pour garder un
enchaînement réactif ; augmenter jusqu'à 30 reproduit les sous-ensembles validés, au prix d'un temps
Semgrep nettement plus long). Un échec ou une entrée manquante est marqué `error`/`unavailable` par
tâche (`partial` au niveau du pipeline) sans modifier le statut de la revue ni supprimer ses rapports.
Le détail (statut, durée, lien « Consulter » vers `/benchmarks/<task>/<report_id>`) est affiché sur
la page du job ; un timeout par tâche est configurable via `DATASET_PIPELINE_TIMEOUT_SECONDS`.
Smoke réel local à 5 échantillons (2026-12-25) : cinq tâches `done` en 686,41 s (~11 min 26 s),
cinq rapports valides et pages `/benchmarks` rendues ; ce smoke valide le runner et le rendu, le
chaînage Flask complet étant couvert par les tests avec revue simulée.

> Limites : le harness Docker n'est jamais relancé automatiquement ; la résolution officielle n'est
> confirmée que si un rapport harness persistant est trouvé. Sans ce rapport, la tâche statique
> l'indique explicitement. REF déterministe ne produit pas de correctif (`no_change`) : un raffinement
> valide n'est pas un bug résolu.

Tableau de bord des benchmarks persistés (lecture seule, aucun recalcul de métriques) :

- `/benchmarks` : synthèse des rapports et synthèses explicatives, sans score global mixte ;
- `/benchmarks/<task>` et `/benchmarks/<task>/<report_id>` : graphiques/tableaux, définitions,
  exclusions, limites et exemples (tâches `cls`, `msg`, `ref`, `swebench`) ;
- `/benchmarks/agents` : statistiques MSG par agent et ablations CLS persistées ;
- `/benchmarks/history` : rapports d'évaluation et revues enregistrées ;
- `/benchmarks/<task>/<report_id>/instance/<index>` : détail d'un exemple persisté.

Seuls les rapports `reports/eval/<report_id>/results.json` dont l'identifiant commence par
`codereviewer_cls`, `codereviewer_msg`, `codereviewer_ref` ou `swebench_` sont lus, avec contrôle du
parent résolu (pas de traversée ni de lien symbolique hors dossier autorisé). Un rapport d'ancien
schéma est affiché partiellement sans recalcul ; un dénominateur nul est masqué et expliqué.

## Évaluation CodeReviewer (indépendante du workflow)

Les modules `src/evaluation/` et `src/datasets/` ne sont jamais importés par le workflow normal
(vérifié par `tests/test_module_independence.py`). Les archives brutes ne sont ni modifiées ni
extraites intégralement ; un sous-ensemble reproductible est lu en flux depuis les ZIP :

```bash
python scripts/prepare_codereviewer_subsets.py --limit 30 --scan 300 --seed 0
# -> workspaces/eval/codereviewer/{msg,cls,ref}_test_subset.jsonl

# MSG : génération de commentaires, sans LLM par défaut
python scripts/run_codereviewer_msg_eval.py --data workspaces/eval/codereviewer/msg_test_subset.jsonl \
    --seed 0 --agents technical_debt,security --bootstrap 300 --output reports/eval/codereviewer_msg
# CLS : qualité de diff sur les vrais labels y
python scripts/run_codereviewer_cls_eval.py --data workspaces/eval/codereviewer/cls_test_subset.jsonl \
    --seed 0 --agents technical_debt,security --bootstrap 300 --output reports/eval/codereviewer_cls
# REF : raffinement, baseline déterministe (no_change) ou mode LLM borné
python scripts/run_codereviewer_ref_eval.py --data workspaces/eval/codereviewer/ref_test_subset.jsonl \
    --seed 0 --mode deterministic --output reports/eval/codereviewer_ref
python scripts/run_codereviewer_ref_eval.py --data workspaces/eval/codereviewer/ref_test_subset.jsonl \
    --limit 3 --seed 0 --mode llm --max-llm-calls 3 --output reports/eval/codereviewer_ref_llm
```

`scripts/run_codereviewer_eval.py` reste une façade de compatibilité (MSG + estimation de qualité).
Des passages à 200 échantillons par tâche sont également exécutés sur des sous-ensembles locaux
dédiés (`workspaces/eval/codereviewer_200/`, sorties `reports/eval/codereviewer_*_200/`).
Pour rejouer uniquement l'appariement MSG sur des constats persistés, sans réexécuter les agents ni
appeler un LLM : ajouter `--from-results reports/eval/codereviewer_msg/results.json` à
`scripts/run_codereviewer_msg_eval.py` (le rapport conserve les constats, ajoute les diagnostics
d'appariement et les statistiques par agent).

Résultats réels et limites : [`docs/EVALUATION_CODEREVIEWER.md`](docs/EVALUATION_CODEREVIEWER.md).

Les rapports `reports/eval/codereviewer_cls/`, `codereviewer_msg/`, `codereviewer_ref/` et leurs
variantes `_200/` sont consultables dans Flask (`/benchmarks`). `codereviewer_cls_200` et
`codereviewer_ref_llm` restent d'ancien schéma et sont affichés en lecture partielle.

## Évaluation SWE-bench locale (harness officiel)

Les fichiers Parquet locaux `datasets/raw/swebench/*.parquet` sont lus en flux par `pyarrow`.

```bash
python scripts/select_swebench_subset.py --dataset datasets/raw/swebench/test-00000-of-00001.parquet \
    --count 5 --seed 0 --output workspaces/eval/swebench/subset.json
python scripts/run_swebench_diagnosis.py --dataset workspaces/eval/swebench/subset.json \
    --repos-dir workspaces/eval/swebench/repos --output reports/eval/swebench_diagnosis

# génération de patchs (plafonnée) puis validation statique
python scripts/run_swebench_resolution.py --dataset workspaces/eval/swebench/subset.json \
    --repos-dir workspaces/eval/swebench/repos --max-llm-calls 10 \
    --output reports/eval/swebench_resolution
python scripts/run_swebench_static_eval.py --dataset workspaces/eval/swebench/subset.json \
    --predictions reports/eval/swebench_resolution/predictions.jsonl \
    --generation-results reports/eval/swebench_resolution/results.json \
    --repos-dir workspaces/eval/swebench/repos \
    --harness-report reports/eval/swebench_resolution_harness/harness/agents-patchgen-gemini-3.5-flash-lite.agents-pred-wrapper2-20261225.json \
    --output reports/eval/swebench_static
```

Le harness officiel `swebench==5.0.2` est installé dans l'environnement isolé `.venv-swebench/` ;
sous Windows, le projet utilise le wrapper `src/datasets/swe_bench/_harness_entry.py` (LF pour
`eval.sh`/`patch.diff`, UTF-8 pour les sorties du harness). Le sous-ensemble local historique ne
contenant pas les champs requis par `swebench 5.x` (`image`, `eval_script`, ...), préparer le JSON
dérivé depuis le dataset Hugging Face officiel sans toucher aux archives :

```bash
.venv-swebench/Scripts/python.exe scripts/prepare_swebench_harness_subset.py \
    --ids-from workspaces/eval/swebench/subset.json \
    --output workspaces/eval/swebench/harness_subset.json
python scripts/run_swebench_resolution.py --check-env \
    --harness-python .venv-swebench/Scripts/python.exe
python scripts/run_swebench_resolution.py --evaluate-only \
    --predictions reports/eval/swebench_resolution/predictions.jsonl \
    --harness-dataset workspaces/eval/swebench/harness_subset.json \
    --harness-python .venv-swebench/Scripts/python.exe \
    --output reports/eval/swebench_resolution_harness \
    --model-name agents-patchgen-gemini-3.5-flash-lite \
    --run-id agents-pred-wrapper2-20261225 --max-workers 1
```

Résultat réel du sous-ensemble de 5 instances (2026-12-25) : 5 soumis, 4 jugés, **1 résolu**
(`pallets__flask-4169`), 3 non résolus, 1 patch vide, 0 erreur. Ce résultat mesure le composant de
génération de patchs + LLM, pas les quatre agents de revue, et n'est pas extrapolable au dataset
complet. Détails et limites : [`docs/EVALUATION_SWEBENCH.md`](docs/EVALUATION_SWEBENCH.md).

## Tests et qualité

```bash
python -m pytest -q          # inclut les tests d'intégration Semgrep locaux si Semgrep est installé
python -m ruff check .
```

Contrôles préalables utiles :
`python scripts/check_security_setup.py` (Semgrep/règles locales, sans LLM),
`python scripts/check_llm_setup.py` (1 appel Gemini court, sans afficher la clé).

## Limites principales

- Les analyseurs de dépendances et de dette reposent sur la structure syntaxique et des heuristiques ;
  ils ne prouvent pas les dépendances dynamiques ni la sémantique métier.
- Une absence d'alerte ne garantit pas l'absence de régression ; un langage non analysé est signalé.
- Les évaluations CodeReviewer portent sur de petits sous-ensembles locaux (30 et 200 échantillons
  selon la tâche, 3 pour REF LLM) et la similarité MSG est lexicale : ce ne sont pas des scores sur
  le dataset complet.
- SWE-bench : le harness officiel a jugé 4 instances sur 5 (1 résolue, 3 non résolues, 1 patch vide)
  sur un sous-ensemble de 5 ; ce n'est pas un classement SWE-bench et il mesure le générateur de
  patchs + LLM, pas les agents de revue. Un patch applicable ou syntaxiquement valide n'est **pas**
  un bug résolu.
- Voir [`docs/VALIDATION_REPORT.md`](docs/VALIDATION_REPORT.md) pour les sorties réelles et les skips.

## Démo statique du module d’évaluation

Une démo autonome est disponible dans [`demo/index.html`](demo/index.html). Elle présente les six
catégories, les indicateurs réels des 15 rapports persistés, les graphiques et les avertissements
scientifiques sans nécessiter de backend, de base SQLite ou de clé API.

Publication GitHub Pages : [`demo/README.md`](demo/README.md) et workflow
[`.github/workflows/pages.yml`](.github/workflows/pages.yml).
