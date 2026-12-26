# Diagnostic initial des agents

Audit en lecture seule du projet d'origine (code des quatre agents, workflow LangGraph, service LLM)
recoupé avec les rapports JSON réels du dossier `reports/` (PR 119 de vite-plugin-vue2, PR 617 de
spatialdata, PR 104 de nojoin). La colonne « Correctif » renvoie à `docs/AMELIORATIONS.md`.

## Verdict initial

| Agent | Rôle tenu ? | Fiabilité | Principaux défauts |
|---|---|---|---|
| Dépendances | Oui | Bonne | règles de couches absentes du workflow ; constats > 25 non expliqués sans avertissement |
| Dette technique | En partie | Moyenne | faux NEW/FIXED (numéro de ligne dans la clé) ; « MODIFIED » ≠ « aggravé » ; collisions de noms |
| Sécurité | En partie | À risque | 2ᵉ occurrence d'une même faille masquée ; aucun CRITICAL possible ; Semgrep très lent hors ligne |
| Synthétiseur | Pas vraiment | Faible | décision, décomptes et couverture calculés par le LLM, validés seulement contre lui-même |

## Preuves tirées des rapports réels

- **PR 617 (spatialdata)** : 4 duplications « NEW » et 4 « FIXED » étaient les 4 mêmes blocs
  décalés de quelques lignes (59→60, 24→26, 19→24, 473→489). Sur 6 « NEW », 2 seulement étaient réels.
- **PR 119 (vite-plugin-vue2)** : `transformMain` passe de 156 à 151 lignes (amélioration) mais était
  classée MODIFIED/HIGH puis présentée comme « aggravée » par le Synthétiseur.
- **PR 617** : 195 des 215 constats de dette étaient préexistants et tous envoyés au LLM.

## Problèmes classés

| # | Gravité | Problème | Statut |
|---|---|---|---|
| 1 | Haute | Sécurité : clé de comparaison sans ligne ni occurrence → seconde occurrence masquée (faux négatif) | corrigé |
| 2 | Haute | Synthétiseur : faits calculés par le LLM, aucune validation contre les rapports sources | corrigé |
| 3 | Haute | Workflow tout-ou-rien : un échec LLM perd les résultats déterministes déjà payés | corrigé |
| 4 | Moyenne | Dette : clé de comparaison contenant la ligne ; collisions de noms (`_`, `__init__`) | corrigé |
| 5 | Moyenne | Dette : « MODIFIED » signifiait « différent » et non « aggravé » | corrigé |
| 6 | Moyenne | Renommages : constats préexistants devenus FIXED + NEW | corrigé |
| 7 | Moyenne | Fichiers trop gros / binaires / illisibles : disparaissaient de la couverture | corrigé |
| 8 | Moyenne | Constats préexistants envoyés au LLM (coût, budget d'appels dépassé sur grosses PR) | corrigé |
| 9 | Basse | Sécurité : recommandation Semgrep écrasée par celle du LLM ; `max_tokens` figé ; troncature silencieuse | corrigé |
| 10 | Basse | Complexité cyclomatique : opérateurs détectés par recherche de texte ; nœuds manquants (Ruby, Java…) | corrigé |
| 11 | Basse | Encodage cassé (`apr?s`), BOM/CRLF mélangés, fichiers `.bak`, YAML non utilisés | corrigé / documenté |

## Ce qui n'a pas été modifié

Prompts des trois premiers agents, schémas de résultats (champ `fingerprint` et `warnings`
ajoutés, rien retiré), règles de validation des réponses LLM des agents, workflow GitHub
(`github_service.py`), structure du graphe LangGraph (mêmes nœuds, même ordre).
