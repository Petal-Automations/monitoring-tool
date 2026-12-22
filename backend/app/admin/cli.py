"""Decide who belongs to the staff of the platform. It needs the owner of the database.

docker compose run --rm migrate python -m app.admin.cli add someone@example.com
"""

import argparse
import sys

from sqlalchemy import Connection, create_engine, text

from app.core.config import get_settings


def main(arguments: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="app.admin.cli", description=__doc__)
    parser.add_argument("command", choices=["add", "remove", "list", "reset-second-factor"])
    parser.add_argument("email", nargs="?")
    given = parser.parse_args(arguments)
    if (given.command == "list") != (given.email is None):
        parser.error("list needs no email address, and every other command needs one")
    url = get_settings().migration_database_url
    if url is None:
        print("Set WP_MIGRATION_DATABASE_URL, for the owner of the database.", file=sys.stderr)
        return 2
    engine = create_engine(url.get_secret_value())
    with engine.begin() as conn:
        if given.command == "list":
            for email in conn.scalars(
                text(
                    "SELECT u.email FROM platform_admins a JOIN users u ON u.id = a.user_id "
                    "ORDER BY u.email"
                )
            ):
                print(email)
            return 0
        user_id = conn.scalar(
            text(
                "SELECT id FROM users WHERE email = lower(:email) "
                "AND email_verified_at IS NOT NULL AND disabled_at IS NULL"
            ),
            {"email": given.email},
        )
        if user_id is None:
            print("There is no active account with this verified email address.", file=sys.stderr)
            return 1
        if given.command == "reset-second-factor":
            _reset_second_factor(conn, str(user_id))
            return 0
        change = (
            "INSERT INTO platform_admins (user_id) VALUES (:id) ON CONFLICT DO NOTHING"
            if given.command == "add"
            else "DELETE FROM platform_admins WHERE user_id = :id"
        )
        changed = conn.execute(text(change), {"id": user_id}).rowcount
        if changed:
            conn.execute(
                text(
                    "INSERT INTO admin_actions (id, action, target_type, target_id, details) "
                    "VALUES (gen_random_uuid(), :action, 'user', :id, '{}')"
                ),
                {
                    "action": "staff_added" if given.command == "add" else "staff_removed",
                    "id": str(user_id),
                },
            )
        print("Done." if changed else "Nothing to change.")
    return 0


def _reset_second_factor(conn: Connection, user_id: str) -> None:
    """For a person who lost both the app and the recovery codes. Check first who is asking."""
    found = conn.execute(
        text("DELETE FROM second_factors WHERE user_id = :id"), {"id": user_id}
    ).rowcount
    if not found:
        print("Nothing to change.")
        return
    conn.execute(text("DELETE FROM recovery_codes WHERE user_id = :id"), {"id": user_id})
    conn.execute(
        text(
            "UPDATE user_sessions SET revoked_at = now(), revoked_reason = 'second_factor_reset' "
            "WHERE user_id = :id AND revoked_at IS NULL"
        ),
        {"id": user_id},
    )
    conn.execute(
        text(
            "INSERT INTO admin_actions (id, action, target_type, target_id, details) "
            "VALUES (gen_random_uuid(), 'second_factor_reset', 'user', :id, '{}')"
        ),
        {"id": user_id},
    )
    print("Done. The password alone signs in now, so the person should turn it on again at once.")


if __name__ == "__main__":
    sys.exit(main())
