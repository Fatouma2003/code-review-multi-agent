"""Contrôle de la connexion à Gemini AVANT une revue : clé, modèle, latence, erreurs.

  python scripts/check_llm_setup.py
  python scripts/check_llm_setup.py --model gemini-2.5-flash --thinking off

Consomme 1 appel (très court). N'affiche jamais la clé. Code de sortie 0 si l'appel réussit.
"""

import argparse
import sys
import time

import _bootstrap  # noqa: F401
from config.settings import Settings
from src.services.llm_service import GeminiLLM


def list_models(api_key: str) -> list[str]:
    from google import genai

    client = genai.Client(api_key=api_key)
    names = []
    for model in client.models.list():
        actions = getattr(model, "supported_actions", None) or []
        if not actions or "generateContent" in actions:
            names.append(str(model.name).removeprefix("models/"))
    return sorted(names)


def main() -> int:
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--model", help="Modèle à tester (défaut : LLM_MODEL du .env)")
    p.add_argument("--thinking", help="low|medium|high|off (défaut : LLM_THINKING_LEVEL)")
    p.add_argument("--timeout", type=int, default=60, help="Délai en secondes (défaut 60)")
    p.add_argument("--no-list", action="store_true", help="Ne pas lister les modèles disponibles")
    args = p.parse_args()

    settings = Settings()
    model = args.model or settings.llm_model
    thinking = args.thinking if args.thinking is not None else settings.llm_thinking_level
    print(f"Clé Google : {'présente' if settings.google_api_key else 'ABSENTE'}")
    print(f"Modèle testé : {model} | raisonnement : {thinking} | délai : {args.timeout} s")
    if not settings.google_api_key:
        return 1

    available: list[str] = []
    if not args.no_list:
        try:
            available = list_models(settings.google_api_key)
            print(f"Modèles disponibles pour votre clé ({len(available)}) :")
            for name in [n for n in available if "flash" in n or "pro" in n][:25]:
                print(f"  - {name}")
            if available and model not in available:
                print(f"[ATTENTION] « {model} » n'est PAS dans cette liste : vérifiez LLM_MODEL.")
        except Exception as exc:  # noqa: BLE001 - diagnostic : on affiche l'erreur brute
            print(f"[ATTENTION] liste des modèles impossible : {str(exc)[:300]}")

    llm = GeminiLLM(
        api_key=settings.google_api_key,
        model=model,
        max_calls=2,
        timeout=args.timeout,
        thinking_level=thinking,
        retry_attempts=1,  # un seul essai : on veut voir l'erreur, pas la masquer
    )
    start = time.time()
    try:
        answer = llm.complete(
            system="Réponds uniquement par un objet JSON.",
            prompt='Réponds exactement {"ok": true}.',
            max_tokens=50,
        )
    except Exception as exc:  # noqa: BLE001
        print(f"\nÉCHEC après {time.time() - start:.1f} s : {str(exc)[:600]}")
        print(
            "Pistes : modèle indisponible ou surchargé (essayez --model avec un modèle de la liste),"  # noqa: E501
        )
        print("         --thinking off, quota épuisé (429), clé invalide (400/403).")
        return 1
    print(f"\nRÉUSSI en {time.time() - start:.1f} s : {answer.strip()[:120]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
