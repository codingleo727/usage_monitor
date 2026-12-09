"""Launch from a source checkout after installing the project dependencies."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

if __name__ == "__main__":
    from usage_monitor.app import main

    raise SystemExit(main())
