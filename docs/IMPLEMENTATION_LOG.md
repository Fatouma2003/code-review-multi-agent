# Journal d'implémentation (mission de finalisation)

Environnement : Windows 11, Git Bash, Python 3.12 dans `.venv/`, projet sur `D:`. Les données brutes
(`datasets/raw/`) n'ont jamais été modifiées, déplacées ni supprimées ; `.env` n'a pas été modifié et
aucune valeur de secret n'a été affichée. Aucune commande Git destructive, `git init`, commit ou push
n'a été exécutée. Aucun élément Docker n'a été nettoyé.

## J0 — État initial vérifié

- Dépôt non initialisé sous Git (pas de commit créé par cette mission).
- Code existant : quatre agents (Dépendances, Dette technique, Sécurité, Synthétiseur), orchestration
  LangGraph, analyseurs déterministes, services GitHub/LLM, modules d'évaluation CodeReviewer/SWE-bench
  partiels, tests unitaires et d'intégration (242 tests à l'origine d'après le rapport précédent).
- `.env` présent avec `GITHUB_TOKEN` et `GOOGLE_API_KEY` renseignés (affichés uniquement comme
  `configured True`), `LLM_PROVIDER=gemini`, `LLM_MODEL=gemini-3.8-flash` ; `.env` exclu par `.gitignore`.
- Données locales : archives ZIP CodeReviewer (`Comment_Generation`, `Diff_Quality_Estimation`,
  `Code_Refinement`) et Parquet SWE-bench (`dev` 225 lignes, `test` 2 294 lignes, 12 dépôts).
- Outils : Python 3.12, `ruff`, `semgrep`, `google-genai`, `langgraph`, Docker CLI 29.2.0 / Compose
  v5.0.2 (démon indisponible), `Flask` et `pyarrow` absents du venv au départ (installés ensuite).
- Contraintes actées : conserver les prompts/règles métier des quatre agents, ne pas affaiblir les
  constats, ne pas transformer les analyseurs déterministes en appels LLM, ne pas modifier les labels
  ni les attentes de tests pour masquer un défaut, ne jamais diffuser les archives complètes ni les
  secrets.

## J1 — Sécurité, protection des secrets et robustesse

Fichiers créés/modifiés :
- `src/core/redaction.py` (nouveau) : `mask_secrets`, `mask_finding_payload`, `RedactingFilter`,
  `install_redacting_filter`.
- Journaux du workflow et des agents filtrés ; messages d'erreur masqués et tronqués ; rapports
  persistés assainis via `mask_finding_payload`.
- `tests/core/test_redaction.py`, tests de résilience et d'environnement Semgrep
  (`tests/analyzers/test_security_subprocess_env.py`, `tests/integration/test_workflow_resilience.py`) :
  vérifient qu'aucun secret n'apparaît dans logs, erreurs, rapports, et que l'environnement du
  sous-processus Semgrep est limité à une liste blanche.

## J2 — Agents et orchestration fiables

- Les quatre agents et leurs prompts/règles métier sont conservés ; les analyseurs restent
  déterministes (Tree-sitter/NetworkX/Semgrep), le LLM n'interprète que les constats.
- Workflow : isolation des erreurs par agent, budget global réservé par agent, agents non financés
  signalés, synthèse de repli déterministe, sauvegarde progressive des rapports ; helper
  `_agent_status` et messages masqués (sans changement de logique métier).
- Nettoyage Ruff des agents/services/workflow (lignes longues, imports, `StrEnum` pour
  `Decision`/`RiskLevel` dans `src/agents/synthesizer_agent/schemas.py`).
- Correction du contrôle d'acceptation hors ligne : l'agent Dépendances n'appelle pas le LLM quand il
  n'a aucun constat et reste donc `completed` ; C02/C03 comparent désormais les noms réels du workflow
  (`technical_debt`) et n'exigent `partial` que pour les agents ayant nécessité le LLM.
- Correction de la détection Semgrep des tests (`semgrep_available()` gère `semgrep.exe` sous Windows) :
  les tests d'intégration réels ne sont plus ignorés à tort. `check_review_report.py` force une sortie
  UTF-8 pour éviter un `UnicodeEncodeError` sous console cp1252.

## J3 — Configuration, dépendances et documentation

- `requirements.txt` et `pyproject.toml` synchronisés : `Flask>=3.0`, `requests>=2.31`, `pyarrow>=15`
  (extra `[evaluation]`), `pytest`/`ruff` ; Python `>=3.11` (validé en 3.12).
- `.env.example` documente les réglages sans secret ; `.gitignore` exclut `.env`, `.venv/`,
  `workspaces/`, `reports/eval/`, caches.
