"""v30 SQLite workspace using the frozen v29 storage implementation.

The v29 store is loaded under a private module identity after v30 runtime is
already registered as the bare ``runtime`` dependency. Its transactions,
hash checks and branch checkpoints are therefore reused with the v30 bundle
schema and a separate v30 database path.
"""

from __future__ import annotations

import importlib.util
import os
from pathlib import Path
import sys
from typing import Any

import runtime as v30_runtime  # noqa: F401,E402 - registers dependency first


HERE = Path(__file__).resolve().parent
V29_ROOT = HERE.parent / "v29"
STORE_SCHEMA = "relationship-fitting-room-v30-timeline-archive-v1"


def default_store_path() -> Path:
    local = os.environ.get("LOCALAPPDATA")
    base = Path(local) if local else Path.home() / ".dormagent"
    return (
        base
        / "DormAgent"
        / "relationship-fitting-room"
        / "timeline-runs-v30.sqlite3"
    )


def _load_v29_store_private() -> Any:
    module_name = "relationship_v30_store_from_v29_frozen"
    spec = importlib.util.spec_from_file_location(
        module_name,
        V29_ROOT / "timeline_store.py",
    )
    if spec is None or spec.loader is None:
        raise RuntimeError("cannot load the frozen v29 timeline store")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


_base = _load_v29_store_private()


class TimelineStore(_base.TimelineStore):
    def __init__(
        self,
        path: str | Path | None = None,
        *,
        max_runs: int = 200,
    ) -> None:
        super().__init__(
            default_store_path() if path is None else path,
            max_runs=max_runs,
        )

    def verify_integrity(self) -> dict[str, Any]:
        report = super().verify_integrity()
        report["schema"] = STORE_SCHEMA
        return report


GENESIS_HASH = _base.GENESIS_HASH
RunNotFoundError = _base.RunNotFoundError
SimulationInputError = _base.SimulationInputError
StoreCapacityError = _base.StoreCapacityError
StoreIntegrityError = _base.StoreIntegrityError


__all__ = [
    "GENESIS_HASH",
    "STORE_SCHEMA",
    "RunNotFoundError",
    "SimulationInputError",
    "StoreCapacityError",
    "StoreIntegrityError",
    "TimelineStore",
    "default_store_path",
]
