"""v30 offline runtime: persistent timelines with nested-branch presentation.

v30 reuses a private module instance loaded from frozen v29 runtime source and
replaces only its presentation module with the v30 private v28 extension.
Every run still uses the v20 synthetic mechanism and offline atom-echo ports.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
import sys
from typing import Any


HERE = Path(__file__).resolve().parent
RELATION_ROOT = HERE.parent
V28_ROOT = RELATION_ROOT / "v28"
V29_ROOT = RELATION_ROOT / "v29"
for directory in (HERE, V29_ROOT, V28_ROOT):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

from presentation_adapter import load_extended_timeline_module  # noqa: E402


ARTIFACT_SCHEMA = "relationship-fitting-room-v30-persisted-timeline-v1"
RUNTIME_VERSION = "v30-nested-branch-timeline-runtime-v1"


def _load_v29_runtime_private() -> Any:
    module_name = "relationship_v30_runtime_from_v29_frozen"
    spec = importlib.util.spec_from_file_location(
        module_name,
        V29_ROOT / "runtime.py",
    )
    if spec is None or spec.loader is None:
        raise RuntimeError("cannot load the frozen v29 timeline runtime")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


_base = _load_v29_runtime_private()
timeline = load_extended_timeline_module(V28_ROOT)
_base.timeline = timeline
_base.ARTIFACT_SCHEMA = ARTIFACT_SCHEMA
_base.RUNTIME_VERSION = RUNTIME_VERSION
# Loading the frozen v29 runtime inserts its dependency directories. Keep the
# v30 module directory first so later bare imports cannot fall through to v29.
if str(HERE) in sys.path:
    sys.path.remove(str(HERE))
sys.path.insert(0, str(HERE))

v20_engine = _base.v20_engine
SimulationInputError = _base.SimulationInputError
TimelineRuntimeError = _base.TimelineRuntimeError
SCENARIO_LABELS = _base.SCENARIO_LABELS

# These functions keep the private v29 module globals. The schema, runtime
# version and presentation module in that private namespace are the v30 ones.
normalise_start_config = _base.normalise_start_config
validate_bundle = _base.validate_bundle
restore_source_artifact = _base.restore_source_artifact
run_offline_timeline = _base.run_offline_timeline
branch_offline_timeline = _base.branch_offline_timeline
summarize_presented_run = _base.summarize_presented_run
canonical_sha256 = _base.canonical_sha256
scenario_ids = _base.scenario_ids


__all__ = [
    "ARTIFACT_SCHEMA",
    "RUNTIME_VERSION",
    "SCENARIO_LABELS",
    "SimulationInputError",
    "TimelineRuntimeError",
    "branch_offline_timeline",
    "canonical_sha256",
    "normalise_start_config",
    "restore_source_artifact",
    "run_offline_timeline",
    "scenario_ids",
    "summarize_presented_run",
    "timeline",
    "validate_bundle",
    "v20_engine",
]
