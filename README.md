# Code Review Multi-Agent

Projet 18 — Agent orchestrateur de revue de code et détection de régressions architecturales.

## État du développement

- Moteur multi-langages : détection par extension, registre d'adaptateurs et parsing Tree-sitter.
- Premier agent : Analyste-Dépendances, comparaison des graphes BASE/HEAD et détection de régressions architecturales.
- Les explications LLM sont facultatives ; les constats sont produits par les analyseurs déterministes.
- Les langages sans grammaire ou adaptateur opérationnel doivent être signalés comme non analysés, jamais interprétés comme exempts de problèmes.

## Installation (Windows PowerShell)

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

## Tests

```powershell
python -m pytest -q
python -m ruff check .
```

## Configuration

Copier `.env.example` vers `.env` puis renseigner uniquement les clés nécessaires. Ne jamais versionner `.env`.
Les règles architecturales facultatives se configurent dans `config/architecture_rules.yaml`.

## Limites actuelles

L'analyse de dépendances repose sur la structure syntaxique extraite par Tree-sitter et sur des règles de résolution heuristiques. Elle ne prouve pas les dépendances dynamiques, la réflexion, les chargements conditionnels ni la sémantique métier. Une analyse sans alerte ne constitue donc pas une garantie d'absence de régression.
