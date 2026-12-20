"""v30 host-boundary projection over the frozen v28 presentation contract.

The v20 mechanism is authoritative. Some fixed, host-authored simulation
boundary clauses are joined to a v20 public intent with either a semicolon or
a full stop. v28 cleaned several semicolon forms; v30 projects the same host
boundary concept in both forms before invoking the unchanged v28 validator.

The v28 source file is loaded into a private module instance. v30 changes
only that instance's dialogue projection; it does not modify v28 files or the
ordinary v28 module's globals.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
import re
import sys
from types import ModuleType
from typing import Any


HOST_BOUNDARY_SCHEMA = "relationship-fitting-room-host-boundary-projection-v30"

# These are complete host-authored clauses, not loose keywords. A phrase such
# as "现实承诺" inside an actor's ordinary content is not removed.
_REAL_PROMISE_CLAUSE = r"它不是(?:我们)?真人的现实承诺[。.!！]?"
_THIS_RUN_CLAUSE = r"这是本次模拟里的安排，不是现实承诺[。.!！]?"
_BOUNDARY_PATTERNS = (
    re.compile(
        rf"(?P<sep>[；;。.!！？?])\s*(?P<clause>{_REAL_PROMISE_CLAUSE})$"
    ),
    re.compile(
        rf"(?P<sep>[；;。.!！？?])\s*(?P<clause>{_THIS_RUN_CLAUSE})$"
    ),
)


def project_host_boundary_clauses(fixed_intent: str) -> dict[str, Any]:
    """Return content to speak plus complete host boundary clauses removed.

    A semicolon joining the clause is normalized to a sentence-ending full
    stop so the spoken content keeps its boundary. A clause already joined by
    sentence punctuation leaves that punctuation in place.
    """

    if not isinstance(fixed_intent, str) or not fixed_intent.strip():
        raise ValueError("fixed_intent must be non-empty text")
    original = fixed_intent.strip()
    text = original
    removed: list[dict[str, str]] = []
    for pattern in _BOUNDARY_PATTERNS:
        match = pattern.search(text)
        if match is None:
            continue
        separator = match.group("sep")
        replacement = "。" if separator in "；;" else separator
        removed.append(
            {
                "kind": "host_boundary_clause",
                "text": match.group("clause"),
                "joining_separator": separator,
            }
        )
        text = text[: match.start()] + replacement
        break
    return {
        "schema": HOST_BOUNDARY_SCHEMA,
        "original": original,
        "dialogue_content": text.strip(),
        "removed_host_atoms": removed,
    }


def load_extended_timeline_module(v28_root: Path) -> ModuleType:
    """Load the frozen v28 validator under a v30-private module identity."""

    v20_root = v28_root.parent / "v20"
    for directory in (v20_root, v28_root):
        if str(directory) not in sys.path:
            sys.path.insert(0, str(directory))
    module_name = "relationship_v30_timeline_presentation_private"
    spec = importlib.util.spec_from_file_location(
        module_name,
        v28_root / "timeline_presentation.py",
    )
    if spec is None or spec.loader is None:
        raise RuntimeError("cannot load the frozen v28 presentation validator")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)

    original_dialogue_meaning = module._dialogue_meaning

    def extended_dialogue_meaning(action_type: str, fixed_intent: str) -> str:
        projection = project_host_boundary_clauses(fixed_intent)
        return original_dialogue_meaning(
            action_type,
            projection["dialogue_content"],
        )

    module._v30_original_dialogue_meaning = original_dialogue_meaning
    module._v30_host_boundary_schema = HOST_BOUNDARY_SCHEMA
    module._dialogue_meaning = extended_dialogue_meaning
    return module


__all__ = [
    "HOST_BOUNDARY_SCHEMA",
    "load_extended_timeline_module",
    "project_host_boundary_clauses",
]
