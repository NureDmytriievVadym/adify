"""FR-109: create the first administrator on a fresh deployment.

Run it once from the server, before anyone can sign in as staff:

    docker compose exec backend python -m adify_api.bootstrap_admin \
        --email admin@example.com --display-name "Adify Administrator" \
        --phone +380671234567

The password is read from ``ADIFY_BOOTSTRAP_PASSWORD`` or prompted for, so it does not have
to appear in the shell history. Later administrators and moderators are created by an
administrator at ``/admin/staff``. Public registration can never create a staff account.
"""

import argparse
import asyncio
import getpass
import os

from pydantic import ValidationError

from adify_api.core.db import get_sessionmaker
from adify_api.staff.schemas import StaffCreate
from adify_api.staff.service import StaffError, bootstrap_administrator


def _password(email: str) -> str:
    if password := os.environ.get("ADIFY_BOOTSTRAP_PASSWORD"):
        return password
    first = getpass.getpass(f"Password for {email}: ")
    again = getpass.getpass("Repeat the password: ")
    if first != again:
        raise SystemExit("The passwords do not match. Nothing was created.")
    return first


async def _run(args: argparse.Namespace) -> None:
    try:
        data = StaffCreate(
            display_name=args.display_name,
            email=args.email,
            phone=args.phone,
            role="administrator",
            password=args.password or _password(args.email),
        )
    except ValidationError as error:
        problems = "; ".join(
            f"{'.'.join(str(part) for part in item['loc'])}: {item['msg']}"
            for item in error.errors()
        )
        raise SystemExit(f"Check the administrator details: {problems}") from None

    try:
        async with get_sessionmaker()() as session:
            account = await bootstrap_administrator(session, data)
    except StaffError as error:
        raise SystemExit(f"Bootstrap refused: {error.msg}") from None

    print(f"Created administrator {account.email} ({account.id}).")
    print("Sign in on the web application and open /admin/staff to add moderators.")


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="python -m adify_api.bootstrap_admin",
        description="Create the first Adify administrator on a deployment with none.",
    )
    parser.add_argument("--email", required=True, help="sign-in email address")
    parser.add_argument("--display-name", required=True, help="name shown to other staff")
    parser.add_argument("--phone", required=True, help="Ukrainian phone number, +380XXXXXXXXX")
    parser.add_argument(
        "--password",
        help="initial password; prefer ADIFY_BOOTSTRAP_PASSWORD or the hidden prompt",
    )
    args = parser.parse_args()
    asyncio.run(_run(args))


if __name__ == "__main__":
    main()