- `README.md`, `docs/ARCHITECTURE.md`, `docs/AMELIORATIONS.md`, `docs/EVALUATION_*.md`,
  `docs/VALIDATION_REPORT.md`, `docs/RECETTE_COMPLETE.md` mis à jour avec les commandes réellement
  exécutées et les limites.

## J4 — CodeReviewer : évaluateurs indépendants et moteur de raffinement

Modules et scripts livrés/finalisés :
- `src/datasets/code_reviewer/evaluate_msg.py` : MSG, appariement et métriques par catégorie, IC
  bootstrap, `matches.csv` ; rappels par agent recalculés sur les seuls constats de l'agent.
- `src/datasets/code_reviewer/evaluate_cls.py` : CLS sur les vrais labels `y` (matrice de confusion,
  exactitude, précision, rappel, F1, MCC, prévalence, taux d'alerte, baseline « toujours alerter »,
  IC bootstrap, exclusions pour erreurs d'agent).
- `src/datasets/code_reviewer/refinement.py` : `CodeRefinementEngine` (déterministe et LLM borné,
  protections anti-injection, chemins sûrs, motif unique, Tree-sitter, diff unifié, statuts complets).
- `src/datasets/code_reviewer/evaluate_ref.py` : métriques REF et comparaison indicative à la
  référence ; `valid_refinement_rate` explicitement présenté comme **pas** un taux de résolution.
- Scripts `run_codereviewer_msg_eval.py`, `run_codereviewer_cls_eval.py`,
  `run_codereviewer_ref_eval.py`, `prepare_codereviewer_subsets.py` ; `run_codereviewer_eval.py`
  conservé comme façade de compatibilité.
- Tests : `tests/datasets/test_codereviewer_evaluators.py`,
  `tests/datasets/test_refinement_engine.py`, extension de `tests/test_module_independence.py`.
- Corrections pendant la phase : `edits=None` traité comme `no_change` ; un prompt trop volumineux est
  refusé avant tout appel LLM (`llm_calls=0`) ; compteur d'appels exact en cas d'échec.

Exécutions réelles (sous-ensembles lus en flux depuis les ZIP, 30 lignes tirées sur 300 scannées par
tâche, sans extraction ni modification des archives) :
- Préparation : `python scripts/prepare_codereviewer_subsets.py --limit 30 --scan 300 --seed 0`
  → `msg_test_subset.jsonl`, `cls_test_subset.jsonl`, `ref_test_subset.jsonl` sous
  `workspaces/eval/codereviewer/`.
- MSG (`reports/eval/codereviewer_msg/`) : 30 chargés, 30 utilisables, 0 exclusion, 0 erreur d'agent ;
  30 commentaires de référence, 3 constats (`size`), 0 appariement ; rappel global 0.0, rappel
  adressable (n=1) 0.0, précision borne inférieure 0.0 (TP=0, FP=3, FN=30) ; 1 échantillon
  approximatif (sans `oldf`).
- REF déterministe (`reports/eval/codereviewer_ref/`) : 30 tentés, 30 `no_change`, 0 valide,
  syntaxe vérifiée 30 / valide 28 (deux extraits d'origine invalides, sans modification du moteur),
  exact match 0/30.
- REF LLM borné (`reports/eval/codereviewer_ref_llm/`, 3 échantillons, 3 appels max, surcharge de
  commande `LLM_MODEL=gemini-3.5-flash-lite`) : 3 tentés, statuts `ok`=1, `no_change`=1,
  `invalid_edit`=1 ; taux de raffinement valide 0.333, syntaxe valide 1.0 ; aucun test fonctionnel.
- CLS (`reports/eval/codereviewer_cls/`, 30 échantillons, agents `technical_debt,security`,
  seuil `MEDIUM`) : 30 évalués, 0 erreur agent, 0 exclusion ; TP=6, FP=3, FN=9, TN=12 ; exactitude
  0.600, précision 0.667, rappel 0.400, F1 0.500, MCC 0.218 ; baseline toujours-alerter F1 0.667 ;
  IC95 bootstrap 300 rééchantillonnages dans le rapport.

## J5 — Interface Flask

- `src/ui/__init__.py`, `src/ui/app.py`, `src/ui/jobs.py`, templates `base/index/job/report.html`,
  `src/ui/static/style.css`, lanceur `scripts/run_ui.py`, 23 tests dans `tests/ui/test_app.py`.
- Couverture vérifiée : validation locale de 10 entrées invalides, soumission immédiate et job en
  arrière-plan, persistance atomique de `job.json`, reprise d'un job interrompu en erreur signalée,
  conflit de PR active, masquage des erreurs, rapports et téléchargements (liste blanche + confinement
  au dossier du job et à `reports_dir`), échappement HTML, en-têtes CSP/sécurité, absence de rapports.
- Smoke test serveur local réel : `GET /` 200 avec CSP et `X-Frame-Options: DENY`, formulaire présent ;
  `POST /reviews` invalide 400 ; `GET /reviews` 200.

## J6 — SWE-bench : évaluation réelle et stratégie sans Docker

- `src/datasets/swe_bench/loader.py` : lecture Parquet en flux (`pyarrow`, lots de 64), tests ajoutés.
- Correction `RepoCache` (`workspace.py`) : racine résolue absolue (un chemin relatif provoquait des
  clones imbriqués et un `worktree` invalide).
- `src/datasets/swe_bench/offline_eval.py`, `scripts/run_swebench_static_eval.py`,
  `tests/datasets/test_swebench_offline_eval.py` : validation statique hors Docker, sans prétendre à
  une résolution.
- Réalisations :
  - sous-ensemble reproductible `workspaces/eval/swebench/subset.json` (5 instances `pallets__flask-4169`,
    `psf__requests-1888`, `psf__requests-2466`, `psf__requests-2873`, `psf__requests-4718`) ;
  - diagnostic : 5 évaluées, 0 échec ; rappel reverse 0.0, fausses alarmes forward 0.2
    (`long_function` sur `request-2466`), J = −0.2 ;
  - génération de patchs : 4 `ok` / 1 `llm_error` (prompt 12 411 > 12 000 tokens), 4 appels LLM,
    `valid_patch_rate=0.8` (appliqués, pas résolus) ;
  - validation statique : 4/4 générés s'appliquent proprement et sont syntaxiquement valides, 2/4 sur
    les mêmes fichiers que la référence, 0 test touché, 0 chemin non sûr ;
  - harness : non exécuté à ce stade (démon Docker indisponible le 2026-12-24, paquet `swebench`
    absent) → `resolution.status=not_evaluated`, `confirmed_resolutions=0` ; exécuté ensuite en J9.
- Le modèle configuré `gemini-3.8-flash` a échoué en appel contrôlé (504 à 30 s puis 503 forte demande) ;
  `gemini-2.5-flash` a renvoyé 404 ; `gemini-3.5-flash-lite` a réussi (2.1–2.9 s) et a été utilisé via
  surcharge de commande uniquement, sans modifier `.env`.

## J7 — Intégration finale et validation

- Suite complète, Ruff, imports, configuration, mode sans LLM, UI, rapports et sécurité : voir
  `docs/VALIDATION_REPORT.md` (commandes et sorties réelles) et `docs/RECETTE_COMPLETE.md`.
- Revue réelle LLM bornée (modèle de repli `gemini-3.5-flash-lite`, plafond 6) : 3 appels, 0 agent
  dégradé, 0 erreur, résumés agents et synthèse Gemini, décision `acceptable`, check 19/0/0.
- Validation sur 5 PR GitHub réelles publiques en mode `--no-llm` (`reports/real_pr/`, contrôle
  offline 11 ou 12 réussis / 0 échec) puis 2 revues LLM réelles bornées : `warden-template#1`
  (3 appels, `changes_required`/`high`, 3 NEW dette + 1 FIXED sécurité, check 25/0/0) et `pinky#6`
  (4 appels, `changes_required`/`high`, cycle de dépendances étendu 2→5 vérifié, check 23/0/0).
  Limites consignées : `TYPE_CHECKING` non filtré, règles Semgrep locales partielles, petit échantillon.
- Première passe complète : 446 passés, 2 échecs ; helper de test encodé explicitement en UTF-8 et
  attente hors ligne alignée sur `dependency=completed` sans constat (comportement réel déjà validé
  par le contrôleur et la revue réelle). Détails dans `docs/VALIDATION_REPORT.md`.
- Aucune conclusion de résolution SWE-bench ni de correction fonctionnelle n'est tirée des évaluations
  statiques ; les résultats CodeReviewer portent sur de petits sous-ensembles locaux.

## J8 — Extension de l'agent Sécurité et validation sur PR réelle

- `config/semgrep/local_rules.yaml` : 3 → **13 règles locales** couvrant `os.system`, `exec()`,
  SQL par formatage, désérialisation pickle/dill/marshal, `yaml.load` non sûr, MD5/SHA-1,
  `verify=False`, contexte SSL non vérifié et clé privée codée en dur (en plus de `shell=True`,
  `eval()` et clé AWS). Chaînes non ASCII échappées en `\uXXXX` pour éviter le mojibake Semgrep
  Windows.
- `src/analyzers/security/analysis.py` : catégorie `deserialization` reconnue (pickle/marshal/dill/
  yaml) avant `injection` ; `src/evaluation/runner.py` : glossaires anglais `cryptography` et
  `insecure_configuration` pour le juge lexical.
- `scripts/check_security_setup.py` : 12 extraits vulnérables + `clean.py`, tous couverts ; exécution
  `--strict` réussie (12/12 détectés, `clean.py` propre). Tests ciblés sécurité : 39 passés.
- Profil registre vérifié : packs seuls (`p/security-audit`, `p/secrets`, `p/python`) détectent
  8/12 extraits (`--strict` code 2 : `os_system`, `private_key`, `sql_format`, `yaml_load` manqués) ;
  profil combiné règles locales + packs : 12/12, `clean.py` propre, code 0, avec doublons sur les
  motifs communs. Revue hors ligne `Cubic#1` avec ce profil
  (`reports/real_pr/cubic1_offline_registry`, check 12/0/0) : 15 constats Sécurité (9 FIXED,
  6 EXISTING MD5), dont `pickle.dumps` à `constructor.py:1567`.
- Validation PR réelle `algodelinux/Cubic#1` : hors ligne (10 constats Sécurité : 7 FIXED, 3 EXISTING
  MD5 ; check 12/0/0) et LLM borné (`reports/real_pr/cubic1_llm`, 3 appels, 0 dégradé,
  `changes_required`/`high`, 17 constats corrélés, check 25/0/0). Détails et limites dans
  `docs/VALIDATION_REPORT.md`.
- Évaluations CodeReviewer et SWE-bench réexécutées avec les règles étendues : résultats reportés dans
  `docs/EVALUATION_CODEREVIEWER.md`, `docs/EVALUATION_SWEBENCH.md` et `docs/VALIDATION_REPORT.md`.


## J9 — Intégration réelle du harness SWE-bench (Windows/Docker) et passages à l'échelle CodeReviewer

- Environnement d'évaluation isolé `.venv-swebench/` avec `swebench==5.0.2` ; le `.venv/` du projet et
  `.env` ne sont pas modifiés.
- `scripts/prepare_swebench_harness_subset.py` : extraction en flux des **mêmes** 5 `instance_id`
  depuis `SWE-bench/SWE-bench` (split `test`) vers `workspaces/eval/swebench/harness_subset.json`,
  car le Parquet local ne contient pas les champs requis par `swebench 5.x` (`image`, `eval_script`,
  `eval_type`, `log_parser`). Archives originales intactes.
- `src/datasets/swe_bench/_harness_entry.py` : wrapper Windows qui force LF pour `eval.sh`/`patch.diff`
  et UTF-8 en lecture/écriture pour `test_output.txt`, `report.json`, `run_instance.log`, puis délègue
  au module officiel ; `harness.py` le sélectionne automatiquement sous Windows. Le paquet installé
  dans `.venv-swebench` a été restauré intact (`pip install --force-reinstall --no-deps swebench==5.0.2`).
- Test de non-régression ajouté dans `tests/datasets/test_swebench_resolution.py` (LF + UTF-8), et test
  de commande renforcé (le wrapper ne doit pas transmettre le nom du module comme argument).
- `.gitignore` : ajout de `.venv-swebench/` et `logs/run_evaluation/` ; `pyproject.toml` exclut
  `.venv-swebench` de Ruff.
- Résultat réel du harness officiel (sous-ensemble de 5, `--max-workers 1`) : 5 soumis, 4 jugés,
  **1 résolu** (`pallets__flask-4169` : `FAIL_TO_PASS` 1/1, `PASS_TO_PASS` 24/24), 3 non résolus
  (`psf__requests-1888`, `psf__requests-2466`, `psf__requests-4718`), 1 patch vide
  (`psf__requests-2873`), 0 erreur, 0 échec infrastructure. Rapport officiel conservé dans
  `reports/eval/swebench_resolution_harness/harness/agents-patchgen-gemini-3.5-flash-lite.agents-pred-wrapper2-20261225.json`.
- Un gold-check réel antérieur sur `pallets__flask-4169` avait confirmé 1/1 résolu après correction LF ;
  les essais précédents (CRLF/cp1252, démon arrêté, schéma incomplet) sont documentés dans
  `docs/EVALUATION_SWEBENCH.md`.
- Passage CodeReviewer à 200 échantillons par tâche (`--limit 200 --scan 2000 --seed 0 --output-dir
  workspaces/eval/codereviewer_200`, archives intactes) :
  - MSG (`reports/eval/codereviewer_msg_200/`) : 200 chargés/utilisables, 200 références, 0 exclusion,
    0 erreur d'agent, 10 reconstructions approximatives ; 73 constats prédits (56 `size`, 17
    `complexity`), 0 appariement ; TP=0, FP=73, FN=200, rappel 0,000, précision borne basse 0,000.
  - CLS (`reports/eval/codereviewer_cls_200/`) : 200 évalués, 0 exclusion, 0 erreur d'agent, 0 label
    manquant ; prévalence 0,520, taux d'alerte 0,180 ; TP=16, FP=20, FN=88, TN=76 ; exactitude 0,460,
    précision 0,444, rappel 0,154, F1 0,229, MCC −0,071 ; baseline toujours-alerter F1 0,684.
  - REF déterministe (`reports/eval/codereviewer_ref_200/`) : 200 `no_change`, 0 valide, syntaxe
    finale 188/200 valide (0,940), 0 exact, similarité moyenne de lignes 0,987.

## J10 — Compléments 19–24 : CLS/MSG/REF, separation SWE-bench, états officiels et tableau de bord Flask

- **CLS** : définition empirique de la classe positive (`y=1`/`msg` non vide, vérifiée 15 626/31 252),
  conversion constat actif ≥ `MEDIUM` → prédiction, exclusions explicites ; métriques par classe,
  support, baselines, sous-groupes (`language`, `project`, `reconstruction`), ablations individuelles
  réellement exécutées (workflow relancé sans `technical_debt` ou sans `security`, 0 appel LLM),
  métadonnées bootstrap (percentile, 300 rééchantillonnages, unité hunk, niveau 0,95, graine 0).
- **MSG** : matching configurable (critères examinés séparément, seuils déclarés avant évaluation,
  un-pour-un glouton, ambiguïté, option many-to-many), enregistrements par association avec preuves,
  critères satisfaits/non satisfaits, décision et justification ; statistiques globales et par agent
  distinguant références adressables/non adressables, faux positifs, faux négatifs, ambiguës et non
  évaluables. Rejeu `--from-results` sur les constats persistés (30 et 200 échantillons), sans appel
  LLM ni réexécution d'agent.
- **REF** : séparation génération/évaluation (`ref_isolation.py` : `GenerationRequest` sans
  `target_code`/`reference_diff`), copie de travail et préservation de l'original, refus de chemins
  hors workspace et d'éditions ambiguës, syntaxe et diff traçables ; dimensions séparées
  (`syntactic_validity`, `reference_similarity`, `functional_tests`) ; tests fonctionnels explicitement
  indisponibles (`available=false`, `executed=0`). Rapports 30/200 relancés en mode déterministe.
- **SWE-bench** : `spaces.py` sépare espace de génération et référence d'évaluation ;
  `workspace.py` vérifie le `base_commit` et nettoie les worktrees ; `PatchGenerator` indépendant
  avec vérification de non-vacuité, applicabilité et chemins autorisés ; `states.py` définit les 12
  états et calcule des taux distincts avec dénominateurs explicites. `run_swebench_static_eval.py
  --harness-report ...` produit le rapport combiné : 4 patchs générés, 1 vide, 4 applicables,
  4 syntaxe valide, 4 exécutés par le harness, 1 passé (`resolved_confirmed` pour
  `pallets__flask-4169`), 3 échecs, 4 `resolution_not_confirmed`, 0 `validation_unavailable`.
- **Flask** : `src/ui/benchmarks.py` (lecture seule des `results.json` autorisés, sans recalcul),
  routes `/benchmarks`, `/benchmarks/agents`, `/benchmarks/history`, `/benchmarks/<task>`,
  `/benchmarks/<task>/<report_id>`, `/benchmarks/<task>/<report_id>/instance/<index>` ; garde-fous
  liste blanche de préfixes, regex d'identifiant et contrôle du parent résolu ; vues avec états
  `ok`/`partial`/`unavailable`/`empty`/`error`, dénominateur nul masqué et expliqué, synthèse sans
  score global mixte. Vérification navigateur intégré par snapshot d'accessibilité (capture visuelle
  indisponible : surface masquée) sur `/benchmarks`, `/benchmarks/cls` et
  `/benchmarks/swebench/swebench_static`.
