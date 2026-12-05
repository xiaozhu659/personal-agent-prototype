"""Temporary, opt-in audit guard for offline pilot and legacy test runs.

Activate by adding this directory to PYTHONPATH and setting the two
SOFTCREATIVE_AUDIT_* variables. The guard denies protected project data,
mutations of the old ledger/log, and outbound socket operations.
"""

from __future__ import annotations

import atexit
import json
import os
from pathlib import Path
import sys


ROOT = Path(os.environ.get("SOFTCREATIVE_AUDIT_ROOT", ".")).resolve()
AUDIT_LOG_VALUE = os.environ.get("SOFTCREATIVE_AUDIT_LOG")
LOG = Path(AUDIT_LOG_VALUE).resolve() if AUDIT_LOG_VALUE else None
OLD_LEDGER_VALUE = os.environ.get("SOFTCREATIVE_OLD_LEDGER")
OLD_LOG_VALUE = os.environ.get("SOFTCREATIVE_OLD_LOG")
OLD_LEDGER = Path(OLD_LEDGER_VALUE).resolve() if OLD_LEDGER_VALUE else None
OLD_LOG = Path(OLD_LOG_VALUE).resolve() if OLD_LOG_VALUE else None
BLOCKED_PARTS = {"画像", "画像本机逐条确认包", "留出", "评测", "访谈作答", "评分材料"}
BLOCKED_WORDS = ("访谈作答", "留出题答案", "评分材料", "原始访谈")
COUNTS = {"protected_access_denied": 0, "legacy_mutation_denied": 0,
          "old_log_access_denied": 0, "network_attempt_denied": 0}


def _as_path(value: object) -> Path | None:
    try:
        path = Path(os.fsdecode(value))
        return (path if path.is_absolute() else Path.cwd() / path).resolve()
    except (TypeError, ValueError, OSError):
        return None


def _is_write(mode: object, flags: object) -> bool:
    if isinstance(mode, str) and any(mark in mode for mark in "wax+"):
        return True
    if isinstance(flags, int):
        write_flags = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND
        return bool(flags & write_flags)
    return False


def _record() -> None:
    if LOG is None:
        return
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with LOG.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(COUNTS, sort_keys=True) + "\n")
    except OSError:
        pass


def _guard(event: str, args: tuple[object, ...]) -> None:
    if event == "open" and args:
        path = _as_path(args[0])
        if path is None or path == LOG:
            return
        in_project = path == ROOT or ROOT in path.parents
        parts = {part.casefold() for part in path.parts} if in_project else set()
        if path == OLD_LOG:
            COUNTS["old_log_access_denied"] += 1
            raise PermissionError("audit guard: old run log is protected")
        if path == OLD_LEDGER and _is_write(
                args[1] if len(args) > 1 else None,
                args[2] if len(args) > 2 else None):
            COUNTS["legacy_mutation_denied"] += 1
            raise PermissionError("audit guard: old ledger is read-only")
        blocked = ({part.casefold() for part in BLOCKED_PARTS} & parts)
        if blocked or (in_project and any(word.casefold() in path.name.casefold()
                                          for word in BLOCKED_WORDS)):
            COUNTS["protected_access_denied"] += 1
            raise PermissionError("audit guard: protected project data is unavailable")
    if event in {"socket.connect", "socket.connect_ex", "socket.getaddrinfo", "socket.sendto"}:
        COUNTS["network_attempt_denied"] += 1
        raise PermissionError("audit guard: outbound network is disabled")


sys.addaudithook(_guard)
atexit.register(_record)
