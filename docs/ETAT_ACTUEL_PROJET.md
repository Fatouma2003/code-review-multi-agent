# État actuel du projet et synthèse des modifications

**Date de synthèse : 2026-12-25**
**Projet :** Agent orchestrateur de revue de code et détection de régressions architecturales
**Périmètre :** dépôt local `code-review-multi-agent-improved`, environnement Windows + Python 3.12 (`.venv/`)

Ce document rassemble dans un seul fichier :
- les éléments ajoutés et les fichiers modifiés ;
- l'architecture et les fonctionnalités actuellement présentes ;
- les données et rapports produits ;
- les validations réellement exécutées et leurs résultats ;
- l'état opérationnel actuel, les blocages externes et les limites ;
- les commandes principales de reproduction.

Il ne contient aucun secret et ne remplace pas les rapports détaillés (`docs/VALIDATION_REPORT.md`,
`docs/IMPLEMENTATION_LOG.md`, `docs/EVALUATION_*.md`).

---

## 1. Résumé exécutif

Le projet est actuellement **fonctionnel de bout en bout en local** :

- les quatre agents historiques sont conservés : **Dépendances**, **Dette technique**, **Sécurité**,
  **Synthétiseur** ;
- leurs prompts et règles métier n'ont pas été supprimés ni remplacés par des heuristiques ;
- les analyseurs déterministes restent majoritaires (Tree-sitter, NetworkX, Semgrep, métriques,
  graphe d'imports) et le LLM n'intervient que pour l'interprétation et la synthèse ;
- la CLI permet une revue complète avec LLM ou hors ligne (`--no-llm`), avec budget d'appels borné ;
- une interface **Flask locale** est livrée avec jobs en arrière-plan, téléchargement sécurisé des
  rapports et **enchaînement automatique des évaluations datasets locales** après une revue réussie
  (pipeline séquentiel sérialisé entre PR, rapports dédiés consultables dans `/benchmarks`) ;
- les trois tâches **CodeReviewer** (MSG, CLS, REF) disposent d'évaluateurs indépendants ;
- **SWE-bench** dispose d'un diagnostic, d'un générateur de patchs, d'une validation statique et du
  **harness officiel exécuté sous Windows/Docker** (`swebench 5.0.2` dans `.venv-swebench/`) : sur le
  sous-ensemble de 5 instances, 4 sont jugées et **1 est résolue** (`pallets__flask-4169`), 3 non
  résolues, 1 patch vide, 0 erreur ;
- l'agent Sécurité a été étendu à **13 règles locales** et accepte les packs Semgrep du registre via
  `SEMGREP_CONFIGS` ou `--semgrep-config` ;
- une **PR GitHub réelle (`algodelinux/Cubic#1`)** a été testée hors ligne et avec LLM borné ;
- l'état final des contrôles est : **503 tests passés**, Ruff sans erreur, compilation/imports OK,
  scan secrets sans occurrence.

**Point d'honnêteté scientifique :** la seule résolution SWE-bench confirmée par tests est
`pallets__flask-4169` (1/5, sous-ensemble de 5) et elle mesure le générateur de patchs + LLM, pas les
quatre agents de revue ; les métriques CodeReviewer portent sur des sous-ensembles locaux de 30 et 200
échantillons et ne sont pas extrapolables aux datasets complets.

---

## 2. Architecture et composants actuellement présents

### 2.1 Agents et orchestration

| Composant | Fichiers principaux | Rôle actuel |
|---|---|---|
| Orchestration | `src/orchestration/workflow.py`, `state.py` | Workflow LangGraph, isolation des erreurs par agent, budget réservé, sauvegarde progressive, synthèse de repli |
| Agent Dépendances | `src/agents/dependency_agent/` | Détection des imports cassés, cycles, violations de couches |
| Agent Dette technique | `src/agents/technical_debt_agent/` | Complexité, taille, duplication, maintenabilité |
| Agent Sécurité | `src/agents/security_agent/` | Semgrep local ou registre, comparaison BASE/HEAD, interprétation LLM |
| Synthétiseur | `src/agents/synthesizer_agent/` | Agrégation, décomptes, décision/risque, texte final |
| Services | `src/services/github_service.py`, `llm_service.py`, `file_alignment.py` | Accès PR GitHub, appels LLM avec budget, alignement des fichiers BASE/HEAD |
| Rédaction | `src/core/redaction.py` | Masquage central des secrets dans logs, erreurs, rapports, HTML et `job.json` |

### 2.2 Analyseurs déterministes

- **Dépendances** : `src/analyzers/dependency/` — résolution d'imports, graphe NetworkX, comparaison.
- **Dette technique** : `src/analyzers/quality/` — métriques multi-langages, duplication, comparaison
  BASE/HEAD, stabilité des identifiants.
- **Sécurité** : `src/analyzers/security/` — Semgrep, normalisation des constats, comparaison
  BASE/HEAD, empreintes et statuts `NEW` / `MODIFIED` / `EXISTING` / `FIXED`.
- **Langages** : `src/language_engine/` — parseurs Tree-sitter et adaptateurs pour Python, JavaScript,
  TypeScript, Java, C, C++, C#, Go, PHP, Ruby, Rust.

### 2.3 Évaluation et datasets

- **Évaluation générique** : `src/evaluation/` — taxonomie, similarité, appariement, métriques,
  rapports, vue de revue, acceptation de rapports.
- **CodeReviewer** : `src/datasets/code_reviewer/` — chargement, normalisation, évaluateurs MSG/CLS/REF,
  moteur de raffinement.
- **SWE-bench** : `src/datasets/swe_bench/` — lecture Parquet en flux, workspace Git, diagnostic,
  génération de patchs, harness officiel (wrapper Windows `_harness_entry.py`), validation statique.

### 2.4 Interface et scripts

- **Interface Flask locale** : `src/ui/app.py`, `src/ui/jobs.py`, `src/ui/benchmarks.py`,
  `src/ui/templates/` (dont `_charts.html` et six pages `benchmark_*.html`), `src/ui/static/style.css`,
  lanceur `scripts/run_ui.py`.
- **Pipeline automatique post-revue** : `src/pipeline/__init__.py`, `src/pipeline/dataset_suite.py` —
  exécute séquentiellement MSG, CLS (ablations), REF déterministe, diagnostic SWE-bench et validation
  statique/résolution persistée via les scripts CLI en sous-processus, avec verrou partagé entre jobs,
  sorties dédiées `reports/eval/<report_id>/` et journaux masqués `reports/<slug>/eval_logs/`.
- **CLI de revue** : `scripts/run_full_review.py`.
- **Contrôles** : `scripts/check_review_report.py`, `check_security_setup.py`, `check_llm_setup.py`.
- **Évaluation** : scripts `run_codereviewer_*.py`, `prepare_codereviewer_subsets.py`,
  `select_swebench_subset.py`, `prepare_swebench_harness_subset.py`, `run_swebench_diagnosis.py`,
  `run_swebench_resolution.py`, `run_swebench_static_eval.py`.
- **Démonstration** : `scripts/make_demo_pr_repo.py`, `scripts/run_*_pr.py`, `scripts/show_review.py`.

---

## 3. Tous les ajouts et modifications réalisés

### 3.1 Appariement BASE/HEAD et stabilité des constats

**Ajouté :**
- `src/core/matching.py` : appariement un pour un des constats BASE/HEAD.
- Champ optionnel `Finding.fingerprint` dans `src/core/schemas.py`.

**Modifié :**
- Les clés d'appariement ne dépendent plus du numéro de ligne pour la dette technique et gèrent les
  occurrences multiples en sécurité.
- Ordre d'appariement : empreinte exacte → même groupe dans l'ordre des lignes (`MODIFIED`) → reste
  (`NEW`/`FIXED`).
- Des empreintes sont dérivées pour les constats qui n'en fournissent pas.

**Effet :** réduction des faux `NEW`/`FIXED` et des faux négatifs lors des renommages ou déplacements.

### 3.2 Agent Dette technique

**Modifié :**
- `src/analyzers/quality/metrics.py` : noms qualifiés `Classe.méthode`, fonctions anonymes nommées,
  comptage des nœuds de décision par langage, lecture correcte des opérateurs logiques.
- `src/analyzers/quality/analysis.py` : empreintes stables pour fonctions et duplication, identifiants
  uniques en cas de noms identiques.
- `src/analyzers/quality/comparison.py` : une mesure en hausse devient `MODIFIED` ; une mesure en
  baisse reste `EXISTING` avec mention d'amélioration partielle.
- Modèles et duplication ajustés en cohérence.

**Effet :** les identifiants de constats diffèrent des anciens rapports ; les constats sont plus
stables entre BASE et HEAD.

### 3.3 Agent Sécurité

**Ajouté / étendu :**
- `config/semgrep/local_rules.yaml` : passage de 3 à **13 règles locales** :
  1. `subprocess` avec `shell=True` ;
  2. `eval()` ;
  3. clé AWS codée en dur ;
  4. clé privée codée en dur ;
  5. `os.system()` ;
  6. `exec()` ;
  7. injection SQL par `%`, `.format`, `+` ou f-string ;
  8. désérialisation `pickle` / `_pickle` / `dill` / `marshal` ;
  9. `yaml.load` non sûr et `Loader` dangereux ;
  10. MD5 faible ;
  11. SHA-1 faible ;
  12. requête avec `verify=False` ;
  13. contexte SSL non vérifié (`CERT_NONE`, `_create_unverified_context`).
- `src/analyzers/security/analysis.py` : catégorie `deserialization` reconnue avant `injection`.
- `src/evaluation/runner.py` : glossaires anglais `cryptography` et `insecure_configuration`.
- `scripts/check_security_setup.py` : 12 extraits vulnérables + `clean.py`, tous couverts.

**Modifié :**
- `src/analyzers/security/models.py`, `comparison.py`, `semgrep_runner.py` :
  - seconde occurrence d'une même règle dans un fichier traitée comme `NEW` ;
  - secret Semgrep de confiance HIGH escaladé en `CRITICAL` ;
  - dédoublonnage des alertes et signalement de troncature ;
  - vérification réseau de version Semgrep désactivée ;
  - recherche de l'exécutable Semgrep dans le venv ;
  - environnement du sous-processus Semgrep limité par liste blanche ;
  - packs registre activables via `SEMGREP_CONFIGS` ou `--semgrep-config` ;
  - profil par défaut : règles locales pour permettre les tests hors ligne.
- `config/settings.py` : réglages `semgrep_configs`, budget, modèle, niveaux de dégradation, etc.

**Validation du profil non local :**
- packs seuls (`p/security-audit`, `p/secrets`, `p/python`) : **8/12** extraits détectés, `clean.py`
  propre, `--strict` code 2 ; motifs manqués : `os_system`, `private_key`, `sql_format`, `yaml_load` ;
- profil combiné règles locales + packs : **12/12** détectés, `clean.py` propre, code 0, avec
  doublons sur les motifs communs.

### 3.4 Agents LLM

**Modifié :**
- **Dette et Sécurité** : les constats `EXISTING` ne sont plus envoyés au LLM par défaut
  (`LLM_EXPLAIN_EXISTING=false`, `explain_existing=False`) ; le résumé le signale.
- **Sécurité** : recommandation Semgrep conservée ; recommandation LLM déplacée dans l'explication ;
  `max_tokens` aligné sur la limite du modèle ; lots limités à 12 constats.
- **Dépendances** : avertissement lorsque des constats ne sont pas transmis au LLM.
- **Prompts et schémas métier** : conservés.

### 3.5 Synthétiseur

**Ajouté :**
- `src/agents/synthesizer_agent/facts.py` : calcul déterministe des faits (décomptes, couverture,
  causes, constats bloquants).

**Modifié :**
- `src/agents/synthesizer_agent/agent.py`, `prompts.py`, `schemas.py` :
  - prompt compacté et borné à 60 000 caractères ;
  - champ `finding_ids` pour relier la synthèse aux sources ;
  - recalage des gravités/statuts depuis les sources ;
  - ajout des constats `NEW`/`MODIFIED` ≥ medium omis par le LLM ;
  - planchers de décision et de risque ;
  - compteurs recalculés ;
  - relance corrective conditionnelle ;
  - synthèse de repli déterministe en cas d'échec LLM.

### 3.6 Workflow, budget et robustesse

**Modifié :**
- `src/orchestration/workflow.py`, `state.py` :
  - même ordre de nœuds et mêmes agents ;
  - règles de couches chargées ;
  - alignement BASE/HEAD sur les renommages pour dette et sécurité ;
  - transmission des fichiers trop gros, binaires ou illisibles ;
  - sauvegarde de chaque rapport dès production ;
  - dégradation par agent en cas d'échec LLM (`DEGRADE_ON_LLM_FAILURE`) ;
  - budget global réservé par agent ;
  - agents non financés signalés ;
  - statut d'agent `_agent_status` sans modifier les constats ;
  - `LLM_THINKING_LEVEL` configurable.
- `src/services/llm_service.py` : budget, réservation, comptage exact des appels, gestion des erreurs.
- `src/services/file_alignment.py` : alignement des fichiers BASE/HEAD.
- `src/services/github_service.py` : conservé.

### 3.7 Sécurité, anonymisation et rédaction

**Ajouté :**
- `src/core/redaction.py` :
  - `mask_secrets` : jetons GitHub/Gemini, clés AWS, clés privées PEM, en-têtes d'autorisation,
    affectations sensibles, chaînes à forte entropie ;
  - `mask_finding_payload` : assainissement des constats persistés ;
  - `RedactingFilter` : filtre de logs et de traces d'exception ;
  - `install_redacting_filter`.

**Modifié :**
- logs du workflow et des agents filtrés ;
- erreurs masquées et tronquées ;
- rapports persistés assainis ;
- scripts protégés par le filtre ;
- interface Flask : erreurs de jobs masquées ;
- tests dédiés : `tests/core/test_redaction.py`,
  `tests/analyzers/test_security_subprocess_env.py`,
  `tests/integration/test_workflow_resilience.py`.

### 3.8 Évaluateurs CodeReviewer indépendants

**Ajouté :**
- `src/datasets/code_reviewer/evaluate_msg.py` : MSG, appariement par agent, métriques par catégorie,
  intervalles bootstrap, `matches.csv`.
- `src/datasets/code_reviewer/evaluate_cls.py` : CLS sur les vrais labels `y`, matrice de confusion,
  exactitude, précision, rappel, F1, MCC, prévalence, taux d'alerte, baseline « toujours alerter »,
  bootstrap, exclusion des erreurs d'agent.
- `src/datasets/code_reviewer/evaluate_ref.py` : métriques REF, contrôle syntaxique, comparaison
  indicative au correctif de référence.
- `src/datasets/code_reviewer/refinement.py` : `CodeRefinementEngine` :
  - mode déterministe par éditions exactes ;
  - mode LLM borné avec contrôle de taille avant appel ;
  - marqueurs anti-injection ;
  - validation de chemins, motif unique, application sur copie ;
  - syntaxe Tree-sitter, diff unifié ;
  - statuts `ok`, `no_change`, `parse_error`, `invalid_edit`, `syntax_error`, `llm_error`,
    `budget_exhausted`.
- Scripts :
  - `scripts/prepare_codereviewer_subsets.py` ;
  - `scripts/run_codereviewer_msg_eval.py` ;
  - `scripts/run_codereviewer_cls_eval.py` ;
  - `scripts/run_codereviewer_ref_eval.py`.
- `src/datasets/code_reviewer/ref_isolation.py` : `GenerationRequest` sans champs de référence,
  `EvaluationReference` réservé à l'évaluateur, garde-fou de champs interdits.
- Compléments 19–21 : classe positive CLS empirique et conversion constat actif ≥ `MEDIUM` ;
  baselines, sous-groupes et ablations réelles dans `evaluate_cls.py` ; matching configurable MSG
  avec enregistrements par association et statistiques globales/par agent (`evaluate_msg.py`) ;
  dimensions séparées REF (`evaluate_ref.py`) et tests fonctionnels marqués indisponibles.
- Tests : `tests/datasets/test_codereviewer_evaluators.py`,
  `tests/datasets/test_refinement_engine.py`, extension de `tests/test_module_independence.py`.

**Conservé / adapté :**
- `scripts/run_codereviewer_eval.py` reste une façade de compatibilité ;
- `src/datasets/code_reviewer/evaluate.py`, `loader.py`, `normalize.py` conservés/adaptés.

### 3.9 SWE-bench local et harness officiel

**Ajouté :**
- `src/datasets/swe_bench/offline_eval.py` : validation statique des patchs dans un worktree, contrôle
  des chemins, refus des tests, syntaxe Python via Tree-sitter, comparaison indicative à la référence.
- `scripts/run_swebench_static_eval.py` : exécution de cette validation.
- `scripts/select_swebench_subset.py` : sélection reproductible du sous-ensemble local.
- `scripts/prepare_swebench_harness_subset.py` : extraction en flux des mêmes identifiants depuis le
  dataset Hugging Face officiel vers `workspaces/eval/swebench/harness_subset.json` (le Parquet local
  n'a pas les champs `image`/`eval_script`/`eval_type`/`log_parser` requis par `swebench 5.x`).
- `src/datasets/swe_bench/_harness_entry.py` : wrapper Windows (LF pour `eval.sh`/`patch.diff`,
  UTF-8 lecture/écriture pour `test_output.txt`, `report.json`, `run_instance.log`) ; sélectionné par
  `harness.py` sous Windows ; paquet officiel `.venv-swebench` non modifié.
- `src/datasets/swe_bench/spaces.py` : séparation explicite `GenerationInstance` /
  `EvaluationReference`, garde-fou anti-fuite.
- `src/datasets/swe_bench/states.py` : 12 états de validation, `static_validation_states`,
  `official_states_for_instance`, agrégation à taux et dénominateurs distincts.
- Tests : `tests/datasets/test_swebench_offline_eval.py`, `test_swebench_diagnose.py`,
  `test_swebench_resolution.py` (dont test de non-régression LF/UTF-8 du wrapper),
  `tests/datasets/test_swebench_spaces_states.py` (anti-fuite, commit exact, nettoyage, états).

**Modifié :**
- `src/datasets/swe_bench/loader.py` : lecture Parquet en flux avec `pyarrow` (lots de 64), JSON/JSONL.
- `src/datasets/swe_bench/workspace.py` : `RepoCache.root` résolu en chemin absolu pour éviter les
  clones imbriqués et les worktrees invalides.
- `diagnose.py`, `resolution.py`, `harness.py`, `patch_generator.py`, `scripts/run_swebench_diagnosis.py`,
  `scripts/run_swebench_resolution.py` : diagnostic, génération bornée, prérequis harness,
  exécution officielle (`--evaluate-only`) et métriques de résolution issues du rapport du harness.

### 3.10 Interface Flask locale

**Ajouté :**
- `src/ui/__init__.py`, `src/ui/app.py`, `src/ui/jobs.py`, `src/ui/benchmarks.py` ;
- `src/ui/templates/base.html`, `index.html`, `job.html`, `report.html`, `_charts.html`,
  `benchmark_synthesis.html`, `benchmark_task.html`, `benchmark_agents.html`,
  `benchmark_history.html`, `benchmark_instance.html` ;
- `src/ui/static/style.css` ;
- `scripts/run_ui.py` ;
- `tests/ui/test_app.py` (23 tests), `tests/ui/test_benchmarks.py` (12 tests),
  `tests/ui/test_dataset_pipeline.py` (12 tests), soit 47 tests UI.

**Fonctionnalités :**
- validation locale d'URL GitHub, workspace et budget ;
- pages liste, détail de job, rapport ;
- soumission de job en arrière-plan avec persistance atomique `job.json` ;
- reprise d'un job interrompu en `status="error"` avec `interrupted=True` ;
- refus des conflits de PR active ;
- téléchargement limité aux quatre rapports connus, avec confinement des chemins ;
- échappement Jinja et en-têtes CSP / `X-Frame-Options: DENY` ;
- masquage des erreurs dans l'interface ;
- absence de rapports gérée sans exception ;
- tableau de bord `/benchmarks` : synthèse, pages par tâche et rapport, comparaison des agents,
  historique, détail d'instance ; lecture seule des `results.json` persistés autorisés (préfixes
  `codereviewer_cls`, `codereviewer_msg`, `codereviewer_ref`, `swebench_`), contrôle du parent
  résolu, aucun recalcul ; états `ok`/`partial`/`unavailable`/`empty`/`error`, dénominateur nul
  masqué avec explication, anciens schémas partiels, synthèse sans score global mixte.
- Pipeline automatique post-revue (`src/pipeline/dataset_suite.py`) :
  - case `run_datasets` cochée par défaut sur le formulaire ; un POST sans cette case n'exécute pas
    les datasets ;
  - après persistance des rapports de revue, cinq tâches séquentielles : MSG, CLS avec ablations,
    REF déterministe, diagnostic SWE-bench (sous-ensemble local), validation statique SWE-bench
    combinée au dernier rapport harness officiel persistant s'il existe ;
  - identifiants de rapports uniques par job (`prefix_slug_token`), aucun écrasement de rapport
    existant ; entrées manquantes `unavailable` (jamais zéro), échec/timeout `error` par tâche ;
  - verrou partagé : les suites de plusieurs PR s'exécutent successivement ; un échec dataset laisse
    la revue `done` et ses rapports téléchargeables, avec erreur masquée dans `job.json` et l'UI ;
  - champs de job persistés : `run_datasets`, `dataset_status`, `dataset_tasks`, `dataset_error`,
    `pipeline_stage` ; logs masqués dans `reports/<slug>/eval_logs/<tâche>.log` ;
  - limites explicites : métriques sur sous-ensembles locaux indépendants de la PR ; harness Docker
    non relancé automatiquement ; REF déterministe = `no_change` (pas une résolution) ;
  - smoke réel 2026-12-25 (5 échantillons) : cinq tâches `done` en 686,41 s, 5 rapports valides,
    journaux sans secret, 5 pages `/benchmarks` en 200 ; portée runner + rendu (chaînage Flask
    couvert par tests avec revue simulée, pas encore par une revue LLM réelle suivie du pipeline).

### 3.11 Scripts ajoutés ou finalisés

- `scripts/run_full_review.py` : revue complète CLI, modes LLM et `--no-llm`, budget, options Sécurité.
- `scripts/check_review_report.py` : contrôles hors ligne et LLM, sortie UTF-8 robuste.
- `scripts/check_security_setup.py` : 12 extraits vulnérables + `clean.py`, mode `--strict`.
- `scripts/check_llm_setup.py` : contrôle court du modèle, sans affichage de clé.
- `scripts/make_demo_pr_repo.py` : scénarios de démonstration A–F, dont `pr-f-all-agents`.
- `scripts/_bootstrap.py` : amorçage commun des scripts.
- `scripts/run_ui.py` : lancement Flask local.
- `scripts/prepare_codereviewer_subsets.py`, `run_codereviewer_{msg,cls,ref}_eval.py`.
- `scripts/select_swebench_subset.py`, `run_swebench_diagnosis.py`,
  `run_swebench_resolution.py`, `run_swebench_static_eval.py`.
- Scripts historiques conservés : `run_dependency_pr.py`, `run_security_pr.py`,
  `run_technical_debt.py`, `run_codereviewer_eval.py`, `show_review.py`.

### 3.12 Configuration, dépendances et hygiène

**Ajouté / modifié :**
- `pyproject.toml` :
  - `requires-python >=3.11` ;
  - `Flask>=3.0`, `requests>=2.31`, `pyarrow>=15` ;
  - extras `dev`, `evaluation` (`datasets`, `swebench`, `pyarrow`), `security` (`semgrep`) ;
  - configuration Ruff `line-length = 100`, `target-version = "py311"`, exclusion `.venv-swebench` ;
  - configuration pytest.
- `requirements.txt` synchronisé avec les dépendances runtime et test.
- `.env.example` documente les réglages sans secret.
- `.gitignore` exclut `.env`, `__pycache__/`, `*.pyc`, `.pytest_cache/`, `.ruff_cache/`, `.venv/`,
  `.venv-swebench/`, `workspaces/`, `reports/eval/`, `logs/run_evaluation/`, `*.bak`, `*.backup*`.
- Nettoyage Ruff global (lignes longues, imports, `StrEnum`).
- Accents restaurés, BOM/CRLF normalisés, anciens fichiers `.bak`/`.backup` et
  `github_service_before_complete.py` retirés de la copie livrée.
- `check_review_report.py` aligné sur le comportement réel de l'agent Dépendances hors ligne.

### 3.13 Tests ajoutés ou étendus

- `tests/core/test_redaction.py`
- `tests/analyzers/test_security_subprocess_env.py`
- `tests/analyzers/test_security_real_semgrep.py` (règles étendues, catégories, secret CRITICAL)
- `tests/integration/test_workflow_resilience.py`
- `tests/integration/test_review_acceptance.py`
- `tests/integration/test_demo_pr_expected_results.py`
- `tests/integration/demo_pr_support.py`
- `tests/datasets/test_codereviewer_evaluators.py`
- `tests/datasets/test_refinement_engine.py`
- `tests/datasets/test_swebench_offline_eval.py`
- `tests/datasets/test_swebench_resolution.py` (commande wrapper et test de non-régression LF/UTF-8)
- `tests/datasets/test_swebench_spaces_states.py` (espaces, workspace, états, rapport combiné)
- `tests/ui/test_app.py`
- `tests/ui/test_benchmarks.py` (12 tests tableau de bord, 47 tests UI au total)
- `tests/ui/test_dataset_pipeline.py` (12 tests pipeline automatique et intégration Flask)
- `tests/datasets/test_scripts_smoke.py`
- `tests/test_module_independence.py`
- `tests/analyzers/test_security_analysis.py`

**État global :** **503 passed in 557.57s (0:09:17)**, 0 échec, 0 skip (détail section 10 de `docs/VALIDATION_REPORT.md`).

### 3.14 Documentation livrée ou mise à jour

- `README.md` : installation, configuration, CLI, Flask, évaluations, tests, limites.
- `docs/ARCHITECTURE.md` : architecture finale, couches, indépendance des évaluations.
- `docs/AMELIORATIONS.md` : problème, correctif, fichiers, impact, tests pour chaque amélioration.
- `docs/IMPLEMENTATION_LOG.md` : journal J0–J11 des modifications.
- `docs/VALIDATION_REPORT.md` : commandes et résultats réels des validations.
- `docs/RECETTE_COMPLETE.md` : recette de bout en bout R1–R22, UI, CodeReviewer, SWE-bench, critères globaux.
- `docs/EVALUATION_CODEREVIEWER.md` : méthodologie et résultats MSG/CLS/REF.
- `docs/EVALUATION_SWEBENCH.md` : quatre niveaux d'évaluation SWE-bench, résultats et limites.
- `docs/PROTOCOLE_TEST_PR.md` : protocole de test sur PR réelles.
- `docs/AUDIT_DES_AGENTS.md`, `docs/REVUE_AGENT1_2026-12-07.md` : documents historiques conservés.
- `.env.example` : exemple de configuration sans secret.

---

## 4. Données, sous-ensembles et rapports produits

### 4.1 Données brutes (intactes)

- `datasets/raw/codereviewer/Comment_Generation.zip` (~847 Mo)
- `datasets/raw/codereviewer/Diff_Quality_Estimation.zip` (~2,81 Go)
- `datasets/raw/codereviewer/Code_Refinement.zip` (~1,17 Go)
- `datasets/raw/swebench/dev-00000-of-00001.parquet` (~3,3 Mo, 225 lignes)
- `datasets/raw/swebench/test-00000-of-00001.parquet` (~33,3 Mo, 2 294 lignes)
- `datasets/raw/download_manifest.csv`

**Aucune archive n'a été modifiée, déplacée, supprimée, réextraite complètement ou envoyée à un LLM.**

### 4.2 Sous-ensembles locaux

- `workspaces/eval/codereviewer/msg_test_subset.jsonl` : 30 enregistrements
- `workspaces/eval/codereviewer/cls_test_subset.jsonl` : 30 enregistrements
- `workspaces/eval/codereviewer/ref_test_subset.jsonl` : 30 enregistrements
- `workspaces/eval/codereviewer_200/{msg,cls,ref}_test_subset.jsonl` : 200 enregistrements chacun
  (`--limit 200 --scan 2000 --seed 0`)
- `workspaces/eval/swebench/subset.json` : 5 instances (`pallets__flask-4169`,
  `psf__requests-1888`, `psf__requests-2466`, `psf__requests-2873`,
  `psf__requests-4718`)
- `workspaces/eval/swebench/harness_subset.json` : mêmes 5 instances au schéma complet du harness
  (extrait en flux du dataset Hugging Face officiel, sans modifier les archives)
- `workspaces/.repository_cache/` et worktrees locaux pour les PR réelles et SWE-bench.

### 4.3 Rapports conservés

- **Évaluation CodeReviewer** (schéma courant pour `msg`, `cls`, `ref` et `msg_200`/`ref_200` ;
  `cls_200` et `ref_llm` restent d'ancien schéma, affichés partiellement sans recalcul) :
  - `reports/eval/codereviewer_msg/` (rejoué `--from-results`, diagnostics/par agent)
  - `reports/eval/codereviewer_cls/` (définitions, ablations, sous-groupes, bootstrap)
  - `reports/eval/codereviewer_ref/` (dimensions séparées, tests fonctionnels indisponibles)
  - `reports/eval/codereviewer_ref_llm/` (3 échantillons, ancien schéma)
  - `reports/eval/codereviewer_msg_200/` (rejoué), `codereviewer_cls_200/` (ancien schéma),
    `codereviewer_ref_200/` (relancé déterministe)
- **Évaluation SWE-bench** :
  - `reports/eval/swebench_diagnosis/results.json`
  - `reports/eval/swebench_resolution/results.json` et `predictions.jsonl`
  - `reports/eval/swebench_static/results.json`
  - `reports/eval/swebench_resolution_harness/harness/agents-patchgen-gemini-3.5-flash-lite.agents-pred-wrapper2-20261225.json`
  - `reports/eval/swebench_resolution_harness/harness_run_final.log`
- **PR réelles hors ligne** :
  - `reports/real_pr/void15/` (12/0/0)
  - `reports/real_pr/warden1/` (12/0/0)
  - `reports/real_pr/auditmcp2/` (11/0/0)
  - `reports/real_pr/pinky6/` (12/0/0)
  - `reports/real_pr/renaissance141/` (11/0/0)
  - `reports/real_pr/cubic1_offline/` (12/0/0)
  - `reports/real_pr/cubic1_offline_registry/` (12/0/0)
- **PR réelles avec LLM borné** :
  - `reports/real_pr/warden1_llm/` (3 appels, `changes_required`/`high`, check 25/0/0)
  - `reports/real_pr/pinky6_llm/` (4 appels, `changes_required`/`high`, check 23/0/0)
  - `reports/real_pr/cubic1_llm/` (3 appels, `changes_required`/`high`, check 25/0/0)
- **Revues locales et démonstrations** :
  - `reports/real/final_no_llm/`, `test_llm_bounded/`, `test_llm_configured/`
  - `reports/full/`, `reports/e2e_vite_vue2_pr119_20261212/`, `reports/cmolloja01_python_scripts_1/`
- **Note :** `reports/eval/` est exclu de Git par `.gitignore` ; les rapports restent des artefacts
  locaux, pas des sources versionnées.

---

## 5. Résultats de validation actuels

### 5.1 Contrôles globaux

| Contrôle | Commande | Résultat réel |
|---|---|---|
| Suite complète | `PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe -m pytest -q` | **503 passed in 557.57s (0:09:17)**, 0 échec, 0 skip (2026-12-25, exécutée en parallèle du smoke réel Semgrep) |
| Lint | `python -m ruff check .` | `All checks passed!` |
| Compilation | `python -m compileall -q src scripts tests config` | OK |
| Imports clés | import de 11 modules clés | OK |
| Scan secrets | recherche des 2 valeurs sensibles `.env` dans `docs/`, `reports/`, `src/`, `tests/`, `scripts/` (hors `__pycache__`) | 444 fichiers, **0 occurrence**, aucune valeur affichée ; `.env` absent des livrables |

### 5.2 Sécurité

| Contrôle | Résultat |
|---|---|
| Règles locales par défaut | 13 règles |
| `check_security_setup.py --config config/semgrep/local_rules.yaml --strict` | 12/12 extraits vulnérables détectés, `clean.py` propre, code 0 |
| Packs registre seuls | 8/12 détectés, code 2 (lacunes : `os_system`, `private_key`, `sql_format`, `yaml_load`) |
| Profil combiné local + `p/security-audit`, `p/secrets`, `p/python` | 12/12 détectés, code 0, doublons sur motifs communs |
| Sous-processus Semgrep | liste blanche d'environnement, tests dédiés |
| Rédaction | logs, erreurs, rapports, HTML et `job.json` testés sans fuite |

### 5.3 PR réelle `algodelinux/Cubic#1`

Contenu de la PR : remplacement d'`os.system` par `subprocess.Popen` et de `pickle` par JSON,
ajout de fichiers UI/tests.

| Mode | Appels LLM | Agents dégradés | Sécurité | Décision / risque | Contrôle |
|---|---:|---:|---|---|---|
| Hors ligne, règles locales | 0 | 0 | 10 constats : 7 `FIXED` (6 `os.system`, 1 `pickle.loads`), 3 `EXISTING` MD5 | — | 12/0/0 |
| Hors ligne, profil registre combiné | 0 | 0 | 15 constats : 9 `FIXED`, 6 `EXISTING` MD5 dupliqués ; `pickle.dumps` à `constructor.py:1567` en plus | — | 12/0/0 |
| LLM borné (`--max-llm-calls 8`) | 3 | 0 | 7 `FIXED` + 3 `EXISTING` MD5 dans le rapport source | `changes_required` / `high` | 25/0/0 |

Détails LLM : **17 constats corrélés** (5 `NEW`, 5 `MODIFIED`, 7 `FIXED`) ; les 3 MD5 `EXISTING`
et les 123 constats de dette `EXISTING` restent dans les rapports sources sans explication LLM
(`LLM_EXPLAIN_EXISTING=false`).

### 5.4 CodeReviewer (sous-ensembles locaux, réexécutés après extension Sécurité)

| Tâche | Résultat (30 échantillons) |
|---|---|
| MSG | 30 échantillons, 0 exclusion, 3 constats `size`, TP=0, FP=3, FN=30 ; 3 associations rejetées (`category_mismatch:1`, `similarity_too_low:1`, `similarity_too_low_for_unknown_category:1`), 0 appariée, 0 ambiguë ; 1 réf. adressable / 29 non adressables ; `technical_debt` 3 constats, `security` 0 ; rappel global et adressable 0,000 |
| CLS | 30 échantillons, TP=6, FP=3, FN=9, TN=12 ; exactitude 0,600, précision 0,667, rappel 0,400, F1 0,500, MCC 0,218 ; baseline F1 0,667 ; ablation sans `technical_debt` : F1 `None` (0 TP), ablation sans `security` : F1 0,500 ; 0 LLM |
| REF déterministe | 30 `no_change`, 0 valide ; dimensions séparées : syntaxe 28/30 (0,933), exact 0, similarité moyenne 0,986, tests fonctionnels indisponibles (`available=false`, `executed=0`) |
| REF LLM borné (ancien schéma) | 3 échantillons : 1 `ok`, 1 `no_change`, 1 `invalid_edit` ; taux valide 0,333 ; syntaxe finale 1,000 ; affiché partiellement par Flask |

Passage à 200 échantillons par tâche (`workspaces/eval/codereviewer_200/`, graine 0, archives intactes) :

| Tâche | Résultat (200 échantillons) |
|---|---|
| MSG | 200 chargés/utilisables, 0 exclusion, 0 erreur d'agent, 10 approximatifs ; 73 constats, 73 associations rejetées (`category_mismatch:24`, `location_mismatch:4`, `similarity_too_low:1`, `similarity_too_low_for_unknown_category:44`), 0 appariée, 0 ambiguë ; 16 réf. adressables / 184 non adressables ; `technical_debt` 73 constats, `security` 0 |
| CLS (ancien schéma) | 200 évalués, 0 exclusion, 0 erreur d'agent ; prévalence 0,520, taux d'alerte 0,180 ; TP=16, FP=20, FN=88, TN=76 ; exactitude 0,460, précision 0,444, rappel 0,154, F1 0,229, MCC −0,071 ; baseline toujours-alerter F1 0,684 ; affiché partiellement par Flask |
| REF déterministe | 200 `no_change`, 0 valide ; syntaxe 188/200 (0,940), 0 exact, similarité moyenne 0,987 ; tests fonctionnels indisponibles |

### 5.5 SWE-bench (sous-ensemble de 5, harness officiel)

| Niveau | Résultat |
|---|---|
| Diagnostic agents (`--security`, règles locales étendues) | 5 instances, 0 échec, 0 erreur agent, 0 constat Sécurité actif ; rappel reverse 0,0 ; fausses alarmes forward 0,2 ; Youden J = −0,2 |
| Génération de patchs | 5 instances, **4 patchs générés**, 1 `llm_error` (prompt 12 411 > 12 000 tokens), 4 appels LLM |
| Validation statique + états combinés | 4 patchs générés, 1 vide, 4 applicables, 4 syntaxe valide, 4 exécutés, 1 passé, 3 échecs, 1 `resolved_confirmed`, 4 `resolution_not_confirmed`, 0 `validation_unavailable` ; taux génération 0,800, application 1,000, syntaxe 1,000, tests passés 0,250, résolution officielle 0,200 ; 2 dans le périmètre, 0 test touché, 0 chemin non sûr |
| Harness officiel (Docker, `swebench 5.0.2`) | **5 soumis, 4 jugés, 1 résolu** (`pallets__flask-4169` : `FAIL_TO_PASS` 1/1, `PASS_TO_PASS` 24/24), 3 non résolus (`psf__requests-1888`, `psf__requests-2466`, `psf__requests-4718`), 1 patch vide (`psf__requests-2873`), 0 erreur, 0 échec infra |

La seule alerte du diagnostic est une fausse alarme forward `long_function` sur
`psf__requests-2466` (`requests/packages/__init__.py`, ligne 42).

Détail des non-résolutions par tests : `psf__requests-1888` réussit les 7 tests cibles mais échoue
2 tests existants ; `psf__requests-2466` échoue 2 tests cibles et 3 tests existants ;
`psf__requests-4718` échoue les 4 tests cibles ; `psf__requests-2873` n'a pas de patch. Une résolution
confirmée sur 5 instances n'est pas un score SWE-bench extrapolable.

---

## 6. État actuel du projet

### 6.1 Ce qui fonctionne maintenant

- Revue complète d'une PR GitHub publique via CLI.
- Mode hors ligne complet sans aucun appel LLM (`--no-llm`, `llm_calls=0`).
- Mode LLM avec budget, dégradation propre et synthèse de repli.
- Quatre rapports par revue + synthesis + review index.
- Contrôles automatiques de cohérence des rapports en modes hors ligne et LLM.
- Interface Flask locale avec jobs, rapports, téléchargement sécurisé et reprise d'état.
- Tableau de bord Flask des benchmarks persistés (`/benchmarks`, agents, historique, pages par
  tâche/rapport, détail d'instance), sans recalcul ni accès hors dossier autorisé.
- Séparation explicite génération/évaluation pour REF (`ref_isolation.py`) et SWE-bench
  (`spaces.py`), enregistrements MSG par association, ablations CLS réelles, états SWE-bench distincts.
- Agent Sécurité avec 13 règles locales et surcharge par packs Semgrep du registre.
- Évaluateurs CodeReviewer MSG/CLS/REF indépendants du workflow.
- Validation SWE-bench diagnostique, génération de patchs, validation statique et harness officiel Docker.
- Masquage des secrets dans les logs, erreurs, rapports, HTML et `job.json`.

### 6.2 Éléments bloqués ou non validés

- **Docker** : démon démarré et joignable le 2026-12-25 ; le harness officiel a été exécuté. Aucun
  nettoyage/suppression de conteneurs, images, volumes ou caches n'a été effectué.
- **Paquet `swebench`** : installé dans l'environnement isolé `.venv-swebench/` (`swebench==5.0.2`) ;
  le `.venv/` du projet n'a pas été modifié.
- **Résolution SWE-bench** : 1 résolution confirmée sur 5 instances (4 jugées, 1 patch vide). Les
  résultats statiques ne sont pas des résolutions fonctionnelles et ce sous-ensemble n'est pas un
  classement SWE-bench. Les états et taux détaillés sont dans `reports/eval/swebench_static/results.json`.
- **Rapports CodeReviewer d'ancien schéma** : `codereviewer_cls_200` et `codereviewer_ref_llm` ne
  contiennent pas les nouveaux blocs (définitions de classe, ablations, sous-groupes, dimensions) ;
  Flask les affiche partiellement sans recalcul.
- **Premier modèle configuré `gemini-3.8-flash`** : indisponible lors des essais (504/503) ; les
  revues LLM réelles bornées ont utilisé `gemini-3.5-flash-lite` via surcharge de commande, sans
  modifier les clés API. Le `.env` actuel pointe sur le modèle configuré actuel.
- **Scénario PR F complet en LLM réel** : dépôt de démonstration généré localement, mais la PR GitHub
  correspondante reste à créer et tester par l'utilisateur.
- **Modèle de repli** : les résultats REF LLM et SWE-bench patch generation concernent le modèle de
  repli borné, pas un benchmark complet du modèle initialement configuré.

### 6.3 Limites méthodologiques

- **CodeReviewer** : sous-ensembles locaux de 30 et 200 échantillons par tâche, 3 pour REF LLM ;
  similarité MSG lexicale ; vérité partielle au niveau hunk ; catégories inférées par règles ; non
  extrapolable au dataset complet. La classe positive CLS (`y=1`/commentaire humain non vide) n'est
  pas une vérité de bug/sécurité ; les sous-groupes langage/projet sont sous-dimensionnés ; les
  baselines triviales dépassent les agents en F1 ; les ablations CLS n'utilisent aucun LLM.
- **REF** : un raffinement syntaxiquement valide n'est pas une correction fonctionnelle ; aucun test
  du programme n'est exécuté et le rapport déclare `functional_tests.available=false` ; une
  similarité élevée à la référence (0,986/0,987) n'est pas une preuve de correction ; le mode
  déterministe sans éditions fournies produit `no_change` par conception.
- **SWE-bench** : échantillon de 5 instances (4 jugées, 1 patch vide) ; les agents sont statiques et
  la plupart des bugs SWE-bench sont sémantiques ; absence d'alerte ne prouve pas l'absence de
  problème ; la résolution de 1/5 mesure le générateur de patchs + LLM et n'est pas extrapolable ;
  le lancement direct de `swebench.harness.run_evaluation` sous Windows reproduit les erreurs
  CRLF/cp1252, il faut passer par le script du projet ou le wrapper `_harness_entry.py`.
- **Sécurité** : règles locales heuristiques, faux positifs possibles (MD5/SHA-1 selon usage,
  `yaml.load` avec loader sûr) ; l'absence d'alerte ne prouve pas l'absence de vulnérabilité.
- **Rapports LLM** : les constats `EXISTING` ne sont pas expliqués par défaut ; le synthétiseur peut
  omettre des constats préexistants de la vue détaillée et le signale.
- **Flask** : serveur de développement local sans authentification ni file distribuée ; ne pas
  exposer publiquement. Le tableau de bord lit uniquement les rapports persistés (pas de
  recalcul) ; la vérification navigateur intégré a porté sur un snapshot d'accessibilité
  (capture visuelle indisponible : surface masquée), pas sur une validation visuelle complète.
- **Langages** : complexité couverte pour Python/JS/TS/Java/C/C++/C#/Go/Rust/PHP/Ruby ; `.vue`, `.kt`,
  etc. restent non analysés.
- **Synthétiseur** : le recalage garantit les faits, pas la qualité rédactionnelle du texte LLM.
- `config/severity_rules.yaml` et `config/analyzers.yaml` sont des documents de référence non
  consommés par le code.

### 6.4 Intégrité et contraintes respectées

- `.env` présent localement, **exclu par `.gitignore`**, jamais copié dans `docs/` ou `reports/`,
  jamais affiché ni recopié dans les logs ou rapports livrés.
- Aucune valeur de clé API ou token n'a été modifiée.
- Aucune archive de dataset n'a été modifiée, déplacée ou supprimée.
- Les prompts et règles métier des agents ont été conservés.
- Aucun `git init`, commit ou push n'a été exécuté (le projet n'est pas un dépôt Git).
- Aucune commande destructive ni nettoyage Docker n'a été exécuté.
- Les fichiers de démonstration créés localement ne sont pas poussés sur GitHub.

---

## 7. Commandes principales de reproduction

### 7.1 Tests et qualité

```bash
python -m pytest -q
python -m ruff check .
python -m compileall -q src scripts tests config
```

### 7.2 Revue d'une PR

```bash
# Avec LLM et budget borné
python -m scripts.run_full_review --pr https://github.com/OWNER/REPO/pull/N --max-llm-calls 8 --output reports/real_pr/ma_revue

# Sans LLM
python -m scripts.run_full_review --pr https://github.com/OWNER/REPO/pull/N --no-llm --output reports/real_pr/ma_revue_offline

# Contrôle des rapports
python scripts/check_review_report.py --dir reports/real_pr/ma_revue --mode llm
python scripts/check_review_report.py --dir reports/real_pr/ma_revue_offline --mode offline
```

### 7.3 Sécurité

```bash
# Règles locales étendues
python scripts/check_security_setup.py --config config/semgrep/local_rules.yaml --strict

# Profil registre combiné (réseau requis)
python scripts/check_security_setup.py --config config/semgrep/local_rules.yaml \
    --config p/security-audit --config p/secrets --config p/python --strict

# Revue avec profil registre
SEMGREP_CONFIGS="config/semgrep/local_rules.yaml,p/security-audit,p/secrets,p/python" \
    python -m scripts.run_full_review --pr https://github.com/algodelinux/Cubic/pull/1 \
    --no-llm --output reports/real_pr/cubic1_offline_registry
```

### 7.4 Interface Flask

```bash
python scripts/run_ui.py --host 127.0.0.1 --port 5055
# ouvrir http://127.0.0.1:5055
```

### 7.5 CodeReviewer

```bash
python scripts/prepare_codereviewer_subsets.py --limit 30 --scan 300 --seed 0
python scripts/run_codereviewer_msg_eval.py --data workspaces/eval/codereviewer/msg_test_subset.jsonl \
    --seed 0 --agents technical_debt,security --bootstrap 300 --output reports/eval/codereviewer_msg
python scripts/run_codereviewer_cls_eval.py --data workspaces/eval/codereviewer/cls_test_subset.jsonl \
    --seed 0 --agents technical_debt,security --bootstrap 300 --output reports/eval/codereviewer_cls
python scripts/run_codereviewer_ref_eval.py --data workspaces/eval/codereviewer/ref_test_subset.jsonl \
    --seed 0 --mode deterministic --output reports/eval/codereviewer_ref

# Passage à 200 échantillons par tâche (sous-ensembles locaux)
python scripts/prepare_codereviewer_subsets.py --limit 200 --scan 2000 --seed 0 \
    --output-dir workspaces/eval/codereviewer_200
python scripts/run_codereviewer_msg_eval.py \
    --data workspaces/eval/codereviewer_200/msg_test_subset.jsonl \
    --seed 0 --agents technical_debt,security --bootstrap 300 \
    --output reports/eval/codereviewer_msg_200
python scripts/run_codereviewer_cls_eval.py \
    --data workspaces/eval/codereviewer_200/cls_test_subset.jsonl \
    --seed 0 --agents technical_debt,security --bootstrap 300 \
    --output reports/eval/codereviewer_cls_200
python scripts/run_codereviewer_ref_eval.py \
    --data workspaces/eval/codereviewer_200/ref_test_subset.jsonl \
    --seed 0 --mode deterministic --output reports/eval/codereviewer_ref_200
```

### 7.6 SWE-bench

```bash
python scripts/select_swebench_subset.py --count 5 --seed 0
python scripts/run_swebench_diagnosis.py --dataset workspaces/eval/swebench/subset.json \
    --repos-dir workspaces/eval/swebench/repos --security \
    --semgrep-config config/semgrep/local_rules.yaml --output reports/eval/swebench_diagnosis
python scripts/run_swebench_resolution.py --dataset workspaces/eval/swebench/subset.json \
    --repos-dir workspaces/eval/swebench/repos --max-llm-calls 10 \
    --output reports/eval/swebench_resolution
python scripts/run_swebench_static_eval.py --dataset workspaces/eval/swebench/subset.json \
    --predictions reports/eval/swebench_resolution/predictions.jsonl \
    --generation-results reports/eval/swebench_resolution/results.json \
    --repos-dir workspaces/eval/swebench/repos --output reports/eval/swebench_static
python scripts/run_swebench_resolution.py --check-env \
    --harness-python .venv-swebench/Scripts/python.exe

# Sous-ensemble au schéma complet (nécessite `datasets`, présent dans .venv-swebench)
.venv-swebench/Scripts/python.exe scripts/prepare_swebench_harness_subset.py \
    --ids-from workspaces/eval/swebench/subset.json \
    --output workspaces/eval/swebench/harness_subset.json

# Harness officiel (Docker démarré)
python scripts/run_swebench_resolution.py --evaluate-only \
    --predictions reports/eval/swebench_resolution/predictions.jsonl \
    --harness-dataset workspaces/eval/swebench/harness_subset.json \
    --harness-python .venv-swebench/Scripts/python.exe \
    --output reports/eval/swebench_resolution_harness \
    --model-name agents-patchgen-gemini-3.5-flash-lite \
    --run-id agents-pred-wrapper2-20261225 --max-workers 1
```

---

## 8. Fichiers principaux ajoutés ou modifiés — vue condensée

### 8.1 Ajoutés

- **Cœur** : `src/core/matching.py`, `src/core/redaction.py`, `src/services/file_alignment.py`
- **Synthèse** : `src/agents/synthesizer_agent/facts.py`
- **Sécurité** : `config/semgrep/local_rules.yaml`
- **Évaluation** : `src/evaluation/{diffs,matching,metrics,report,review_acceptance,review_view,runner,schemas,similarity,taxonomy}.py`
- **CodeReviewer** : `src/datasets/code_reviewer/{evaluate_msg,evaluate_cls,evaluate_ref,refinement}.py`
- **SWE-bench** : `src/datasets/swe_bench/{loader,workspace,diagnose,offline_eval,patch_generator,resolution,harness,_harness_entry}.py`
- **UI** : `src/ui/{app,jobs}.py`, templates et style, `scripts/run_ui.py`
- **Scripts** : `prepare_codereviewer_subsets.py`, `run_codereviewer_{msg,cls,ref}_eval.py`,
  `select_swebench_subset.py`, `prepare_swebench_harness_subset.py`, `run_swebench_diagnosis.py`,
  `run_swebench_resolution.py`, `run_swebench_static_eval.py`, `run_ui.py`, `_bootstrap.py`
- **Tests** : voir section 3.13
- **Docs** : voir section 3.14

### 8.2 Modifiés

- `src/core/schemas.py`
- `src/analyzers/quality/{metrics,duplication,analysis,comparison,models}.py`
- `src/analyzers/security/{models,analysis,comparison,semgrep_runner}.py`
- `src/agents/{technical_debt,security,dependency,synthesizer}_agent/agent.py`
- `src/agents/synthesizer_agent/{prompts,schemas,facts}.py`
- `src/orchestration/{state,workflow}.py`
- `src/services/llm_service.py`
- `config/settings.py`
- `scripts/run_full_review.py`, `scripts/check_review_report.py`,
  `scripts/check_security_setup.py`, `scripts/check_llm_setup.py`,
  `scripts/make_demo_pr_repo.py`, `scripts/run_codereviewer_eval.py`
- `pyproject.toml`, `requirements.txt`, `.env.example`, `.gitignore`
- `README.md`, `docs/*.md`
- Tests étendus listés en section 3.13

### 8.3 Conservés volontairement

- `src/services/github_service.py`
- prompts métier des agents Dépendances, Dette technique et Sécurité
- `src/analyzers/dependency/*`
- `src/language_engine/*`
- schémas `DependencyAnalysisResult`, `SecurityAnalysisResult`

---

## 9. Conclusion sur l'état actuel

Le projet est **livrable et exploitable localement** pour la revue multi-agents, l'interface Flask,
les contrôles de sécurité, les évaluations CodeReviewer et l'évaluation SWE-bench avec le harness
officiel. Les quatre agents et leurs analyseurs déterministes sont opérationnels, la sécurité des
logs/rapports est en place, et les résultats sont reproductibles par commandes.

Les deux réserves majeures à conserver dans toute présentation sont :

1. **SWE-bench** : le harness officiel a jugé 4 instances sur 5 (1 résolue `pallets__flask-4169`,
   3 non résolues, 1 patch vide, 0 erreur) ; ce sous-ensemble n'est pas un classement SWE-bench et
   mesure le générateur de patchs + LLM, pas les quatre agents de revue.
2. **CodeReviewer** : les scores portent sur des sous-ensembles locaux (30 et 200 échantillons,
   3 pour REF LLM) et ne doivent pas être présentés comme des résultats sur le dataset complet.
