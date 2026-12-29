"""D-107: SciPy is loaded by one thread at a time."""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import cratewise

TOGETHER = """
import sys, threading
sys.setswitchinterval(1e-6)
from cratewise.core.lazy import load

def a():
    load("scipy.fft")
    from scipy import fft

def b():
    load("scipy.ndimage")
    from scipy.ndimage import uniform_filter1d

def c():
    load("scipy.signal")
    from scipy.signal import resample_poly

failed = []
def run(f):
    try:
        f()
    except BaseException as e:
        failed.append(repr(e))

threads = [threading.Thread(target=run, args=(f,)) for f in (a, b, c, a, b, c)]
for t in threads:
    t.start()
for t in threads:
    t.join()
sys.exit("; ".join(failed) or None)
"""


def test_threads_that_need_it_at_the_same_moment() -> None:
    for _ in range(3):
        done = subprocess.run([sys.executable, "-c", TOGETHER], capture_output=True, text=True)
        assert done.returncode == 0, done.stderr


def test_nobody_loads_scipy_without_it() -> None:
    bare = []
    for file in Path(cratewise.__file__).parent.rglob("*.py"):
        lines = file.read_text(encoding="utf-8").split("\n")
        for n, line in enumerate(lines):
            if re.match(r"\s*(from|import) scipy", line) and "load(" not in lines[n - 1]:
                bare.append(f"{file.name}:{n + 1}")
    assert bare == []
