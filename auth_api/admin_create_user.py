
import re
import getpass
import sys

from sqlalchemy.exc import IntegrityError

from auth_api.auth_db import create_user, get_user_by_email


def main():
    print("\n===== NVSTOCK ADMIN: CREATE USER =====")

    email = input("New user's email: ").strip().lower()

    if not re.fullmatch(
        r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+"
        r"@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+",
        email,
    ):
        print("ERROR: Invalid email address.")
        sys.exit(1)

    if get_user_by_email(email):
        print("ERROR: An account with this email already exists.")
        sys.exit(1)

    full_name = input("Full name: ").strip()

    password = getpass.getpass("Set password (minimum 12 characters): ")
    confirm = getpass.getpass("Confirm password: ")

    if password != confirm:
        print("ERROR: Passwords do not match.")
        sys.exit(1)

    if len(password) < 12:
        print("ERROR: Password must contain at least 12 characters.")
        sys.exit(1)

    if len(password.encode("utf-8")) > 72:
        print("ERROR: Password exceeds the 72-byte limit.")
        sys.exit(1)

    try:
        user = create_user(
            email=email,
            password=password,
            full_name=full_name,
        )
    except IntegrityError:
        print("ERROR: Account already exists.")
        sys.exit(1)

    print("\nSUCCESS: Account created.")
    print(f"User ID: {user['id']}")
    print(f"Email: {user['email']}")
    print(f"Name: {user['full_name'] or '(not provided)'}")
    print(f"Active: {user['is_active']}")
    print("\nThe user can now log in to NVStock.")


if __name__ == "__main__":
    main()