- **Rapports rafraîchis** : `codereviewer_msg` et `_200` par rejeu, `codereviewer_ref` et `_200` en
  déterministe, `swebench_static` combiné au rapport officiel. `codereviewer_cls_200` et
  `codereviewer_ref_llm` restent d'ancien schéma (affichés partiellement, jamais recalculés).

## J11 — Enchaînement automatique agents → datasets après chaque revue (2026-12-25)

- **Demande** : lancer automatiquement les évaluations datasets dès que les agents ont terminé et
  produit leurs résultats, de façon séquentielle pour chaque PR, afin d'obtenir à la fin les résultats
  d'analyse et de résolution dans l'interface.
- **Pipeline** (`src/pipeline/__init__.py`, `src/pipeline/dataset_suite.py`) : `DatasetSuiteRunner`
  exécute cinq tâches séquentielles via les scripts CLI existants en sous-processus isolé (timeout
  par tâche) : MSG, CLS avec ablations, REF déterministe, diagnostic SWE-bench avec Sécurité/règles
  locales, validation statique SWE-bench combinée au dernier rapport harness officiel persistant.
  Aucun nouvel appel LLM, aucun harness Docker relancé, aucun import de `src.evaluation`/`src.datasets`.
- **Flask** (`src/ui/app.py`, `src/ui/jobs.py`, `src/ui/templates/{index,job}.html`,
  `src/ui/static/style.css`) : case `run_datasets` cochée par défaut ; la revue reste `running`
  pendant l'étape datasets puis passe `done` ; nouveaux champs persistés `run_datasets`,
  `dataset_status`, `dataset_tasks`, `dataset_error`, `pipeline_stage` ; tableau des tâches avec
  durée, détail et lien « Consulter » vers `/benchmarks/<tâche>/<report_id>`.
