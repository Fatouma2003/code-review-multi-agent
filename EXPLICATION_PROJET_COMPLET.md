# Explication complète du projet — modifications, fonctionnement, rapports et résultats

**Date de synthèse :** 2026-12-25  
**Projet :** Agent orchestrateur de revue de code et détection de régressions architecturales  
**Périmètre :** état réel du dépôt local, des scripts, des tests et des rapports persistés.  
**Règle de lecture :** ce document décrit uniquement des fonctionnalités présentes dans le code et des
résultats réellement observés. Les limites et les éléments non validés sont signalés explicitement.
Aucune clé API, aucun token et aucune valeur sensible du `.env` ne sont reproduits ici.

---

## Sommaire

1. [Vue d'ensemble du projet](#1-vue-densemble-du-projet)
2. [Ce qui a été changé dans tout le projet](#2-ce-qui-a-été-changé-dans-tout-le-projet)
3. [Fonctionnement détaillé et résultats attendus par partie](#3-fonctionnement-détaillé-et-résultats-attendus-par-partie)
4. [Contenu détaillé des rapports générés](#4-contenu-détaillé-des-rapports-générés)
5. [Résultats réels observés](#5-résultats-réels-observés)
6. [Limites et éléments non validés](#6-limites-et-éléments-non-validés)
7. [Commandes utiles de reproduction et de consultation](#7-commandes-utiles-de-reproduction-et-de-consultation)
8. [Carte des fichiers ajoutés ou modifiés](#8-carte-des-fichiers-ajoutés-ou-modifiés)

---

## 1. Vue d'ensemble du projet

Le projet automatise la revue d'une Pull Request GitHub en comparant l'état **BASE** et l'état
**HEAD** de la PR. Il combine :

1. des **analyseurs déterministes** qui produisent les faits mesurables (dépendances, complexité,
   taille, duplication, vulnérabilités Sécurité via Semgrep) ;
2. **quatre agents** orchestrés par LangGraph : Dépendances, Dette technique, Sécurité et
   Synthétiseur ;
3. une **synthèse finale** qui corrèle les constats et produit une décision et un niveau de risque ;
4. une **interface Flask locale** pour soumettre une PR, suivre un job, consulter et télécharger les
   rapports ;
5. des **évaluations locales indépendantes** CodeReviewer (MSG, CLS, REF) et SWE-bench (diagnostic,
   génération de patchs, validation statique, harness officiel Docker) ;
6. un **pipeline automatique post-revue** qui enchaîne ces cinq évaluations datasets après chaque
   revue réussie, lorsque l'option est demandée ;
7. un **tableau de bord Flask en lecture seule** (`/benchmarks`) qui affiche les rapports persistés
   sans recalculer les métriques.

### Principe de responsabilité

Le projet applique une séparation stricte entre les faits et l'interprétation :

- les **analyseurs décident des faits** : présence d'un constat, statut BASE/HEAD, gravité ;
- le **LLM explique et rédige** : il ne peut pas supprimer un constat déterministe ni abaisser une
  gravité, un statut, une décision ou un risque minimal ;
- une **erreur, un fichier ignoré ou un langage non analysé** est déclaré comme une limite de
  couverture, jamais comme « aucun problème » ;
- un **patch généré, applicable ou syntaxiquement valide n'est pas un bug résolu** : seul le harness
  officiel SWE-bench dans Docker peut confirmer une résolution ;
- les **évaluations datasets sont indépendantes du workflow de revue** : le workflow normal
  n'importe jamais `src/evaluation/` ni `src/datasets/`, et le pipeline automatique les appelle par
  sous-processus.

### Parcours complet d'une revue

```
PR GitHub
  │
  ├─► préparation du dépôt (BASE / HEAD, diff, fichiers alignés sur les renommages)
  │
  ├─► agent Dépendances  : graphes BASE/HEAD, cycles, impacts, règles de couches
  ├─► agent Dette        : complexité, fonctions longues, duplication, comparaison BASE/HEAD
  ├─► agent Sécurité     : Semgrep local ou packs configurés, secrets, corrélation BASE/HEAD
  │
  ├─► agent Synthétiseur : corrélation, décision, risque, couverture, repli déterministe
  │
  ├─► rapports persistés : dependency, debt, security, synthesis + review récapitulatif
  │
  └─► si l'option est cochée : pipeline datasets automatique et séquentiel
        ├─► CodeReviewer MSG
        ├─► CodeReviewer CLS avec ablations
        ├─► CodeReviewer REF déterministe
        ├─► SWE-bench diagnostic des agents
        └─► SWE-bench validation statique + dernier rapport harness officiel persistant
```

---

## 2. Ce qui a été changé dans tout le projet

Cette section regroupe les modifications par domaine. Les fichiers cités sont les sources réelles
du dépôt.

### 2.1 Noyau, appariement BASE/HEAD et rédaction

- **`src/core/matching.py`** : appariement un-pour-un des constats BASE/HEAD.
  - ajout d'une empreinte optionnelle `Finding.fingerprint` au format `groupe@@détail` ;
  - ordre d'appariement : empreinte exacte, puis même groupe dans l'ordre des lignes
    (`MODIFIED`), puis NEW/FIXED ;
  - les constats sans empreinte reçoivent une empreinte dérivée de leurs champs pour éviter les
    faux NEW/FIXED liés au numéro de ligne ou aux occurrences multiples.
- **`src/core/schemas.py`** : prise en charge de l'empreinte dans les schémas de constats.
- **`src/core/redaction.py`** : masquage central `mask_secrets`, `mask_finding_payload` et filtre
  `RedactingFilter` pour les logs, erreurs, rapports, scripts et interface Flask. Le masquage couvre
  les jetons GitHub/Gemini, clés AWS, clés privées PEM, en-têtes d'autorisation, affectations
  sensibles et chaînes à forte entropie.
- **`src/services/file_alignment.py`** : alignement BASE/HEAD pour les fichiers renommés, utilisé par
  la dette et la sécurité. Les dépendances ne l'utilisent pas volontairement afin qu'une rupture
  d'import reste visible.

### 2.2 Moteur de langages et analyseurs déterministes

- **`src/language_engine/`** : analyse Tree-sitter mutualisée pour Python, JavaScript, TypeScript,
  Java, C, C++, C#, Go, Rust, PHP et Ruby. Les extensions non prises en charge sont signalées
  explicitement (`unsupported_files` / `unsupported_languages`).
- **Dette technique (`src/analyzers/quality/`)** :
  - noms qualifiés (`Classe.méthode`), fonctions anonymes nommées d'après leur variable, noms
    C/C++ corrigés ;
  - comptage des nœuds de décision par langage, lecture des opérateurs logiques sur le nœud ;
  - empreintes fonctionnelles et de duplication ;
  - comparaison : une mesure en hausse devient `MODIFIED` ; une mesure en baisse reste `EXISTING`
    avec une mention d'amélioration partielle ;
  - identifiants uniques même pour des noms identiques.
- **Dépendances (`src/analyzers/dependency/`)** :
  - construction des graphes BASE/HEAD avec Tree-sitter et NetworkX ;
  - résolution des imports internes, modules externes, cycles et composantes fortement connexes ;
  - comparaison des arêtes et cycles, calcul de l'impact direct et transitif ;
  - règles de couches chargées depuis `config/architecture_rules.yaml`.
- **Sécurité (`src/analyzers/security/` et `config/semgrep/local_rules.yaml`)** :
  - Semgrep s'exécute dans un sous-processus avec un environnement filtré : les clés API et tokens
    du `.env` ne sont pas transmis ;
  - vérification de version réseau désactivée pour rester rapide et hors ligne ;
  - détection de l'exécutable Semgrep dans le `.venv` même non activé ;
  - 13 règles locales couvrant : `shell=True`, `os.system`, `eval`, `exec`, SQL par formatage,
    `pickle`/`dill`/`marshal`, `yaml.load` non sûr, MD5/SHA-1, TLS non vérifié, `verify=False`,
    clés AWS et clés privées codées en dur ;
  - les packs du registre (`p/security-audit`, `p/secrets`, `p/python`) restent activables
    explicitement via `SEMGREP_CONFIGS` ou `--semgrep-config` ;
  - dédoublonnage des alertes, seconde occurrence d'une même règle traitée comme `NEW`, troncature
    éventuelle signalée dans `analysis_errors` ;
  - un secret avec confiance Semgrep `HIGH` est escaladé en gravité `CRITICAL` par défaut, afin que
    la règle de décision « alerte critique » puisse se déclencher.
- **`scripts/check_security_setup.py`** : contrôle local des règles et des extraits vulnérables,
  utilisable avec `--strict` et `--config`.

### 2.3 Agents LLM et prompts

- **Agents (`src/agents/`)** : Dépendances, Dette technique, Sécurité et Synthétiseur.
- Les **prompts des agents Dépendances, Dette et Sécurité ont été conservés** ; les schémas de
  sortie et les validations de réponse restent en place.
- Les constats `EXISTING` ne sont plus envoyés au LLM par défaut
  (`LLM_EXPLAIN_EXISTING=false`) pour limiter le coût et le bruit ; le résumé le mentionne.
- **Sécurité** : la recommandation Semgrep est conservée ; la recommandation LLM est placée dans
  l'explication ; les lots sont bornés à 12 constats ; `max_tokens` est aligné sur la limite LLM.
- **Dépendances** : avertissement lorsque des constats ne sont pas transmis au LLM.
- **LLM** : fournisseur Gemini via `google-genai`, modèle configurable, budget d'appels, limites de
  tokens d'entrée/sortie, timeout, tentatives et niveau de raisonnement configurables.
- **Dégradation contrôlée** : si un agent LLM échoue, ses résultats déterministes sont conservés,
  l'agent est marqué dégradé et la couverture devient partielle
  (`DEGRADE_ON_LLM_FAILURE=true`).

### 2.4 Synthétiseur

- **`src/agents/synthesizer_agent/facts.py`** : calcul en code des faits (décomptes, couverture,
  causes de couverture partielle, constats bloquants).
- **`src/agents/synthesizer_agent/agent.py`** :
  - prompt compacté et borné à 60 000 caractères ;
  - champ `finding_ids` pour relier chaque constat corrélé à ses sources ;
  - **recalage** après réponse LLM : gravités et statuts repris des sources, ajout des constats
    `NEW`/`MODIFIED` de gravité au moins moyenne omis par le LLM, couverture recalée, compteurs
    recalculés ;
  - **planchers de décision** : une alerte critique impose `changes_required` ; une alerte grave ou
    une analyse incomplète impose `human_review_required` ; la décision et le risque ne peuvent pas
    être inférieurs à ces planchers ;
  - relance corrective conditionnelle ;
  - **synthèse de repli déterministe** si le LLM échoue, activée par le workflow
    (`fallback_on_failure=true`).
- **`src/agents/synthesizer_agent/schemas.py`** et `prompts.py` adaptés à ces champs.

### 2.5 Orchestration, budget et résilience

- **`src/orchestration/workflow.py` et `state.py`** :
  - graphe LangGraph conservé avec les mêmes nœuds et le même ordre ;
  - préparation de la PR et des fichiers BASE/HEAD ;
  - exécution de chaque agent et sauvegarde de son rapport dès qu'il est prêt ;
  - réservation centralisée du budget LLM avant les appels ;
  - priorité de financement en cas de budget insuffisant : Sécurité, Dette technique, Synthétiseur,
    Dépendances ;
  - isolation des erreurs par agent, messages masqués et tronqués ;
  - mode `--no-llm` : aucun appel LLM, rapports déterministes et synthèse de repli ;
  - transmission des fichiers trop gros, binaires ou illisibles dans les limites de couverture.
- **`src/evaluation/review_acceptance.py`** : règles d'acceptation et cohérence décision/risque.
- **`src/services/llm_service.py`** : comptage des appels, budget, gestion des erreurs et des
  réservations.

### 2.6 Scripts CLI, rapports et contrôles

- **`scripts/run_full_review.py`** : revue complète CLI avec options LLM, `--no-llm`, budget et
  options Sécurité.
- **`scripts/run_dependency_pr.py`**, **`run_technical_debt.py`**, **`run_security_pr.py`** :
  exécution par agent.
- **`scripts/check_review_report.py`** : contrôles hors ligne et LLM, sortie UTF-8 robuste sous
  Windows.
- **`scripts/show_review.py`** : affichage lisible d'une revue.
- **`scripts/check_llm_setup.py`** : appel court de vérification LLM sans afficher la clé.
- **`scripts/make_demo_pr_repo.py`** : génération des scénarios de démonstration A–F.
- Les rapports sont écrits dans le dossier de sortie demandé : `dependency_*.json`,
  `debt_*.json`, `security_*.json`, `synthesis_*.json` et `review_*.json`.

### 2.7 Interface Flask de revue

- **`src/ui/app.py`** : fabrique `create_app(settings=None, runner=None, dataset_runner=None)`.
  - validation locale de l'URL GitHub, du workspace et du budget ;
  - pages liste, détail et rapport d'un job ;
  - téléchargement limité aux quatre rapports connus (`dependency`, `debt`, `security`,
    `synthesis`) avec vérification du chemin sous le dossier du job et sous `reports_dir` ;
  - échappement Jinja et en-têtes de sécurité (CSP, `X-Frame-Options`, `X-Content-Type-Options`,
    `Referrer-Policy`) ;
  - réponses 400/404/409/413 selon les cas.
- **`src/ui/jobs.py`** :
  - jobs en arrière-plan dans un thread daemon ;
  - persistance atomique de `reports/{slug}/job.json` ;
  - verrou interne et refus des conflits de PR active ;
  - reprise d'un job resté `queued`/`running` après arrêt du processus : marqué `error`,
    `interrupted=true`, sans reprise silencieuse ;
  - masquage des erreurs persistées ;
  - champs du pipeline datasets : `run_datasets`, `dataset_status`, `dataset_tasks`,
    `dataset_error`, `pipeline_stage`.
- **Templates et statique** : `src/ui/templates/`, `src/ui/static/style.css`, lanceur
  `scripts/run_ui.py`.

### 2.8 Évaluations CodeReviewer (MSG, CLS, REF)

- **Préparation (`scripts/prepare_codereviewer_subsets.py`, `src/datasets/code_reviewer/`)** :
  lecture en flux des archives ZIP locales sans extraction complète ni modification ; sous-ensembles
  reproductibles de 30 puis 200 échantillons par tâche, graine 0.
- **MSG (`evaluate_msg.py`, `run_codereviewer_msg_eval.py`)** :
  - évaluation des commentaires générés par les agents ;
  - appariement configurable : stratégie, seuils de similarité, tolérance de ligne, catégorie,
    pertinence technique, agent compétent, décisions un-pour-un ;
  - enregistrements par association avec preuves, critères satisfaits/non satisfaits et
    justification ;
  - statistiques globales et par agent, distinction commentaires adressables / non adressables,
    faux positifs, faux négatifs, paires ambiguës et non évaluables ;
  - rejeu `--from-results` sans réexécuter les agents ni appeler un LLM ;
  - correctif réel : le rappel adressable `None` (dénominateur nul) est affiché
    `indisponible (dénominateur nul)` au lieu de faire échouer le rapport en langage clair.
- **CLS (`evaluate_cls.py`, `run_codereviewer_cls_eval.py`)** :
  - classification binaire sur les vrais labels `y` : classe positive = `y=1` / commentaire humain
    non vide ; classe négative = `y=0` / `msg` vide ;
  - prédiction positive = au moins un constat actif (`MODIFIED` ou `NEW`) de gravité ≥ `MEDIUM` ;
  - matrice de confusion, exactitude, précision, rappel, F1, MCC, exactitude équilibrée,
    prévalence, taux d'alerte, métriques par classe, support, baselines ;
  - exclusions explicites des échantillons non normalisables ou en erreur d'agent ;
  - intervalles de confiance bootstrap percentile (300 rééchantillonnages, graine 0) ;
  - sous-groupes langage, projet et type de reconstruction ;
  - **ablations individuelles réelles** : workflow relancé avec `technical_debt` retiré puis avec
    `security` retiré, 0 appel LLM ; ce n'est pas une suppression post-hoc de constats.
- **REF (`evaluate_ref.py`, `refinement.py`, `ref_isolation.py`,
  `run_codereviewer_ref_eval.py`)** :
  - moteur `CodeRefinementEngine` : mode déterministe par éditions exactes et mode LLM borné ;
  - contrôle de taille du prompt avant appel, marqueurs de données non fiables contre les
    injections ;
  - validation des chemins, motif unique, application sur copie, conservation de l'original,
    syntaxe Tree-sitter, diff unifié ;
  - statuts `ok`, `no_change`, `parse_error`, `invalid_edit`, `syntax_error`, `llm_error`,
    `budget_exhausted`, `engine_error` ;
  - dimensions séparées : validité syntaxique, comparaison indicative à la référence, tests
    fonctionnels explicitement indisponibles (`available=false`, `executed=0`, taux `null`) ;
  - `reference_target_passed_to_engine=false` : la référence n'est jamais transmise au moteur.
- **Rapports** : `results.json`, `summary.md`, `matches.csv` ; les anciens rapports `cls_200` et
  `ref_llm` sont conservés et affichés partiellement sans recalcul.

### 2.9 SWE-bench local et harness officiel

- **Lecture (`loader.py`)** : Parquet locaux lus en flux avec `pyarrow`, ainsi que JSON/JSONL ;
  sous-ensemble local de 5 instances (`pallets__flask-4169`, `psf__requests-1888`,
  `psf__requests-2466`, `psf__requests-2873`, `psf__requests-4718`).
- **Diagnostic (`diagnose.py`, `run_swebench_diagnosis.py`)** : les agents d'analyse statique sont
  évalués dans le sens inverse (patch de référence retiré) et dans le sens direct (patch appliqué),
  avec métriques de détection, fausses alarmes, localisation et discrimination de Youden.
- **Isolation génération/évaluation (`spaces.py`, `spaces` / `ref_isolation`)** : la référence
  (patch, tests) n'est jamais transmise au générateur ; tests anti-fuite dédiés.
- **Workspace (`workspace.py`)** : racine du cache résolue en absolu, commit exact vérifié,
  worktrees nettoyés, erreurs de clone/commit typées.
- **Générateur de patchs (`patch_generator.py`)** : interface indépendante, fichiers autorisés,
  diff unifié, vérification de non-vacuité et d'applicabilité.
- **Validation statique (`offline_eval.py`, `run_swebench_static_eval.py`)** :
  - application réelle du patch dans un worktree ;
  - contrôle des chemins dangereux, refus des tests touchés, contrôle syntaxique Python via
    Tree-sitter ;
  - comparaison indicative au patch de référence (mêmes fichiers, similarité, correspondance
    exacte) ;
  - **aucune exécution de tests du dépôt** dans cette voie statique ;
  - 12 états distincts et taux à dénominateurs séparés (`states.py`).
- **Harness officiel (`harness.py`, `_harness_entry.py`, `run_swebench_resolution.py`)** :
  - `swebench==5.0.2` installé dans l'environnement isolé `.venv-swebench/`, sans modifier
    `.venv/` ;
  - wrapper Windows `_harness_entry.py` : LF forcé pour `eval.sh`/`patch.diff`, UTF-8 pour
    `test_output.txt`, `report.json` et `run_instance.log` ;
  - sous-ensemble au schéma complet préparé depuis le dataset Hugging Face officiel avec les mêmes
    identifiants (`scripts/prepare_swebench_harness_subset.py`), sans toucher aux archives ;
  - aucune modification du paquet officiel ; test de non-régression dédié.
- **Résolution** : la génération de patchs est plafonnée et distincte de l'évaluation officielle ;
  seul le harness confirme `resolved_confirmed`.

### 2.10 Tableau de bord Flask des benchmarks

- **`src/ui/benchmarks.py`** et templates `_charts.html`, `benchmark_synthesis.html`,
  `benchmark_task.html`, `benchmark_agents.html`, `benchmark_history.html`,
  `benchmark_instance.html`.
- Routes :
  - `/benchmarks` : synthèse des rapports et explications, sans score global mixte ;
  - `/benchmarks/<task>` et `/benchmarks/<task>/<report_id>` : pages par tâche et par rapport ;
  - `/benchmarks/agents` : statistiques MSG par agent et ablations CLS persistées ;
  - `/benchmarks/history` : historique des rapports et revues enregistrées ;
  - `/benchmarks/<task>/<report_id>/instance/<index>` : détail d'un exemple persistant.
- **Lecture seule stricte** :
  - seuls les `reports/eval/<report_id>/results.json` aux préfixes autorisés
    (`codereviewer_cls`, `codereviewer_msg`, `codereviewer_ref`, `swebench_`) sont lus ;
  - identifiant validé par regex `^[a-z0-9][a-z0-9._-]{0,79}$`, contrôle du parent résolu ;
  - aucun recalcul de métrique : les valeurs affichées sont celles du JSON persisté ;
  - états `ok`, `partial` (ancien schéma), `unavailable`, `empty`, `error` ;
  - métriques à dénominateur nul masquées avec explication ;
  - aucun agrégat global mixte entre tâches.

### 2.11 Pipeline automatique post-revue

- **`src/pipeline/dataset_suite.py`** : `DatasetSuiteRunner` exécute cinq tâches séquentielles par
  sous-processus isolé, avec timeout par tâche :
  1. CodeReviewer MSG ;
  2. CodeReviewer CLS avec ablations ;
  3. CodeReviewer REF déterministe ;
  4. SWE-bench diagnostic des agents (Sécurité et règles locales) ;
  5. SWE-bench validation statique des patchs persistés, combinée au dernier rapport harness
     officiel trouvé sous `reports/eval/swebench_resolution_harness/` s'il existe.
- **Déclenchement** : case `run_datasets` cochée par défaut sur le formulaire ; un POST sans cette
  case n'exécute pas les datasets.
- **Enchaînement et statut** :
  - les rapports de revue sont persistés avant l'étape datasets ;
  - le job reste `running` pendant l'étape datasets puis passe `done` ;
  - un échec de revue saute l'étape datasets (`dataset_status` `skipped` ou `disabled` selon le cas) ;
  - un échec dataset ne supprime pas les rapports de revue : le job reste `done`, avec
    `dataset_status` `partial` ou `error` et l'erreur masquée.
- **Isolation et persistance** :
  - identifiant de rapport unique par job et par tâche :
    `codereviewer_msg`, `codereviewer_cls`, `codereviewer_ref`, `swebench_diag`,
    `swebench_static` + `_slug_token` ; longueur ≤ 80 caractères ;
  - un dossier de rapport existant n'est jamais écrasé ;
  - verrou partagé `threading.Lock` pour sérialiser les suites de plusieurs PR ;
  - journaux masqués dans `reports/<slug>/eval_logs/<clé>.log` (`msg.log`, `cls.log`, `ref.log`,
    `swe_diagnosis.log`, `swe_resolution.log`) ;
  - entrée manquante = `unavailable` (jamais zéro) ;
  - timeout de sous-processus = `error` (code 124) ; `results.json` est validé après la tâche ;
  - statuts de tâche : `pending`, `running`, `done`, `error`, `unavailable`, `skipped` ;
  - statuts globaux : `disabled`, `pending`, `queued`, `running`, `done`, `partial`, `error`,
    `skipped`, `unavailable`.
- **Réglages** : `DATASET_PIPELINE_ENABLED=true`,
  `DATASET_PIPELINE_LIMIT=5` (30 reproduit les sous-ensembles validés mais allonge fortement
  Semgrep), `DATASET_PIPELINE_SEED=0`, `DATASET_PIPELINE_BOOTSTRAP=300`,
  `DATASET_PIPELINE_TIMEOUT_SECONDS=600`, `DATASET_PIPELINE_AGENTS=technical_debt,security`,
  `DATASET_PIPELINE_CLS_ABLATIONS=true`, `DATASET_EVAL_DIR=workspaces/eval`, et les chemins
  SWE-bench surchargeables.
- **Métriques** : portent sur des sous-ensembles locaux fixes et sont **indépendantes de la PR
  soumise** ; elles ne sont pas attribuées à la PR.
- **Liens UI** : la page du job affiche pour chaque tâche le statut, la durée, le détail et un lien
  « Consulter » vers `/benchmarks/<tâche>/<report_id>` uniquement pour les tâches `done`.

### 2.12 Configuration, dépendances, documentation et tests

- **`config/settings.py`** : configuration centralisée Pydantic Settings avec tous les champs LLM,
  analyse, Git, fichiers, logs et pipeline datasets.
- **`.env.example`** : variables documentées, sans aucune valeur réelle ; **`.env`** reste exclu par
  `.gitignore`.
- **`pyproject.toml`** : configuration Ruff avec exclusion de `.venv-swebench`.
- **`requirements.txt`** : dépendances runtime et tests, dont Flask, pyarrow, google-genai,
  langgraph, parseurs Tree-sitter, pytest, ruff.
- **Documentation** : `README.md`, `docs/ARCHITECTURE.md`, `docs/ETAT_ACTUEL_PROJET.md`,
  `docs/VALIDATION_REPORT.md`, `docs/RECETTE_COMPLETE.md`, `docs/IMPLEMENTATION_LOG.md`,
  `docs/AMELIORATIONS.md`, `docs/EVALUATION_CODEREVIEWER.md`, `docs/EVALUATION_SWEBENCH.md`.
- **Tests** : 503 tests passés, dont 47 tests UI (23 historiques + 12 benchmarks + 12 pipeline), des
  tests d'intégration Semgrep réels, des tests de sécurité des sous-processus, de rédaction, de
  datasets et d'indépendance des modules.

---

## 3. Fonctionnement détaillé et résultats attendus par partie

| Partie du système | Entrées | Traitement | Résultat attendu | Résultat réel observé |
|---|---|---|---|---|
| Appariement BASE/HEAD (`src/core/matching.py`) | Constats BASE et HEAD avec statut, groupe, ligne, empreinte | Appariement un-pour-un exact puis par groupe et ordre de lignes | Statuts cohérents : `NEW`, `MODIFIED`, `EXISTING`, `FIXED` ; pas de faux NEW/FIXED dus au numéro de ligne | Couvert par les tests dédiés ; utilisé dans les revues réelles et les rapports |
| Moteur de langages (`src/language_engine/`) | Fichiers sources, extensions | Détection du langage, parsing Tree-sitter, extraction des fonctions/imports | Langages supportés analysés ; fichiers non supportés listés explicitement | 11 langages pris en charge ; les fichiers `.yml`/`.ui`/`.gitignore` sont signalés non analysés dans les revues réelles |
| Analyse Dépendances | Fichiers BASE/HEAD alignés ou non, règles de couches | Graphes NetworkX, imports internes/externes, cycles, composantes, impact | Graphes, cycles et régressions architecturales ; aucun problème inventé | Testée sur de nombreuses PR ; sur `algodelinux/Cubic#1`, 46 fichiers analysés, 0 constat de dépendance |
| Analyse Dette technique | Fichiers BASE/HEAD alignés | Complexité, taille, duplication, comparaison BASE/HEAD | Constats localisés avec gravité, statut et empreinte | Sur `algodelinux/Cubic#1` : 133 constats (5 NEW, 5 MODIFIED, 123 EXISTING) ; 13 fichiers analysés |
| Analyse Sécurité | Fichiers BASE/HEAD, règles Semgrep locales ou packs | Semgrep filtré, corrélation BASE/HEAD, escalade des secrets | Vulnérabilités localisées, statuts BASE/HEAD, aucune fuite de secrets | Contrôle local : 13 règles, 12 extraits vulnérables détectés, `clean.py` propre ; `Cubic#1` : 7 FIXED HIGH + 3 EXISTING MEDIUM |
| Agents LLM | Constats déterministes, extraits de code bornés | Explication, recommandations, schémas validés, budget LLM | Explications sans suppression de constat ; dégradation propre si LLM indisponible | 3 appels LLM sur la revue réelle `Cubic#1` ; 0 agent dégradé ; mode `--no-llm` sans appel LLM |
| Synthétiseur | Résultats des agents et faits calculés | Corrélation, décision, risque, couverture, recalage et planchers | Décision cohérente et jamais inférieure aux règles de sécurité ; repli déterministe | `Cubic#1` : `changes_required` / `high`, 17 constats corrélés (5 NEW, 5 MODIFIED, 7 FIXED) ; repli déterministe testé |
| Workflow et budget | PR, settings, budget maximal | Orchestration LangGraph, réservation, sauvegarde progressive | 4 rapports + review ; erreurs isolées ; budget respecté | Suite de tests workflow/résilience/budget passée ; 4 rapports générés sur les revues réelles |
| CLI et contrôles | URL PR, options CLI | Revue complète, contrôle des rapports, affichage | Rapports valides et contrôles hors ligne/LLM sans exception | `check_review_report.py` vérifié sur PR réelles avec 0 échec |
| Interface Flask de revue | Formulaire PR/workspace/budget/`run_datasets` | Validation, job en arrière-plan, persistance, téléchargement contrôlé | Job suivi, rapports consultables/téléchargeables, erreurs masquées, sécurité des chemins | Tests UI 23 historiques + 12 pipeline ; revue `Cubic#1` persistée avec `job.json` et 4 rapports |
| Préparation CodeReviewer | Archives ZIP locales | Lecture en flux, sélection reproductible, normalisation | Sous-ensembles JSONL sans modification des archives | 30 et 200 enregistrements par tâche ; archives intactes |
| CodeReviewer MSG | Sous-échantillon MSG, constats d'agents | Appariement configurable, diagnostics par association, métriques | Rappel/précision bornée, diagnostics par agent, associations motivées | 30 : 0 apparié, 1 réf. adressable, 3 rejets motivés ; 200 : 0 apparié, 16 adressables, 73 rejets motivés |
| CodeReviewer CLS | Sous-échantillon CLS avec labels réels | Prédiction par seuil, matrice, métriques, ablations, bootstrap, sous-groupes | F1/MCC, IC, baselines, ablations réelles, exclusions explicites | 30 : F1 0,500, MCC 0,218 ; 200 : F1 0,229, MCC −0,071 ; ablations exécutées |
| CodeReviewer REF | Sous-échantillon REF, mode déterministe ou LLM | `CodeRefinementEngine`, contrôle syntaxique, comparaison séparée | Statuts honnêtes, syntaxe contrôlée, tests fonctionnels non revendiqués | Déterministe : 30/30 et 200/200 `no_change`, syntaxe 93,3 % et 94,0 % ; LLM borné 3 : 1 `ok`, 1 `no_change`, 1 `invalid_edit` |
| SWE-bench diagnostic | 5 instances Parquet, dépôts clonés | Agents sur scénarios reverse/forward | Taux de détection, fausses alarmes, localisation ; pas de conclusion de résolution | 5 évaluées, 0 échec, reverse 0,0, forward 0,2, Youden J −0,2 |
| SWE-bench génération | 5 instances, modèle LLM borné | `PatchGenerator`, fichiers autorisés, diff | Patchs générés ou erreurs expliquées | 4 patchs générés / 5, 1 `llm_error` (prompt 12 411 > 12 000), 4 appels LLM |
| SWE-bench validation statique | Patchs persistés, patch de référence, rapport harness | Application worktree, syntaxe, périmètre, tests non touchés, états | Application/syntaxe/états calculés sans confirmer la résolution | 4 applicables, 4 syntaxe valide, 2 dans le périmètre, 0 test touché, 0 chemin non sûr, 1 `resolved_confirmed`, 4 `resolution_not_confirmed` |
| SWE-bench harness officiel | Prédictions, `swebench 5.0.2`, Docker | Tests cibles dans Docker via wrapper Windows | Résolution confirmée uniquement par le harness | 5 soumis, 4 jugés, **1 résolu** (`pallets__flask-4169`), 3 non résolus, 1 patch vide, 0 erreur |
| Tableau de bord `/benchmarks` | `results.json` persistés autorisés | Lecture seule, validation d'identifiant, rendu | Valeurs persistées, états d'erreur/vide/partiel, aucun recalcul | Routes `/benchmarks`, `/cls`, `/msg`, `/ref`, `/swebench/...`, `/instance/...` testées et rendues |
| Pipeline automatique post-revue | Job de revue, `run_datasets`, sous-ensembles locaux | Cinq sous-processus séquentiels, verrou, persistance, logs masqués | Cinq tâches `done` ou statut partiel/erreur isolé, liens vers `/benchmarks` | Smoke réel 5 échantillons : 5 tâches `done` en 686,41 s, 5 rapports valides, 5 pages en 200 |
| Tests, lint, sécurité | Code source, tests, `.env` | Pytest, Ruff, compileall, scan de secrets | Suite verte, lint propre, aucun secret dans les livrables | 503 passed, Ruff OK, compileall OK, 444 fichiers scannés / 0 secret |

---

## 4. Contenu détaillé des rapports générés

### 4.1 Arborescence générale

```
reports/
├── <slug_de_revue>/
│   ├── job.json                         # état du job Flask (revue + datasets)
│   ├── dependency_<slug>.json           # rapport agent Dépendances
│   ├── debt_<slug>.json                 # rapport agent Dette technique
│   ├── security_<slug>.json             # rapport agent Sécurité
│   ├── synthesis_<slug>.json            # synthèse finale
│   ├── review_<slug>.json               # récapitulatif consolidé de la revue
│   └── eval_logs/                       # journaux masqués du pipeline datasets
│       └── <msg|cls|ref|swe_diagnosis|swe_resolution>.log
├── eval/
│   ├── codereviewer_msg_<slug>_<token>/
│   │   ├── results.json
│   │   ├── summary.md
│   │   └── matches.csv
│   ├── codereviewer_cls_<slug>_<token>/
│   │   ├── results.json
│   │   ├── summary.md
│   │   └── matches.csv
│   ├── codereviewer_ref_<slug>_<token>/
│   │   ├── results.json
│   │   ├── summary.md
│   │   └── matches.csv
│   ├── swebench_diag_<slug>_<token>/
│   │   └── results.json
│   ├── swebench_static_<slug>_<token>/
│   │   └── results.json
│   ├── codereviewer_msg/                # rapports historiques/validés
│   ├── codereviewer_cls/
│   ├── codereviewer_ref/
│   ├── swebench_diagnosis/
│   ├── swebench_resolution/
│   ├── swebench_static/
│   └── swebench_resolution_harness/harness/...json   # rapport officiel du harness
└── real/, real_pr/                      # revues réelles et contrôles hors ligne/LLM
```

Les métriques du pipeline automatique sont écrites dans `reports/eval/<report_id>/` et restent des
évaluations sur les sous-ensembles locaux de référence ; elles ne sont pas liées à la PR soumise.

### 4.2 `review_<slug>.json` — récapitulatif de revue

Champs observés dans les rapports réels :

- `review_id`, `pr_url`, `generated_at` : identifiant, URL et horodatage de la revue ;
- `status` : état global de la revue (`completed`, etc.) ;
- `decision` : décision finale (`acceptable`, `changes_required`, `human_review_required`) ;
- `risk_level` : niveau de risque (`low`, `medium`, `high`) ;
- `agents_executed` : agents exécutés ;
- `degraded_agents`, `agent_errors`, `errors`, `budget_unfunded_agents` : dégradations, erreurs et
  agents non financés par le budget ;
- `budget_plan` : `required_by_agent`, `available`, `funded`, `unfunded`, `reserved`, `priority` ;
- `llm_calls` : nombre total d'appels LLM effectués ;
- `report_paths` : chemins vers `dependency`, `debt`, `security`, `synthesis` ;
- `coverage` : liste par agent avec `agent`, `status`, `findings_count`, `files_analyzed`,
  `limitations` ;
- `limitations` : limites globales de la revue ;
- `repository`, `base_commit`, `head_commit`, `duration_seconds`, `source_files`,
  `changed_files_count`, `skipped_inputs` : métadonnées de dépôt, commit, durée et couverture.

### 4.3 `security_<slug>.json` — rapport de l'agent Sécurité

Enveloppe commune à tous les rapports d'agent :

- `pull_request`, `repository`, `base_commit`, `head_commit` ;
- `changed_files_count`, `source_files_base`, `source_files_head` ;
- `files_by_language`, `unsupported_files`, `oversized_files`, `binary_files`,
  `extraction_errors`, `renamed_files` ;
- `degraded_agents`, `agent_errors`, `llm_calls`.

Champs propres à la Sécurité :

- `findings` : liste des constats ; chaque constat contient typiquement
  `id`, `agent`, `language`, `file`, `line`, `end_line`, `category`, `severity`, `title`,
  `description`, `evidence`, `tool`, `status` (`NEW`, `MODIFIED`, `EXISTING`, `FIXED`),
  `base_state`, `head_state`, `recommendation`, `confidence`, `explanation`, `fingerprint` ;
- `files_analyzed`, `languages_analyzed`, `unsupported_languages` ;
- `parse_errors`, `analysis_errors` ;
- `rules_executed` : règles Semgrep réellement exécutées ;
- `summary` : synthèse déterministe et, le cas échéant, commentaire LLM sur les constats transmis.

Ce rapport ne prouve pas l'absence de vulnérabilité : il reflète les règles exécutées et la
couverture réelle.

### 4.4 `debt_<slug>.json` — rapport de l'agent Dette technique

Même enveloppe commune, avec en plus :

- `findings` : constats de dette (`complexity`, `size`, `duplication`, etc.) avec `id`, `file`,
  `line`, `end_line`, `severity`, `status`, `title`, `description`, `evidence`, `fingerprint`,
  `recommendation`, `explanation` ;
- `files_analyzed`, `languages_analyzed`, `unsupported_languages` ;
- `parse_errors`, `warnings` ;
- `summary`.

### 4.5 `dependency_<slug>.json` — rapport de l'agent Dépendances

Même enveloppe commune, avec un objet `result` :

- `agent` : identifiant de l'agent (`dependency_analyst`) ;
- `findings` : régressions architecturales, cycles, rupture de règles de couches, etc. ;
- `base_stats`, `head_stats` : nombres de fichiers, arêtes, modules externes, cycles ;
- `impact` : `changed_files`, `direct_dependents`, `transitive_dependents` ;
- `new_external_modules` ;
- `structural_changes` : `added_files`, `removed_files`, `added_edges`, `removed_edges` ;
- `unsupported_languages`, `skipped_files`, `warnings` ;
- `summary` ;
- `tool_versions`, `analyzed_at`.

Sur une PR sans dépendance affectée, le rapport contient explicitement 0 régression et aucun appel
LLM inutile (exemple observé sur `cmolloja01/python_scripts#1`).

### 4.6 `synthesis_<slug>.json` — synthèse finale

Même enveloppe commune, avec un objet `result` :

- `decision` : `acceptable`, `changes_required` ou `human_review_required` ;
- `risk_level` : `low`, `medium` ou `high` ;
- `executive_summary` : synthèse lisible ;
- `key_risks`, `strengths` ;
- `correlated_findings` : constats corrélés avec `agents`, `title`, `description`, `files`,
  `severity`, `status`, `evidence`, `impact`, `recommendation`, `finding_ids` ;
- `recommendations` ;
- `agent_coverage` : couverture et limites par agent ;
- `limitations` ;
- compteurs : `total_findings`, `new_findings`, `modified_findings`, `existing_findings`,
  `fixed_findings`.

Le synthétiseur ne peut pas supprimer un constat source ; la gravité et le statut sont recalés sur
les rapports des agents, et la décision/le risque respectent les planchers déterministes.

### 4.7 `job.json` — état persistant d'un job Flask

Champs actuels (un job ancien peut ne pas contenir les champs du pipeline, qui sont alors normalisés
avec des valeurs par défaut) :

- identité et exécution : `id`, `status` (`queued`, `running`, `done`, `error`), `created_at`,
  `started_at`, `finished_at`, `pr_url`, `workspace_name`, `no_llm`, `max_llm_calls`, `slug` ;
- résultat : `error`, `report_paths`, `degraded_agents`, `llm_calls`, `progress` ;
- revue interrompue : `interrupted=true` ajouté au rechargement si le processus s'est arrêté en
  cours de route ;
- pipeline datasets : `run_datasets`, `dataset_status`, `dataset_tasks`, `dataset_error`,
  `pipeline_stage` ;
- chaque entrée de `dataset_tasks` contient : `key`, `task`, `label`, `status`, `report_id`,
  `reason`, `note`, `duration_seconds`.

Exemple réel : `reports/algodelinux_cubic_1/job.json` contient un job `done`, `llm_calls=3`,
`degraded_agents=[]`, les chemins des quatre rapports et `progress=100`.

### 4.8 `reports/<slug>/eval_logs/*.log`

Journaux stdout/stderr de chaque sous-processus du pipeline datasets :

- `msg.log`, `cls.log`, `ref.log`, `swe_diagnosis.log`, `swe_resolution.log` ;
- contenu masqué par `mask_secrets` avant écriture ;
- en cas d'échec, la raison est également masquée et tronquée dans `job.json` et l'interface.

### 4.9 Rapport CodeReviewer MSG (`results.json`, `summary.md`, `matches.csv`)

Clés principales de `results.json` :

- `meta` : benchmark (`CodeReviewer-MSG`), tâche, date, graine, agents évalués, gravité minimale,
  durée, configuration d'appariement (`match_config`), seuils déclarés avant évaluation, stratégie
  d'appariement, scorer de similarité (`TfidfScorer` par défaut), définitions, compteurs, métadonnées
  des intervalles de confiance ; en cas de rejeu, `replayed_from_results` et `replay_note` ;
- `comment_level` : métriques au niveau commentaire :
  - `n_samples`, `n_reference_comments`, `n_predicted_findings`, `n_matched_pairs` ;
  - `overall` (précision, rappel, F1, TP/FP/FN) ;
  - `recall_all_references`, `recall_addressable_references` ;
  - `n_addressable_references`, `n_non_addressable_references`,
    `n_addressable_matched_references` ;
  - `n_matched_findings`, `precision_lower_bound` ;
  - `false_positives`, `false_negatives`, `addressable_false_negatives` ;
  - `n_unmatched_references`, `n_unmatched_findings` ;
  - `per_category`, `candidate_pairs`, `rejected_pairs`, `ambiguous_pairs`,
    `association_records` ;
- `comment_level_by_agent` : mêmes informations pour `technical_debt` et `security`, avec
  diagnostics d'appariement par agent ; un agent sans constat peut avoir `precision=null` sans être
  inventé ;
- `matching_diagnostics` : `global`, `by_agent`, `definitions`, avec compteurs de raisons
  (`category_mismatch`, `location_mismatch`, `similarity_too_low`,
  `similarity_too_low_for_unknown_category`, etc.), critères non satisfaits et décisions finales ;
- `quality_estimation` : estimation de qualité produite par le workflow ;
- `confidence_intervals` : intervalles bootstrap des métriques ;
- `limitations` : limites explicites (pas de chemin/ligne exacts, vérité partielle, couverture
  statique limitée, similarité lexicale, agent Dépendances non évalué, reconstruction approximative,
  aucun LLM dans l'évaluation) ;
- `samples` : détail par échantillon (commentaires de référence, constats, décisions et preuves) ;
- `plain_language` : résumé lisible (`result`, `meaning`, `population_evaluated`,
  `cases_excluded`, `interpretation`, `limitation`, `examples`).

`summary.md` reprend les compteurs et métriques en Markdown lisible. `matches.csv` contient une
ligne par association candidate avec notamment : `sample_id`, `finding_id`, `reference_index`,
`file_ok`, `line_overlap_ok`, `category_ok`, `technical_relevance_ok`, `competent_agent_ok`,
`semantic_similarity`, `score`, `matched`, `reason`, `reference_id`, `reference_message`,
`final_decision`, `ambiguous`, `satisfied_criteria`, `unsatisfied_criteria`, `evidence`,
`justification`.

### 4.10 Rapport CodeReviewer CLS (`results.json`, `summary.md`, `matches.csv`)

Clés principales :

- `meta` : benchmark, tâche, date, graine, seuil de gravité (`MEDIUM`), agents évalués, statuts
  actifs (`MODIFIED`, `NEW`), compteurs (chargés, évalués, exclus, erreurs d'agent, labels
  manquants), définitions complètes de la classe positive/négative et de la prédiction,
  métadonnées bootstrap ;
- `metrics` : `n_samples`, `confusion` (TP/FP/FN/TN), `accuracy`, `precision`, `recall`, `f1`,
  `mcc`, `balanced_accuracy`, `prevalence`, `flag_rate`, `per_class`, `support`,
  `baseline_always_flag`, `baselines` (`always_positive`, `always_negative`, `majority_class`) ;
- `quality_estimation` : mêmes métriques dans leur objet dédié ;
- `per_class`, `support`, `baselines` ;
- `subgroups` : `language`, `project`, `reconstruction` avec effectifs, matrice et métriques par
  groupe ; les groupes trop petits ou à dénominateur nul sont laissés indicatifs/`null` ;
- `confidence_intervals` : bornes basses/hautes par métrique ;
- `ablations` : `executed`, `method`, `conditions`, `results` avec deux conditions :
  - `technical_debt` retiré, agent `security` seul : 0 TP, F1 `null` ;
  - `security` retiré, agent `technical_debt` seul : TP 6 / FP 3 / FN 9 / TN 12, F1 0,500 ;
- `excluded_for_agent_errors` ;
- `limitations` : la classe positive signifie « commentaire humain présent », pas « bug » ;
  prédiction dépendante du seuil et des analyseurs ; exclusions explicites ; IC bootstrap larges
  sur petit échantillon ; pas de comparaison directe à un humain ou à un modèle génératif ;
- `samples` : par échantillon (`sample_id`, `evaluated`, `label`, `flagged`, `n_findings`,
  `max_severity`, `language`, `project`, `approximate_reconstruction`) ;
- `plain_language` : résumé lisible avec résultat, sens, population, interprétation, limites,
  exemples.

### 4.11 Rapport CodeReviewer REF (`results.json`, `summary.md`, `matches.csv`)

Clés principales :

- `meta` : benchmark, tâche, date, graine, `mode` (`deterministic` ou `llm`), `edits_provider`,
  `llm_available`, séparation génération/évaluation
  (`generation_allowed_fields`, `evaluation_only_fields`,
  `reference_target_passed_to_engine=false`), compteurs, définitions ;
- `metrics` : `attempted`, `valid_refinements`, `valid_refinement_rate`, `no_change_rate`,
  `syntax_valid_rate`, `llm_error_rate`, `budget_exhausted_rate`, `parse_error_rate`,
  `invalid_edit_rate`, `syntax_error_rate`, `engine_error_rate`,
  `functional_tests_executed`, `functional_test_availability`,
  `functional_test_success_rate` ;
- `evaluation_dimensions` : trois dimensions séparées :
  - `syntactic_validity` : contrôlés, valides, taux, note ;
  - `reference_similarity` : disponibilité, échantillons avec référence, comparables, exacts,
    similarité moyenne, recouvrement des lignes modifiées ;
  - `functional_tests` : `available=false`, `executed=0`, `passed=0`, `failed=0`,
    `success_rate=null` ;
- `limitations` : un raffinement syntaxiquement valide n'est pas une correction fonctionnelle ;
  aucun test fonctionnel exécuté ; en mode déterministe sans éditions, `no_change` est attendu ;
- `samples` : statut, validité, syntaxe, appels LLM, fichiers modifiés, erreurs, disponibilité de la
  cible, correspondance exacte, similarité ;
- `plain_language` : résumé lisible.

### 4.12 Rapport SWE-bench diagnostic (`reports/eval/.../results.json`)

Clés principales :

- `meta` : benchmark, date, graine, configuration (`min_severity`, `line_tolerance`, `agents`),
  compteurs (`instances_requested`, `instances_evaluated`, `instances_failed`,
  `instances_all_agents_failed`) ;
- `metrics` : `reverse_flag_rate` (capacité à signaler le code avant correctif comme problématique),
  `forward_false_alarm_rate` (fausses alarmes sur le code corrigé), `discrimination_youden_j`,
  `reverse_localization_rate`, `reverse_patch_file_hit_rate`, baseline toujours-alerter ;
- `confidence_intervals` : bornes bootstrap pour les taux principaux ;
- `limitations` : les agents statiques couvrent une partie seulement des bugs sémantiques
  SWE-bench ; un faible taux d'alerte est attendu et ne doit pas être masqué ;
- `instances` : par instance, `instance_id`, `repo`, `patch_files`, `n_source_files` et scénarios
  `reverse` et `forward` avec `flagged`, `localized`, `touches_patch_file`,
  `n_active_findings`, `flagged_by`, `agent_errors`, `agents_enabled`, `findings`.

Ce rapport est un diagnostic de couverture des agents ; il ne confirme aucune résolution.

### 4.13 Rapport SWE-bench résolution (`results.json` et `predictions.jsonl`)

`results.json` :

- `meta` : benchmark, date, modèle, liste d'instances, chemin des prédictions ;
- `generation` : `n_instances`, `status_counts` (`ok`, `llm_error`), `valid_patch_rate`,
  `llm_calls`, `details` par instance (`instance_id`, `status`, `errors`, `files_considered`,
  `patch_lines`) ;
- `resolution` : état de l'évaluation officielle (`not_evaluated`, raison, commande conseillée) ;
- `limitations` : un patch valide ou applicable n'est pas un patch résolvant le bug ; seul le
  harness officiel peut trancher.

`predictions.jsonl` : une ligne JSON par instance avec `instance_id`, `model_name_or_path`,
`model_patch` (diff unifié ou patch vide) ; c'est le format consommé par le harness officiel et la
validation statique.

### 4.14 Rapport SWE-bench validation statique (`results.json`)

Clés principales :

- `meta` : benchmark, date, dataset, chemin des prédictions, modèle, état du harness
  (`status`, `report_path`, `confirmed_resolutions`, `harness_judged`), séparation
  génération/évaluation, dimensions d'évaluation, prérequis du harness ;
- `counts` : instances chargées/préparées, patchs de référence, prédictions soumises, patchs
  générés/vides/applicables/syntaxe valide/non vérifiés, périmètre de référence, tests touchés,
  chemins non sûrs, comparables, mêmes fichiers que la référence, validés par le harness,
  résolutions confirmées, non évaluées par le harness ;
- `rates` : `generation_rate`, `applies_cleanly_rate_among_generated`,
  `syntax_valid_rate_among_generated`, `same_files_rate_among_generated` ;
- `validation` : 12 états (`patch_generated`, `patch_empty`, `patch_applicable`,
  `patch_not_applicable`, `syntax_valid`, `syntax_invalid`, `tests_executed`, `tests_passed`,
  `tests_failed`, `resolved_confirmed`, `resolution_not_confirmed`, `validation_unavailable`),
  définitions, compteurs, dénominateurs et taux distincts ;
- `limitations` : aucun test du dépôt exécuté par cette voie statique ; seule la syntaxe des
  fichiers Python modifiés est contrôlée ; échantillon de 5 instances non extrapolable ;
- `instances` : pour chaque instance, `instance_id`, `repo`, `base_commit`, `generation_status`,
  `generation_errors`, `prediction_submitted`, `patch_generated`, `reference_patch_available`,
  `reference_files`, `prepared`, `touched_files`, `unsafe_paths`, `touches_tests`,
  `within_reference_scope`, `applies_cleanly`, `application_error`, `syntax_valid`,
  `syntax_checked_files`, `syntax_error_files`, `comparable_to_reference`,
  `same_files_as_reference`, `file_overlap_jaccard`, `line_similarity`, `exact_patch_match`,
  `harness_validated`, `resolution_status`, `official_validation`, `confirmed_resolution`,
  `validation_states`, `errors`.

### 4.15 Rapport officiel du harness SWE-bench

Fichier notamment :
`reports/eval/swebench_resolution_harness/harness/agents-patchgen-gemini-3.5-flash-lite.agents-pred-wrapper2-20261225.json`

Champs observés :

- `total_instances`, `submitted_instances`, `completed_instances`, `resolved_instances`,
  `unresolved_instances`, `infra_failure_instances`, `ambiguous_failure_instances`,
  `empty_patch_instances`, `error_instances` ;
- listes d'identifiants : `submitted_ids`, `completed_ids`, `resolved_ids`, `unresolved_ids`,
  `empty_patch_ids`, `infra_failure_ids`, `ambiguous_failure_ids`, `error_ids` ;
- `failure_reasons`, `schema_version`, `unstopped_instances`, `unstopped_containers`,
  `unremoved_images`.

C'est ce rapport qui permet à la validation statique de distinguer une résolution réellement
confirmée (`resolved_confirmed`) d'un simple patch valide.

---

## 5. Résultats réels observés

### 5.1 Contrôles globaux

| Contrôle | Commande / preuve | Résultat réel |
|---|---|---|
| Tests complets | `PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe -m pytest -q` | **503 passed in 557.57s (0:09:17)**, 0 échec, 0 skip ; exécution réalisée en parallèle du smoke Semgrep, d'où un temps plus long |
| Tests ciblés pipeline / indépendance / MSG | tests ciblés | 17 tests passés pour le pipeline, l'indépendance des modules et la non-régression MSG |
| Lint | `python -m ruff check .` | `All checks passed!` |
| Compilation | `python -m compileall -q src scripts tests config` | OK, code 0 |
| Imports clés | import de 11 modules clés | OK |
| Sécurité locale | `python scripts/check_security_setup.py --config config/semgrep/local_rules.yaml --strict` | 13 règles, 12 extraits vulnérables détectés, `clean.py` propre |
| Scan de secrets | valeurs sensibles `.env` recherchées dans `docs/`, `reports/`, `src/`, `tests/`, `scripts/` hors `__pycache__` | 444 fichiers, **0 occurrence** |

### 5.2 Revues sur PR réelles

Six PR publiques ont été revues en mode hors ligne (`--no-llm`) et trois en mode LLM borné :

| PR | Constats principaux | Contrôle hors ligne |
|---|---|---|
| `ashishsinghbora/Void#15` | FIXED HIGH `subprocess shell true` ; dette NEW/MODIFIED/EXISTING | 12/0/0 |
| `PDasilva22/warden-template#1` | FIXED HIGH `eval usage` ; 3 NEW debt | 12/0/0 |
| `project-lambda-zero/audit-mcp#2` | FIXED HIGH `eval usage` ; NEW complexité ; MODIFIED classe ; 3 EXISTING | 11/0/0 |
| `jberteaud/pinky#6` | MODIFIED HIGH cycle de dépendances étendu de 2 à 5 fichiers | 12/0/0 |
| `TNO/Renaissance.Py#141` | EXISTING LOW cycle préexistant ; UNKNOWN LOW impact ; limite `TYPE_CHECKING` | 11/0/0 |
| `algodelinux/Cubic#1` | 7 FIXED HIGH (6 `os.system`, 1 `pickle.loads`) + 3 EXISTING MEDIUM MD5 ; dette 5 NEW / 5 MODIFIED / 123 EXISTING | 12/0/0 |

Revues LLM bornées :

- `warden-template#1` : 3 appels LLM, 0 agent dégradé, `changes_required` / `high`, check 25/0/0.
- `pinky#6` : 4 appels LLM, 0 agent dégradé, `changes_required` / `high`, check 23/0/0.
- `Cubic#1` : 3 appels LLM, 0 agent dégradé, `changes_required` / `high`, check 25/0/0.

Exemple de job Flask persisté (`reports/algodelinux_cubic_1/`) :

- `job.json` : `status=done`, `llm_calls=3`, `degraded_agents=[]`, `progress=100` ;
- `review_algodelinux_cubic_1.json` : `decision=changes_required`, `risk_level=high`,
  couverture : dépendances 0 constat / 46 fichiers, dette 133 constats / 13 fichiers, sécurité
  10 constats / 16 fichiers ;
- `security` : 7 `FIXED`, 3 `EXISTING` ; `debt` : 5 `MODIFIED`, 5 `NEW`, 123 `EXISTING` ;
- `synthesis` : 17 constats corrélés (5 NEW, 5 MODIFIED, 7 FIXED), les constats `EXISTING` restant
  dans les rapports sources et n'étant pas transmis au LLM par défaut.

### 5.3 CodeReviewer — résultats réels

#### MSG

| Passage | Échantillons | Constats | Appariés | Rejets motivés | Réf. adressables | Rappel global / adressable | Précision borne basse |
|---|---:|---:|---:|---:|---:|---|---:|
| 30 échantillons | 30 | 3 | 0 | 3 (`category_mismatch:1`, `similarity_too_low:1`, `similarity_too_low_for_unknown_category:1`) | 1 | 0,0 / 0,0 | 0,0 |
| 200 échantillons | 200 | 73 | 0 | 73 (`category_mismatch:24`, `location_mismatch:4`, `similarity_too_low:1`, `similarity_too_low_for_unknown_category:44`) | 16 | 0,0 / 0,0 | 0,0 |

Par agent sur 200 : `technical_debt` porte les 73 constats ; `security` n'a aucun constat, sa
précision est donc `null` et non un zéro inventé. Le faible taux d'appariement est expliqué par des
seuils déclarés avant évaluation et des raisons de rejet persistées.

#### CLS

| Passage | Échantillons | TP / FP / FN / TN | Exactitude | Précision | Rappel | F1 | MCC | Baseline toujours-positive F1 |
|---|---:|---|---:|---:|---:|---:|---:|---:|
| 30 | 30 | 6 / 3 / 9 / 12 | 0,600 | 0,667 | 0,400 | 0,500 | 0,218 | 0,667 |
| 200 | 200 | 16 / 20 / 88 / 76 | 0,460 | 0,444 | 0,154 | 0,229 | −0,071 | 0,684 |

Autres résultats réels (30 échantillons) :

- prévalence 0,5 ; taux d'alerte 0,3 ; exactitude équilibrée 0,600 ;
- IC bootstrap F1 [0,200 ; 0,696], MCC [−0,134 ; 0,528] ;
- ablations : sans `technical_debt` → 0 TP, 0 FP, 15 FN, 15 TN, F1 `null` ; sans `security` →
  TP 6 / FP 3 / FN 9 / TN 12, F1 0,500 ;
- sous-groupes : langage `c` (n=2) et autres petits groupes, projets souvent n=1, reconstruction
  approximative n=3 → métriques non significatives et dénominateurs nuls gérés ;
- `codereviewer_cls_200` est d'ancien schéma (pas d'ablations/sous-groupes/définitions
  complètes) et est affiché partiellement sans recalcul.

#### REF

| Passage | Tentés | Valides | `no_change` | Syntaxe valide | Comparaison référence | Tests fonctionnels |
|---|---:|---:|---:|---:|---|---|
| 30 déterministe | 30 | 0 | 30 (100 %) | 28/30 (93,3 %) | 0 exact, 0,0 recouvrement, similarité 0,986 | indisponibles (`available=false`, `executed=0`) |
| 200 déterministe | 200 | 0 | 200 (100 %) | 188/200 (94,0 %) | 0 exact, 0,0 recouvrement, similarité 0,987 | indisponibles |
| 3 LLM borné (ancien schéma) | 3 | 1 (0,333) | 1 (0,333) | 3/3 (100 %) | 0 exact, similarité 0,990 | non exécutés |

Le mode déterministe sans éditions structurées produit `no_change` par conception : ce n'est pas
un échec du harnais et ce n'est pas une résolution de bug.

### 5.4 SWE-bench — résultats réels

Diagnostic des agents (5 instances) :

- 5 demandées, 5 évaluées, 0 échec, 0 défaillance de tous les agents ;
- `reverse_flag_rate=0.0`, `forward_false_alarm_rate=0.2`, `discrimination_youden_j=-0.2` ;
- localisation reverse 0,0 ; patch file hit 0,0 ; baseline toujours-alerter 1,0/1,0 ;
- limites : les agents statiques ne couvrent pas la majorité des bugs sémantiques SWE-bench.

Génération et validation statique :

- 5 instances chargées, préparées, soumises et avec patch de référence ;
- 4 patchs générés (taux 0,8), 1 patch vide, 1 `llm_error` de dépassement de prompt
  (12 411 tokens estimés > limite 12 000) ;
- 4 patchs applicables proprement (1,0 parmi générés), 4 syntaxe valide (1,0), 2 dans le
  périmètre de référence, 0 test touché, 0 chemin non sûr ;
- 4 comparables à la référence, 2 sur les mêmes fichiers (0,5), 4 validés par le harness,
  **1 résolution confirmée**, 4 `resolution_not_confirmed`, 0 `validation_unavailable` ;
- taux de tests passés parmi les jugés : 0,25 ; taux de résolution officielle parmi les soumis :
  0,20.

Harness officiel Docker (`swebench 5.0.2`) :

- 5 soumis, 4 jugés, **1 résolu** (`pallets__flask-4169`), 3 non résolus
  (`psf__requests-1888`, `psf__requests-2466`, `psf__requests-4718`), 1 patch vide
  (`psf__requests-2873`), 0 erreur, 0 échec infra ;
- pour l'instance résolue, `FAIL_TO_PASS` 1/1 et `PASS_TO_PASS` 24/24 ;
- résultat non extrapolable au dataset complet ; il mesure le générateur de patchs + LLM, pas les
  quatre agents de revue.

### 5.5 Pipeline automatique post-revue — smoke réel

Smoke réel du `DatasetSuiteRunner` sur un job synthétique de type PR (`smoke/shop#42`) avec la
limite par défaut de 5 échantillons CodeReviewer, sans appel LLM et sans relance du harness Docker :

| Tâche | Durée | Rapport | Résumé du résultat |
|---|---:|---|---|
| MSG | 126,343 s | `codereviewer_msg_smoke_shop_42_deadbeef` | 5 échantillons, 5 commentaires de référence, 1 constat, 0 apparié, 1 rejet, 0 ambigu ; rappel adressable `None` (dénominateur nul) ; précision borne basse 0,0 |
| CLS + ablations | 254,604 s | `codereviewer_cls_smoke_shop_42_deadbeef` | 5 échantillons ; exactitude 0,2, précision 0,0, rappel 0,0, F1 0,0, MCC −0,6667, exactitude équilibrée 0,1667, prévalence 0,4 ; ablations persistées |
| REF déterministe | 1,576 s | `codereviewer_ref_smoke_shop_42_deadbeef` | 5 tentés, 0 valide, `no_change_rate=1.0`, syntaxe 1,0, tests fonctionnels indisponibles |
| Diagnostic SWE-bench | 293,226 s | `swebench_diag_smoke_shop_42_deadbeef` | 5 évaluées, 0 échec, 0 défaillance agents ; reverse 0,0, forward 0,2, J −0,2 |
| Statique + résolution | 10,449 s | `swebench_static_smoke_shop_42_deadbeef` | 4 patchs générés, 1 vide, 4 applicables, 4 syntaxe valide, 2 périmètre, 0 test touché, 1 résolution confirmée, 1 non évaluée |

Résultat global : `status=done`, erreur `null`, durée **686,41 s (~11 min 26 s)**, progression 55 → 95,
cinq rapports `results.json` valides (21 075 / 50 363 / 10 870 / 6 991 / 13 092 octets), cinq
journaux masqués sans occurrence des valeurs sensibles, cinq pages `/benchmarks` rendues en HTTP 200
par le client de test Flask.

Portée honnête : ce smoke valide le runner réel, les cinq évaluations locales, la persistance et le
rendu des rapports. Le chaînage Flask complet (revue puis datasets, verrou, échec isolé, liens) est
validé par les 12 tests `tests/ui/test_dataset_pipeline.py` avec une revue simulée ; il n'a pas
encore été exécuté de bout en bout avec une revue LLM réelle suivie du pipeline dans un même job.

---

## 6. Limites et éléments non validés

- **CodeReviewer** : sous-ensembles locaux de 30 et 200 échantillons, 3 pour REF LLM ; ce ne sont
  pas les scores du dataset complet. La similarité MSG est lexicale (TF-IDF), pas sémantique ; les
  commentaires de référence sont une vérité partielle ; l'agent Dépendances n'est pas évaluable sur
  un seul fichier ; la reconstruction sans `oldf` est approximative.
- **CLS** : la classe positive signifie « commentaire humain présent », pas « bug » ou
  « vulnérabilité » ; les analyseurs statiques ne couvrent qu'une partie des commentaires ; les IC
  bootstrap sont larges sur petit échantillon ; aucune différence entre scores n'est déclarée
  significative sans analyse dédiée.
- **REF** : aucun test fonctionnel exécuté (`functional_tests.available=false`) ; syntaxe valide et
  similarité à la référence ne sont pas des preuves de correction ; le mode déterministe sans
  éditions donne `no_change` par conception.
- **SWE-bench** : 5 instances seulement ; 1 résolution confirmée n'est pas un score extrapolable ;
  le patch vide est compté dans la population ; la génération mesure le générateur de patchs + LLM,
  pas les quatre agents de revue ; le harness officiel n'est pas relancé automatiquement.
- **Pipeline automatique** : smoke réel sur le runner et le rendu des rapports ; chaînage Flask
  complet testé avec revue simulée, pas encore avec une revue LLM réelle dans le même job ; durée
  mesurée 686,41 s pour 5 échantillons (Semgrep étant le poste principal) ; les métriques sont
  indépendantes de la PR soumise.
- **Revues LLM réelles** : le premier modèle configuré `gemini-3.8-flash` était indisponible
  (504/503) ; le modèle actuel du `.env` est `gemini-3.5-flash-lite` et les revues réelles
  `test_llm_bounded` / `test_llm_configured` passent 19/0/0. Les valeurs du `.env` n'ont jamais été
  affichées ; aucune modification du `.env` n'a été effectuée pour les essais.
- **Interface Flask** : serveur de développement local sans authentification ni file distribuée ;
  ne pas exposer publiquement ; pas de reprise automatique après arrêt brutal (le job est marqué
  `error`/`interrupted=true`). La validation visuelle par capture d'écran n'est pas disponible
  (surface masquée) ; la structure et le contenu sont vérifiés par le navigateur intégré en mode
  accessibilité et par les 47 tests UI.
- **Analyse statique** : les dépendances dynamiques, la sémantique métier et certains langages ne
  sont pas couverts ; `.vue`, `.kt`, etc. restent non analysés ; les imports sous `TYPE_CHECKING`
  sont encore comptés comme des arêtes de dépendance (limite observée sur `Renaissance.Py#141`).
- **Règles locales** : les 13 motifs Semgrep locaux sont un socle heuristique hors ligne, pas les
  packs complets du registre ; l'absence d'alerte ne prouve pas l'absence de vulnérabilité ; des
  faux positifs sont possibles (MD5/SHA-1 selon l'usage, `yaml.load` avec loader sûr).
- **Documents de référence non consommés** : `config/severity_rules.yaml` et
  `config/analyzers.yaml` sont des documents de référence non utilisés directement par le code.
- **Données et Docker** : aucune archive originale CodeReviewer/SWE-bench n'a été modifiée,
  déplacée ou supprimée ; aucun envoi d'archive complète à un LLM ; aucun nettoyage ou suppression
  de conteneur, volume, image ou cache Docker ; aucun `git init`, commit ou push.

---

## 7. Commandes utiles de reproduction et de consultation

### Tests, lint et sécurité locale

```bash
# Suite complète
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe -m pytest -q

# Lint et compilation
.venv/Scripts/python.exe -m ruff check .
.venv/Scripts/python.exe -m compileall -q src scripts tests config

# Contrôle des règles Sécurité locales
.venv/Scripts/python.exe scripts/check_security_setup.py \
    --config config/semgrep/local_rules.yaml --strict
```

### Interface Flask

```bash
.venv/Scripts/python.exe scripts/run_ui.py --host 127.0.0.1 --port 5000
# ou port 5055 selon votre environnement
```

Dans le formulaire :

- case **« Enchaîner automatiquement les évaluations datasets après la revue »** cochée par défaut ;
- après la revue, la page du job affiche `dataset_status`, les cinq tâches, leur durée et le lien
  « Consulter » vers `/benchmarks/<tâche>/<report_id>` pour les tâches terminées.

### Revue CLI

```bash
# Avec LLM borné
.venv/Scripts/python.exe -m scripts.run_full_review \
    --pr https://github.com/OWNER/REPO/pull/123 --max-llm-calls 8 --output reports/reviews

# Sans LLM
.venv/Scripts/python.exe -m scripts.run_full_review \
    --pr https://github.com/OWNER/REPO/pull/123 --no-llm --output reports/offline

# Contrôle et affichage
.venv/Scripts/python.exe scripts/check_review_report.py --dir reports/offline --mode offline
.venv/Scripts/python.exe scripts/show_review.py --dir reports/offline
```

### Évaluations CodeReviewer

```bash
.venv/Scripts/python.exe scripts/prepare_codereviewer_subsets.py \
    --limit 30 --scan 300 --seed 0

.venv/Scripts/python.exe scripts/run_codereviewer_msg_eval.py \
    --data workspaces/eval/codereviewer/msg_test_subset.jsonl \
    --seed 0 --agents technical_debt,security --bootstrap 300 \
    --output reports/eval/codereviewer_msg

.venv/Scripts/python.exe scripts/run_codereviewer_cls_eval.py \
    --data workspaces/eval/codereviewer/cls_test_subset.jsonl \
    --seed 0 --agents technical_debt,security --bootstrap 300 \
    --output reports/eval/codereviewer_cls

.venv/Scripts/python.exe scripts/run_codereviewer_ref_eval.py \
    --data workspaces/eval/codereviewer/ref_test_subset.jsonl \
    --seed 0 --mode deterministic --output reports/eval/codereviewer_ref
```

### SWE-bench

```bash
.venv/Scripts/python.exe scripts/select_swebench_subset.py \
    --dataset datasets/raw/swebench/test-00000-of-00001.parquet \
    --count 5 --seed 0 --output workspaces/eval/swebench/subset.json

.venv/Scripts/python.exe scripts/run_swebench_diagnosis.py \
    --dataset workspaces/eval/swebench/subset.json \
    --repos-dir workspaces/eval/swebench/repos \
    --output reports/eval/swebench_diagnosis

.venv/Scripts/python.exe scripts/run_swebench_resolution.py \
    --dataset workspaces/eval/swebench/subset.json \
    --repos-dir workspaces/eval/swebench/repos --max-llm-calls 10 \
    --output reports/eval/swebench_resolution

.venv/Scripts/python.exe scripts/run_swebench_static_eval.py \
    --dataset workspaces/eval/swebench/subset.json \
    --predictions reports/eval/swebench_resolution/predictions.jsonl \
    --generation-results reports/eval/swebench_resolution/results.json \
    --repos-dir workspaces/eval/swebench/repos \
    --harness-report reports/eval/swebench_resolution_harness/harness/agents-patchgen-gemini-3.5-flash-lite.agents-pred-wrapper2-20261225.json \
    --output reports/eval/swebench_static
```

### Variables principales du pipeline

```text
DATASET_PIPELINE_ENABLED=true
DATASET_PIPELINE_LIMIT=5
DATASET_PIPELINE_SEED=0
DATASET_PIPELINE_BOOTSTRAP=300
DATASET_PIPELINE_TIMEOUT_SECONDS=600
DATASET_PIPELINE_AGENTS=technical_debt,security
DATASET_PIPELINE_CLS_ABLATIONS=true
DATASET_EVAL_DIR=workspaces/eval
```

`DATASET_PIPELINE_LIMIT=30` reproduit les sous-ensembles CodeReviewer validés, mais augmente
fortement la durée à cause de Semgrep sur Windows.

---

## 8. Carte des fichiers ajoutés ou modifiés

### 8.1 Noyau, analyse et agents

- `src/core/matching.py`, `src/core/redaction.py`, `src/core/schemas.py`, `src/core/models.py` ;
- `src/services/file_alignment.py`, `src/services/github_service.py`, `src/services/llm_service.py` ;
- `src/language_engine/**` ;
- `src/analyzers/dependency/**`, `src/analyzers/quality/**`, `src/analyzers/security/**` ;
- `config/semgrep/local_rules.yaml`, `config/settings.py` ;
- `src/agents/{dependency_agent,technical_debt_agent,security_agent,synthesizer_agent}/**` ;
- `src/orchestration/workflow.py`, `src/orchestration/state.py`.

### 8.2 Évaluations et pipeline

- `src/evaluation/**` ;
- `src/datasets/code_reviewer/**` (`evaluate_msg.py`, `evaluate_cls.py`, `evaluate_ref.py`,
  `refinement.py`, `ref_isolation.py`, `loader.py`, `normalize.py`, etc.) ;
- `src/datasets/swe_bench/**` (`loader.py`, `workspace.py`, `diagnose.py`,
  `patch_generator.py`, `harness.py`, `_harness_entry.py`, `resolution.py`, `offline_eval.py`,
  `spaces.py`, `states.py`) ;
- `src/pipeline/dataset_suite.py`, `src/pipeline/__init__.py` ;
- scripts d'évaluation et de préparation dans `scripts/`.

### 8.3 Interface Flask et rapports

- `src/ui/app.py`, `src/ui/jobs.py`, `src/ui/benchmarks.py` ;
- `src/ui/templates/**`, `src/ui/static/style.css` ;
- `scripts/run_ui.py` ;
- rapports locaux sous `reports/` et sous-ensembles sous `workspaces/eval/` (artefacts non
  versionnés).

### 8.4 Tests et documentation

- `tests/core/`, `tests/analyzers/`, `tests/agents/`, `tests/services/`, `tests/integration/`,
  `tests/language_engine/`, `tests/datasets/`, `tests/ui/` ;
- `tests/ui/test_dataset_pipeline.py` (12 tests), `tests/ui/test_benchmarks.py` (12 tests),
  `tests/ui/test_app.py` (23 tests), `tests/test_module_independence.py` ;
- `README.md`, `docs/ARCHITECTURE.md`, `docs/ETAT_ACTUEL_PROJET.md`,
  `docs/VALIDATION_REPORT.md`, `docs/RECETTE_COMPLETE.md`, `docs/IMPLEMENTATION_LOG.md`,
  `docs/AMELIORATIONS.md`, `docs/EVALUATION_CODEREVIEWER.md`, `docs/EVALUATION_SWEBENCH.md`.

### 8.5 Éléments volontairement inchangés

- prompts des agents Dépendances, Dette et Sécurité ;
- `src/analyzers/dependency/**` et `src/language_engine/**` dans leur logique de base ;
- archives locales des datasets ;
- configurations et ressources Docker existantes ;
- `.env` (aucune valeur réelle modifiée ou affichée).

---

**Conclusion :** le projet couvre maintenant la chaîne complète allant de la revue d'une PR réelle
jusqu'aux rapports d'évaluation CodeReviewer/SWE-bench, avec un enchaînement automatique optionnel
côté Flask, une persistance traçable, un tableau de bord en lecture seule et des limites
scientifiques explicitement documentées. Les résultats présentés sont locaux aux sous-ensembles
testés et ne doivent pas être extrapolés aux datasets complets.
