"""Check `export.pdb` files against the rules in `pdb.problems`. Run it on exports made by
Rekordbox itself too: a rule that those break is a wrong rule.

Usage (PowerShell):
    uv run scripts/check_export.py E:\\PIONEER\\rekordbox\\export.pdb ...
"""

from __future__ import annotations

import sys
from pathlib import Path

from cratewise.core.usb import pdb


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    bad = 0
    for name in sys.argv[1:]:
        found = pdb.problems(Path(name).read_bytes())
        bad += bool(found)
        print(f"{'FAULTY' if found else 'ok    '} {name}")
        for text in found[:5]:
            print(f"         {text}")
    return min(bad, 1)


if __name__ == "__main__":
    sys.exit(main())
