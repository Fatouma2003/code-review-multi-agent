"""Intégration de SWE-bench : diagnostic (agents) et résolution (patch + harness officiel).

Les deux évaluations sont distinctes et ne se substituent jamais l'une à l'autre :
- `diagnose` : les agents repèrent-ils une régression (bug réintroduit) ? Aucun patch, aucun Docker.
- `resolution` : un patch est généré puis jugé **uniquement** par le harness officiel (Docker) ;
  « problème détecté » n'est jamais compté comme « problème résolu ».
"""
