"""Standalone launcher for Zhang Zixuan's independent profile review."""

from __future__ import annotations

from pathlib import Path

from confirm_package_launcher import run_packaged_review


ENTRY_SOURCE_TYPE = "画像填写手册"
DATABASE_RELATIVE_PATH = (
    Path("画像") / "人物" / "章梓萱" / "画像库-v1-待确认.sqlite3"
)


def main() -> int:
    return run_packaged_review(
        DATABASE_RELATIVE_PATH,
        ENTRY_SOURCE_TYPE,
        "章梓萱画像逐条确认",
    )


if __name__ == "__main__":
    raise SystemExit(main())