- **Isolation et sécurité** : un rapport par job et par tâche (`prefix_slug_token`, ≤ 80 caractères)
  sans jamais écraser un dossier existant ; journaux masqués `reports/<slug>/eval_logs/<clé>.log` ;
  verrou partagé entre jobs pour sérialiser les suites de plusieurs PR ; entrée manquante
  `unavailable` (jamais zéro), échec/timeout `error` par tâche (`partial` ou `error` au global) sans
  invalider la revue ni supprimer ses rapports ; erreurs et raisons masquées dans `job.json` et l'UI.
- **Réglage** : `DATASET_PIPELINE_LIMIT=5` par défaut (30 reproduit les sous-ensembles validés mais
  allonge fortement Semgrep), `DATASET_PIPELINE_TIMEOUT_SECONDS=600` par tâche, ablations CLS
  activées, agents `technical_debt,security` ; variables documentées dans `.env.example` et README.
- **Correctif réel découvert par le pipeline** : sur un échantillon MSG réel, le rappel adressable
  était `None` (dénominateur nul) et `_plain_language_report` levait
  `TypeError: unsupported format string passed to NoneType.__format__` après ~2 min d'analyse.
  Correction dans `src/datasets/code_reviewer/evaluate_msg.py` (formateurs `_percent`/`_number`
  affichant `indisponible (dénominateur nul)`) et test de non-régression ajouté. Le premier smoke réel
  (limite 5) a ensuite été arrêté par la limite de temps de l'outil pendant le diagnostic SWE-bench ;
  un second smoke complet avec limite explicite plus longue a terminé les cinq tâches en **686,41 s**
  (statut `done`, cinq rapports valides, journaux sans secret, cinq pages `/benchmarks` rendues en
  200 ; détail dans `docs/VALIDATION_REPORT.md` §5.6).
