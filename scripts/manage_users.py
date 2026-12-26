"""Gestion contrôlée des comptes : création explicite d'un administrateur, sans secret en CLI."""

from __future__ import annotations

import argparse
import getpass
import json

try:
    import _bootstrap  # noqa: F401
except ImportError:
    pass

from src.ui.auth import AuthError, AuthService


def main() -> None:
    parser = argparse.ArgumentParser(description="Administration locale des comptes CodeGuard AI")
    parser.add_argument("--db-path", default="data/codeguard.db")
    subparsers = parser.add_subparsers(dest="command", required=True)
    create = subparsers.add_parser(
        "create-admin", help="Créer explicitement un compte administrateur"
    )
    create.add_argument("--name", required=True)
    create.add_argument("--email", required=True)
    create.add_argument("--language", default="fr")
    listing = subparsers.add_parser("show-user", help="Afficher un compte sans hash ni secret")
    listing.add_argument("--email", required=True)
    args = parser.parse_args()

    service = AuthService(db_path=args.db_path)
    if args.command == "show-user":
        user = service.find_user_by_email(args.email)
        print(json.dumps({"user": user}, ensure_ascii=False, indent=2))
        if user is None:
            raise SystemExit(1)
        return
    password = getpass.getpass("Mot de passe administrateur : ")
    confirmation = getpass.getpass("Confirmation du mot de passe : ")
    try:
        user, _preferences = service.register(
            name=args.name,
            email=args.email,
            password=password,
            password_confirmation=confirmation,
            language=args.language,
            role="admin",
        )
    except AuthError as exc:
        print(json.dumps({"error": exc.code}, ensure_ascii=False))
        raise SystemExit(1) from exc
    print(json.dumps({"user": user}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
