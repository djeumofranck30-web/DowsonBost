"""Turn off two-factor authentication for one e-mail (phone and recovery codes lost).

Usage, on the server:
    docker compose exec api python scripts/reset_two_factor.py vous@votre-domaine.com
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from auth import get_user_by_email, init_db  # noqa: E402
from config import get_database_password, get_database_url, load_env_file  # noqa: E402
from database import configure_database  # noqa: E402
from services.two_factor import admin_account, disable, user_account  # noqa: E402


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    load_env_file()
    configure_database(get_database_url(), password=get_database_password())
    init_db()
    email = sys.argv[1]
    done = disable(admin_account(email))
    user = get_user_by_email(email)
    done = (bool(user) and disable(user_account(user["id"]))) or done
    print("Double authentification désactivée." if done else "Aucune double authentification active pour cet e-mail.")
    return 0 if done else 1


if __name__ == "__main__":
    raise SystemExit(main())
