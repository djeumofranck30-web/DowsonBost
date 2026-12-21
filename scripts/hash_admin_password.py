"""Print a bcrypt hash to store in ADMIN_PASSWORD instead of the plain password.

Usage:
    python scripts/hash_admin_password.py
"""

from __future__ import annotations

import getpass
import sys

import bcrypt


def main() -> int:
    password = getpass.getpass("Mot de passe administrateur : ").strip()
    if len(password) < 12:
        print("Choisissez au moins 12 caractères.", file=sys.stderr)
        return 1
    if getpass.getpass("Confirmez : ").strip() != password:
        print("Les deux saisies ne correspondent pas.", file=sys.stderr)
        return 1
    hashed = bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt(rounds=12)).decode("ascii")
    print("\nCollez cette valeur dans ADMIN_PASSWORD (fichier .env du serveur) :\n")
    print(hashed)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
