"""Admin accounts are managed here, never from the app.

uv run python -m auth.cli create-admin tu@email.com   # asks for the password
uv run python -m auth.cli promote usuario@email.com
uv run python -m auth.cli demote usuario@email.com
"""

import argparse
import getpass
import sys
from collections.abc import Sequence

from auth.store import AuthError, UserStore
from history.store import db_path_from_env


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Manage FitEvidence admin accounts.")
    parser.add_argument("command", choices=("create-admin", "promote", "demote"))
    parser.add_argument("email")
    args = parser.parse_args(argv)
    store = UserStore(db_path_from_env())

    if args.command == "create-admin":
        password = getpass.getpass("Contraseña: ")
        if password != getpass.getpass("Repite la contraseña: "):
            print("Las contraseñas no coinciden.", file=sys.stderr)
            return 1
        try:
            user = store.create_user(args.email, password, role="admin")
        except AuthError as error:
            print(error, file=sys.stderr)
            return 1
    else:
        user = store.set_role(args.email, "admin" if args.command == "promote" else "user")
        if user is None:
            print(f"No existe ninguna cuenta con el email {args.email}.", file=sys.stderr)
            return 1
    print(f"{user.email}: {user.role}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
