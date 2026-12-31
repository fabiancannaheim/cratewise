"""The demo library script wipes and rebuilds folders, so it must only ever touch its own."""

import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "make_demo_library.py"


def test_refuses_a_folder_it_did_not_make(tmp_path: Path) -> None:
    song = tmp_path / "music" / "my real song.mp3"
    song.parent.mkdir()
    song.write_bytes(b"precious")
    for flags in ([], ["--force"], ["--reset"]):
        proc = subprocess.run(
            [sys.executable, str(SCRIPT), "--out", str(tmp_path), *flags],
            capture_output=True,
            check=False,
        )
        assert proc.returncode != 0
        assert b"Nothing was changed" in proc.stderr
        assert song.read_bytes() == b"precious"
        assert sorted(p.name for p in tmp_path.iterdir()) == ["music"]