- **Tests** : `tests/ui/test_dataset_pipeline.py` (12 tests : cinq tâches/identifiants, entrées
  manquantes `unavailable`, erreurs masquées, non-écrasement, harness absent, sérialisation par verrou,
  intégration Flask, échec isolé, case décochée, runner absent, assainissement des tâches), extension
  de `tests/test_module_independence.py` (pipeline sans import évaluation) et de
  `tests/datasets/test_codereviewer_evaluators.py` (rapport MSG avec dénominateur nul).

## Problèmes rencontrés et décisions techniques

| Problème | Décision / correctif |
|---|---|
| Clés API/tokens présents dans `.env` | Ne jamais afficher ; `configured True/False` uniquement ; masquage central ; `.env` exclu de Git |
| Clones imbriqués `repos/workspaces/...` | `RepoCache.root = Path(root).resolve()` ; suppression du dossier généré par notre essai uniquement |
| Docker installé mais démon arrêté (2026-12-24) | Ne pas nettoyer Docker ; documenter ; livrer diagnostic + génération + validation statique honnêtes ; le harness a ensuite été exécuté le 2026-12-25 après démarrage du démon |
| `gemini-3.8-flash` 504/503, `gemini-2.5-flash` 404 | Surcharge de commande `LLM_MODEL=gemini-3.5-flash-lite` pour les essais bornés ; `.env` inchangé |
| Tests d'intégration Semgrep ignorés sous Windows | Remplacer le test de présence par `semgrep_available()` (exécutable du venv) |
| Contrôle C02/C03 hors ligne en échec avec Dépendances `completed` | Aligner le contrôle sur le comportement réel : aucun appel LLM sans constat |
| Prompt REF trop grand / échec LLM | Refus avant appel, compteurs exacts, statuts `llm_error`/`budget_exhausted` testés |
| `UnicodeEncodeError` du script de contrôle | Reconfigurer stdout en UTF-8 |
| Sortie UTF-8 de script décodée en cp1252 dans un test | Encodage UTF-8 explicite du sous-processus dans le helper de test |
| Ancienne attente de test : 3 agents `partial` hors ligne | Aligner sur le comportement réel : Dépendances sans constat reste `completed` |
| `OfflineLLM` héritait du compteur de `BaseLLM` (`llm_calls=3` en `--no-llm`) | Surcharge de `complete()` pour échouer sans incrément : compteur et quota restent à 0 ; test renforcé (`llm_calls == 0`) |
| Harness SWE-bench : champs `image`/`eval_script` absents du Parquet local | JSON dérivé depuis le dataset Hugging Face officiel, mêmes identifiants, archives intactes |
| Harness SWE-bench sous Windows : `eval.sh`/`patch.diff` en CRLF | Wrapper projet `_harness_entry.py` force LF ; paquet officiel non modifié |
| Harness SWE-bench : `UnicodeEncodeError`/`UnicodeDecodeError` cp1252 | Wrapper force UTF-8 en lecture et écriture pour `test_output.txt`, `report.json`, `run_instance.log` |
| Wrapper lancé avec l’argument module résiduel | Correction de la découpe de commande dans `harness.py` (`command[3:]`) et test renforcé |
| `prepare_swebench_harness_subset.py` : `datasets` absent du `.venv` | Exécution avec `.venv-swebench/Scripts/python.exe` ; message d’erreur clarifié |
| MSG : `recall_addressable_references=None` formaté avec `:.1%` | Formateurs `_percent`/`_number` affichant `indisponible (dénominateur nul)` ; test de non-régression |
| Semgrep lent par échantillon sous Windows (~10–12 s par invocation, scans BASE/HEAD) | Défaut `DATASET_PIPELINE_LIMIT=5`, timeout 600 s par tâche ; smoke réel 5 échantillons mesuré à 686,41 s |

