"""Offline audit of v24 generated candidates without retaining their text."""

import argparse
import json
from pathlib import Path

from v25_protocol import audit_commitment_gate


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args(argv)
    report = json.loads(args.report.read_text(encoding="utf-8"))
    print(json.dumps(audit_commitment_gate(report["rows"]), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
