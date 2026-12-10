"""Manage the DPAPI-protected DeepSeek API key used by local dev runs."""

from __future__ import annotations

import argparse
import getpass
import json
from pathlib import Path
import sys


HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from local_credentials import CredentialStoreError, SavedCredentialStore


def _print_error(error: Exception) -> None:
    print(
        json.dumps(
            {
                "status": "blocked",
                "error_type": type(error).__name__,
                "error_code": getattr(error, "code", ""),
                "error_message": str(error)[:300],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Manage a current-user DPAPI credential outside the repository."
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("status", help="show whether a saved key exists")
    subparsers.add_parser("store", help="replace the saved key using hidden input")
    delete = subparsers.add_parser("delete", help="delete the saved key")
    delete.add_argument("--yes", action="store_true")
    args = parser.parse_args(argv)

    try:
        store = SavedCredentialStore()
        if args.command == "status":
            print(
                json.dumps(
                    {
                        "status": "ready",
                        "saved": store.exists(),
                        "path": str(store.path),
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
            return 0
        if args.command == "delete":
            if not args.yes:
                raise ValueError("delete requires --yes")
            deleted = store.delete()
            print(
                json.dumps(
                    {
                        "status": "deleted" if deleted else "not_found",
                        "path": str(store.path),
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
            return 0

        if not sys.stdin.isatty():
            raise ValueError("store requires a visible interactive terminal")
        first = getpass.getpass("enter a new DeepSeek API Key (hidden): ")
        second = getpass.getpass("enter the same Key once more (hidden): ")
        if first != second:
            raise ValueError("the two hidden Key entries do not match")
        store.save(first)
        print(
            json.dumps(
                {
                    "status": "saved",
                    "saved": True,
                    "protection": "Windows DPAPI current-user",
                    "path": str(store.path),
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0
    except (CredentialStoreError, ValueError) as error:
        _print_error(error)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