## Synthèse des fichiers modifiés et créés

Fichiers créés principalement :
- `src/core/redaction.py` ;
- `src/datasets/code_reviewer/evaluate_msg.py`, `evaluate_cls.py`, `evaluate_ref.py`, `refinement.py` ;
- `scripts/run_codereviewer_msg_eval.py`, `run_codereviewer_cls_eval.py`, `run_codereviewer_ref_eval.py`,
  `prepare_codereviewer_subsets.py`, `run_ui.py`, `prepare_swebench_harness_subset.py` ;
- `src/datasets/swe_bench/_harness_entry.py` ;
- `src/ui/__init__.py`, `src/ui/app.py`, `src/ui/jobs.py`, `src/ui/templates/{base,index,job,report}.html`,
  `src/ui/static/style.css` ;
- `tests/core/test_redaction.py`, `tests/analyzers/test_security_subprocess_env.py`,
  `tests/integration/test_workflow_resilience.py`, `tests/datasets/test_codereviewer_evaluators.py`,
  `tests/datasets/test_refinement_engine.py`, `tests/ui/test_app.py` ;
- `docs/IMPLEMENTATION_LOG.md`, `docs/RECETTE_COMPLETE.md` (réécrits/créés pour cette mission) ;
- `src/datasets/code_reviewer/ref_isolation.py`, `src/datasets/swe_bench/spaces.py`,
  `src/datasets/swe_bench/states.py`, `src/ui/benchmarks.py` ;
