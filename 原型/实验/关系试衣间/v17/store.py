"""In-memory saved runs for the v17 escalation-planning prototype."""

from __future__ import annotations

from collections import OrderedDict
from copy import deepcopy
import threading
from typing import Any
import uuid

from engine import (
    EmergentRunArtifact,
    SimulationInputError,
    branch_from_node,
    replay_saved,
    run_autonomous,
)


class RunNotFoundError(KeyError):
    pass


class SimulationStore:
    """Keeps public traces and branch checkpoints for one local process."""

    def __init__(self, *, max_runs: int = 40) -> None:
        if not isinstance(max_runs, int) or isinstance(max_runs, bool) or max_runs < 2:
            raise ValueError("max_runs must be an integer of at least 2")
        self.max_runs = max_runs
        self._lock = threading.RLock()
        self._artifacts: OrderedDict[str, EmergentRunArtifact] = OrderedDict()
        self._order: list[str] = []

    def _new_id(self, prefix: str) -> str:
        return f"{prefix}-{uuid.uuid4().hex[:10]}"

    def _remember(self, artifact: EmergentRunArtifact) -> None:
        run_id = artifact.run["run_id"]
        self._artifacts[run_id] = artifact
        if run_id in self._order:
            self._order.remove(run_id)
        self._order.append(run_id)
        while len(self._order) > self.max_runs:
            oldest = self._order.pop(0)
            self._artifacts.pop(oldest, None)

    def start(self, config: dict[str, Any] | None = None) -> dict[str, Any]:
        run_id = self._new_id("run")
        artifact = run_autonomous(run_id, deepcopy(config))
        with self._lock:
            self._remember(artifact)
        return replay_saved(artifact.run)

    def get(self, run_id: str) -> dict[str, Any]:
        if not isinstance(run_id, str) or not run_id:
            raise RunNotFoundError(run_id)
        with self._lock:
            artifact = self._artifacts.get(run_id)
            if artifact is None:
                raise RunNotFoundError(run_id)
            return replay_saved(artifact.run)

    def branch(
        self,
        run_id: str,
        *,
        from_node: str,
        changes: list[dict[str, Any]],
    ) -> dict[str, Any]:
        with self._lock:
            source = self._artifacts.get(run_id)
        if source is None:
            raise RunNotFoundError(run_id)
        branch_id = self._new_id("branch")
        artifact = branch_from_node(
            source,
            run_id=branch_id,
            from_node=from_node,
            changes=deepcopy(changes),
        )
        with self._lock:
            self._remember(artifact)
        return replay_saved(artifact.run)

    def summary(self) -> dict[str, Any]:
        with self._lock:
            return {
                "saved_runs": len(self._artifacts),
                "max_runs": self.max_runs,
            }


__all__ = [
    "RunNotFoundError",
    "SimulationInputError",
    "SimulationStore",
]
