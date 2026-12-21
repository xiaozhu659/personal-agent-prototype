"""Double-click entry for the v63 workbench launcher."""

from __future__ import annotations

from pathlib import Path
import sys


HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from launcher_v64 import main  # noqa: E402


if __name__ == "__main__":
    raise SystemExit(main())