- `src/ui/templates/_charts.html`, `benchmark_synthesis.html`, `benchmark_task.html`,
  `benchmark_agents.html`, `benchmark_history.html`, `benchmark_instance.html` ;
- `tests/datasets/test_swebench_spaces_states.py`, `tests/ui/test_benchmarks.py` ;
- `src/pipeline/__init__.py`, `src/pipeline/dataset_suite.py`, `tests/ui/test_dataset_pipeline.py`
  (pipeline automatique post-revue, J11).

Fichiers modifiés principalement :
- `src/orchestration/workflow.py` et agents/services (masquage des logs/erreurs, robustesse, nettoyage) ;
- `src/evaluation/review_acceptance.py` ;
- `src/datasets/swe_bench/loader.py`, `workspace.py`, `offline_eval.py` ;
- `scripts/run_codereviewer_eval.py`, `scripts/run_swebench_static_eval.py`,
  `scripts/check_review_report.py` ;
- `tests/test_module_independence.py`, `tests/datasets/test_swebench_offline_eval.py`,
  `tests/integration/test_review_acceptance.py`, `tests/integration/test_demo_pr_expected_results.py`,
  `tests/integration/demo_pr_support.py`, `tests/analyzers/test_security_real_semgrep.py`,
  `tests/datasets/test_scripts_smoke.py` ;
