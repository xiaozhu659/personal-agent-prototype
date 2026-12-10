"""Run the v19 full-chain semantic development fixture."""

from __future__ import annotations

from pathlib import Path
import sys


HERE = Path(__file__).resolve().parent
OPEN_AGENT = HERE.parent
for path in (OPEN_AGENT, HERE):
    sys.path.insert(0, str(path))

from v18.run_dev import main as _run_v18_dev


DATASET = HERE / "cases" / "full_chain_semantic_dev_v19.json"
DEFAULT_OUTPUT = HERE / "artifacts" / "full-chain-semantic-dev-v19.json"


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if "--dataset" not in args:
        args.extend(("--dataset", str(DATASET)))
    if "--output" not in args:
        args.extend(("--output", str(DEFAULT_OUTPUT)))
    return _run_v18_dev(args)


if __name__ == "__main__":
    raise SystemExit(main())

