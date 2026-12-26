# Démo statique — Évaluation CodeGuard AI

Cette démo autonome présente le module d’évaluation :

- six catégories séparées : REF, MSG, CLS, SWE-bench Static, SWE-bench Diagnosis, SWE-bench Resolution ;
- les indicateurs réels issus des 15 rapports persistés ;
- les avertissements scientifiques (syntaxe REF, findings MSG non appariés, résolution SWE-bench non évaluée) ;
- les matrices, graphiques, analyses, forces, limites et fiches pédagogiques.

## Ouvrir localement

Ouvrir directement le fichier [`index.html`](index.html) dans un navigateur, ou servir le dossier :

```bash
python -m http.server 8080 --directory demo
```

Puis ouvrir `http://localhost:8080`.

## Publier sur GitHub Pages

Le workflow [`.github/workflows/pages.yml`](../.github/workflows/pages.yml) déploie automatiquement le dossier `demo/` à chaque push sur `main`.

Dans le dépôt GitHub :

1. ouvrir **Settings → Pages** ;
2. dans **Build and deployment**, choisir **Source : GitHub Actions** ;
3. pousser sur `main` ou lancer le workflow **Deploy demo to GitHub Pages**.

L’URL publique sera ensuite :

```text
https://fatouma2003.github.io/code-review-multi-agent/
```

La démo est volontairement statique et en lecture seule : elle ne contient aucun secret, ne lit aucune base SQLite et n’appelle aucune API. L’application complète reste disponible via `scripts/run_ui.py` et `frontend/`.