- `scripts/make_demo_pr_repo.py`, `src/evaluation/review_acceptance.py`,
  `scripts/check_review_report.py` ;
- `requirements.txt`, `pyproject.toml`, `.env.example` ;
- `README.md`, `docs/ARCHITECTURE.md`, `docs/AMELIORATIONS.md`, `docs/EVALUATION_SWEBENCH.md`,
  `docs/EVALUATION_CODEREVIEWER.md`, `docs/VALIDATION_REPORT.md`.
- compléments 19–24 : `src/datasets/code_reviewer/{evaluate_cls,evaluate_msg,evaluate_ref,refinement,normalize}.py`,
  `src/datasets/swe_bench/{diagnose,offline_eval,resolution,patch_generator,workspace}.py`,
  `scripts/{run_codereviewer_cls_eval,run_codereviewer_msg_eval,run_swebench_static_eval}.py`,
  `src/ui/app.py`, `src/ui/templates/base.html`, `src/ui/static/style.css`,
  `tests/datasets/{test_codereviewer_evaluators,test_refinement_engine}.py`.
- pipeline automatique J11 : `config/settings.py` (réglages `dataset_pipeline_*`, limite 5 par défaut),
  `src/ui/app.py` (injection du runner), `src/ui/jobs.py` (champs/statuts/assainissement datasets),
  `src/ui/templates/{index,job}.html`, `src/ui/static/style.css`,
  `src/datasets/code_reviewer/evaluate_msg.py` (formatage dénominateur nul),
  `tests/datasets/test_codereviewer_evaluators.py`, `tests/test_module_independence.py`,
  `.env.example`, `README.md`, `docs/*`.

Aucun fichier de données brut n'a été modifié ; aucun fichier `.env` n'a été copié dans les livrables.

## Tests et contrôles exécutés

- Exécution finale 2026-12-25 après pipeline automatique J11 :
  `PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe -m pytest -q` →
  **503 passed in 557.57s (0:09:17)**, 0 échec, 0 skip (inclut les 47 tests UI et les 12 tests
  `tests/ui/test_dataset_pipeline.py`). Exécution réalisée en parallèle du smoke réel Semgrep,
  d'où un temps plus long qu'en exécution isolée.
- Exécution précédente (compléments 19–24) : `489 passed in 221.32s (0:03:41)`, 0 échec, 0 skip.
- Tests ciblés J11 : `tests/test_module_independence.py`,
  `tests/datasets/test_codereviewer_evaluators.py::test_msg_plain_language_handles_undefined_addressable_recall`,
  `tests/ui/test_dataset_pipeline.py` → `17 passed`.
- Smoke réel du pipeline automatique (5 échantillons, tâches réelles) : voir J11 ci-dessus.
- Ajout du scénario de démonstration **PR F** (`pr-f-all-agents`) dans `scripts/make_demo_pr_repo.py`,
  `src/evaluation/review_acceptance.py`, `scripts/check_review_report.py` et les tests d'intégration :
  il cumule les 3 agents et les statuts NEW/FIXED/EXISTING ; dépôt prêt à pousser généré dans
  `D:\M1_AI\M2_Master\AI_Agentic\demo-review-all-agents` (aucun push GitHub effectué).
- `python -m ruff check .` : `All checks passed!`.
- `python -m compileall -q src scripts tests config` et import de 11 modules clés : OK.
- Tests ciblés SWE-bench (wrapper LF/UTF-8 inclus) : `pytest tests/datasets/test_swebench_resolution.py` → 19 passed in 11.90s.
- Tests ciblés : `tests/ui/test_app.py` (23), `tests/datasets/test_scripts_smoke.py`,
  `tests/datasets/test_swebench_offline_eval.py`, `tests/integration/test_review_acceptance.py`,
  `tests/integration/test_demo_pr_expected_results.py`, `tests/datasets/test_codereviewer_evaluators.py`,
  `tests/datasets/test_refinement_engine.py`, `tests/test_module_independence.py`.
- Contrôles réels : `check_security_setup.py`, `check_llm_setup.py` (modèle de repli),
  `run_full_review --no-llm`, `run_full_review` LLM borné, `check_review_report.py` (modes offline et
  LLM), `run_ui.py` + requêtes HTTP, évaluations CodeReviewer MSG/CLS/REF, SWE-bench diagnostic /
  génération / validation statique / `--check-env`.
