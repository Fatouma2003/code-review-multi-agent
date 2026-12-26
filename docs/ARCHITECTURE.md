# Architecture finale

```
PR GitHub ──► prepare_pr ──► dependency (prepare→interpret) ──► debt (prepare→interpret)
              │                                   │                        │
              │  base_files / head_files          │                        │
              │  base_files_aligned (renommages)  ▼                        ▼
              │  fichiers non analysés      security (prepare→interpret) ──► synthesis ──► save_reports
              ▼
          check_global_budget (réservation des appels LLM)
```

Le graphe LangGraph est inchangé (mêmes nœuds, même ordre). Chaque `interpret_*` sauvegarde son rapport
immédiatement et dégrade proprement si le LLM échoue ou si le budget est insuffisant. Un filtre de
masquage (`src/core/redaction.py`) protège journaux, messages d'erreur et rapports persistés.

## Interface locale Flask

```
navigateur ──POST /reviews──► validation locale (URL GitHub, workspace, budget)
                                  │
                                  ▼
                         JobRegistry.submit ──► thread daemon (run_full_review)
                                  │                    │  revue ──► rapports persistés
                                  │                    │  si run_datasets ──► DatasetSuiteRunner
                                  │                    │       (sous-processus séquentiels,
                                  │                    │        verrou partagé entre jobs)
                                  │                    ▼
                  reports/{slug}/job.json ◄── statut/tâches datasets + eval_logs masqués
                  reports/eval/<report_id>/results.json ◄── rapports par job
                                  │
                 GET /reviews/<id> · /reviews/<id>/report · /reviews/<id>/download/<name>
                 GET /benchmarks/<task>/<report_id> (liens « Consulter » du job)
```

`src/ui/app.py` (fabrique `create_app`), `src/ui/jobs.py` (registre, verrou, reprise des jobs
interrompus en erreur, état `dataset_status`/`dataset_tasks`/`pipeline_stage`), `src/pipeline/`
(orchestration des évaluations datasets), `src/ui/templates/`, `src/ui/static/`, lanceur
`scripts/run_ui.py`. Les téléchargements sont limités à `dependency`, `debt`, `security`,
`synthesis` avec vérification de chemin sous le dossier du job et sous `reports_dir`.

## Pipeline automatique post-revue

```
fin revue réussie (statut still running, rapports déjà persistés)
        │ run_datasets + DatasetSuiteRunner
        ▼
verrou partagé (sérialise les suites entre PR)
        │
        ├─► scripts/run_codereviewer_msg_eval.py  ─► reports/eval/codereviewer_msg_<slug>_<token>/
        ├─► scripts/run_codereviewer_cls_eval.py  ─► ..._cls_.../ (+ ablations réelles)
        ├─► scripts/run_codereviewer_ref_eval.py  ─► ..._ref_.../ (déterministe, 0 LLM)
        ├─► scripts/run_swebench_diagnosis.py     ─► swebench_diag_.../
        └─► scripts/run_swebench_static_eval.py   ─► swebench_static_.../
                (combiné au dernier rapport harness persistant, jamais relancé)
```

Chaque commande tourne dans un sous-processus isolé (timeout configurable), journalise stdout/stderr
masqués dans `reports/<slug>/eval_logs/`, valide la présence de `results.json` et n'écrase jamais un
rapport existant. Les entrées manquantes sont `unavailable`, une erreur est `error`, le pipeline
global devient `partial` sans modifier le statut de la revue ni supprimer ses rapports. Les
métriques portent sur des sous-ensembles locaux de référence et sont **indépendantes de la PR
soumise**.

## Tableau de bord des benchmarks (lecture seule)

```
reports/eval/<report_id>/results.json (préfixes cls/msg/ref/swebench autorisés)
        │  resolve_report_path : regex id + parent résolu
        ▼
src/ui/benchmarks.py ──► /benchmarks · /benchmarks/agents · /benchmarks/history
                         /benchmarks/<task> · /benchmarks/<task>/<report_id>
                         /benchmarks/<task>/<report_id>/instance/<index>
```

