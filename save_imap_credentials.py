"""Store the dedicated Gmail IMAP app password in the OS credential vault.

Run this locally on your own computer. Never run it in GitHub Actions and
never send the password to ChatGPT or commit it to the repository.
"""
from __future__ import annotations

import getpass
import re
import sys

import keyring

SERVICE = "flight-monitor-imap"


def main() -> int:
    if "--delete" in sys.argv:
        try:
            username = keyring.get_password(SERVICE, "username") or ""
            if username:
                keyring.delete_password(SERVICE, username)
            keyring.delete_password(SERVICE, "username")
            print("Stored IMAP credentials deleted from the OS credential vault.")
        except keyring.errors.PasswordDeleteError:
            print("No stored IMAP credentials were found.")
        return 0

    username = input("Dedicated Gmail address: ").strip().casefold()
    if not username.endswith("@gmail.com"):
        print("For this initial version, use a separate @gmail.com account.")
        return 2

    password = getpass.getpass("Google App Password (input hidden): ")
    password = re.sub(r"\s+", "", password)
    if len(password) != 16:
        print("The Google App Password should contain 16 characters.")
        return 2

    try:
        # Windows: keyring uses Windows Credential Manager. Other supported
        # operating systems use their native credential store.
        keyring.set_password(SERVICE, "username", username)
        keyring.set_password(SERVICE, username, password)
        if keyring.get_password(SERVICE, username) != password:
            raise RuntimeError("Credential-store verification failed")
    except Exception as exc:
        print(
            "Could not store credentials in the OS credential vault. "
            f"Backend: {type(keyring.get_keyring()).__name__}; "
            f"error: {type(exc).__name__}"
        )
        return 1

    print(f"Credentials stored for {username}. The password was not displayed or written to config.json.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
