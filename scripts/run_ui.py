"""Lance l'interface Flask locale de revue de code multi-agents."""

from __future__ import annotations

import argparse
import logging

try:
    import _bootstrap  # noqa: F401
except ImportError:
    pass

from src.core.redaction import install_redacting_filter
from src.ui import create_app


def main() -> None:
    parser = argparse.ArgumentParser(description="Interface web locale de revue de code")
    parser.add_argument(
        "--host", default="127.0.0.1", help="Adresse d'écoute (127.0.0.1 par défaut)"
    )
    parser.add_argument("--port", type=int, default=5000, help="Port d'écoute (5000 par défaut)")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO)
    install_redacting_filter()
    app = create_app()
    app.run(host=args.host, port=args.port, debug=False, use_reloader=False)


if __name__ == "__main__":
    main()