`src/ui/benchmarks.py` lit les rapports persistés sans jamais recalculer de métriques ; les vues
gèrent les états `ok`, `partial` (ancien schéma), `unavailable`, `empty` et `error`, masquent les
métriques à dénominateur nul avec explication et n'agrègent pas les tâches dans un score global.
Les templates `_charts.html` et `benchmark_*.html` rendent définitions, données, exclusions,
interprétation, limites et exemples individuels.

## Couches

| Couche | Dossier | Rôle |
|---|---|---|
| Noyau | `src/core/` | `Finding`, statuts, appariement BASE/HEAD (`matching.py`), masquage (`redaction.py`) |
| Analyseurs déterministes | `src/analyzers/{dependency,quality,security}/` | tout ce qui est mesurable, sans LLM ; Semgrep local avec environnement filtré |
| Agents | `src/agents/*/` | interprétation LLM validée de constats déterministes ; Synthétiseur + `facts.py` |
| Services | `src/services/` | GitHub, LLM (budget, quotas), alignement des renommages |
| Orchestration | `src/orchestration/` | graphe LangGraph, état partagé, isolation des erreurs |
| Interface | `src/ui/` | application Flask locale, jobs en arrière-plan, templates |
| Pipeline datasets | `src/pipeline/` | enchaînement post-revue par sous-processus vers les scripts d'évaluation, verrou entre jobs |
| Évaluation | `src/evaluation/`, `src/datasets/` | **hors workflow** : CodeReviewer (MSG/CLS/REF), SWE-bench |

## Principe de responsabilité

1. Les analyseurs décident des **faits** (constat, statut, gravité).
2. Le LLM **explique** (agents) et **rédige/corrole** (Synthétiseur) ; il ne peut ni supprimer un fait
   ni abaisser une gravité, un statut, une décision ou un risque minimal.
3. Une erreur, un fichier ignoré ou un langage non analysé est une **limite de couverture** explicite,
   jamais « aucun problème ».
4. Un patch généré, applicable ou syntaxiquement valide n'est **pas** un bug résolu : seul le harness
   officiel SWE-bench dans Docker peut confirmer une résolution.

## Indépendance des évaluations

```
src/orchestration ──X──► src/evaluation, src/datasets   (jamais importés)
src/pipeline ──X──► src/evaluation, src/datasets        (lance les scripts en sous-processus)
src/evaluation / src/datasets ──► src/analyzers, src/core  (lecture seule des fonctions déterministes)
```

Le pipeline `src/pipeline/dataset_suite.py` n'importe pas les modules d'évaluation : il exécute les
scripts CLI existants dans des sous-processus, ce qui préserve l'indépendance et isole les pannes ou
timeouts. Vérifié par `tests/test_module_independence.py` et `tests/ui/test_dataset_pipeline.py`.

Vérifié par `tests/test_module_independence.py` (imports observés dans des sous-processus), y compris
`evaluate_msg`, `evaluate_cls`, `evaluate_ref` et `refinement` (sans `langgraph` ni `src.agents`).

## Modules d'évaluation

```
src/evaluation/        schemas · taxonomy · similarity · matching · metrics · runner · diffs · report · review_acceptance
src/pipeline/          dataset_suite (enchaînement post-revue des scripts datasets)
src/datasets/code_reviewer/   loader · normalize · evaluate · evaluate_msg · evaluate_cls · evaluate_ref · refinement
src/datasets/swe_bench/       loader · workspace · diagnose · patch_generator · harness · _harness_entry · resolution · offline_eval
scripts/               run_codereviewer_{eval,msg_eval,cls_eval,ref_eval} · prepare_codereviewer_subsets
                       select_swebench_subset · prepare_swebench_harness_subset
                       run_swebench_{diagnosis,resolution,static_eval}
                       run_ui · run_full_review · check_review_report · check_security_setup · check_llm_setup
```
