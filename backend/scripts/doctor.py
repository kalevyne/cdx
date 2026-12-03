"""Check a CDX deployment's setup, and create a starter .env for a new one.

    python -m scripts.doctor --init   # write .env from .env.example (with a SESSION_SECRET)
    python -m scripts.doctor          # the setup checklist, the setup page URL and its code

Prints the same checklist as the setup page (app/services/setup.py), checked
live against Box and the XRP Ledger. Exits non-zero until everything is OK,
so it also works as a pre-demo or deploy check.
"""

from __future__ import annotations

import argparse
import re
import secrets
import sys
from pathlib import Path

from pydantic import ValidationError

_REQUIRED_KEYS = ("BOX_CLIENT_ID", "BOX_CLIENT_SECRET")
_MARKS = {"ok": "✓", "missing": "•", "error": "✗"}


def init_env(env_path: Path, example_path: Path) -> list[str]:
    """Create `env_path` from the example if it doesn't exist, and fill in a
    random SESSION_SECRET if it's blank. Returns the required keys still blank."""
    if not env_path.exists():
        env_path.write_text(example_path.read_text())
        print(f"Created {env_path} from {example_path.name}")
    text = env_path.read_text()
    if re.search(r"^SESSION_SECRET=[ \t]*$", text, flags=re.MULTILINE):
        secret = secrets.token_urlsafe(32)
        text = re.sub(r"^SESSION_SECRET=[ \t]*$", f"SESSION_SECRET={secret}", text, flags=re.M)
        env_path.write_text(text)
        print("Generated SESSION_SECRET")
    return [k for k in _REQUIRED_KEYS if re.search(rf"^{k}=[ \t]*$", text, flags=re.MULTILINE)]


def format_status(status) -> str:
    rows = [
        ("Box app keys", status.box_app),
        ("Box connection", status.box_connection),
        ("Dashboard root folder", status.dashboard_root),
        ("Vehicle folder layout", status.folder_layout),
        (f"XRPL wallet ({status.xrpl.network})", status.xrpl),
        ("Database", status.database),
    ]
    lines = [f"  {_MARKS[check.state]} {label}: {check.detail}" for label, check in rows]
    lines.append("")
    lines.append("  Box Redirect URIs to register on the Box app:")
    lines += [f"    {uri}" for uri in status.box_app.redirect_uris]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--init", action="store_true", help="create .env with a SESSION_SECRET")
    args = parser.parse_args()

    if args.init:
        blank = init_env(Path(".env"), Path(".env.example"))
        if blank:
            print(f"Now fill in {', '.join(blank)} in .env (from the Box Developer Console).")
            sys.exit(1)

    # Imported here so --init works before any settings exist.
    from app.config import get_settings
    from app.db import run_migrations
    from app.services.box_client import get_box_service
    from app.services.setup import build_status, setup_code
    from app.services.xrpl_client import get_xrpl_client

    try:
        settings = get_settings()
    except ValidationError as exc:
        missing = ", ".join(str(e["loc"][0]).upper() for e in exc.errors())
        sys.exit(f"Missing settings: {missing}. Run `python -m scripts.doctor --init` first.")

    run_migrations()
    status = build_status(settings, get_box_service(), get_xrpl_client())
    print("CDX setup")
    print(format_status(status))
    print()
    print(f"  Setup page: {settings.frontend_url}/setup   code: {setup_code(settings)}")
    if not status.ready:
        sys.exit(1)
    print("  Ready.")


if __name__ == "__main__":
    main()
