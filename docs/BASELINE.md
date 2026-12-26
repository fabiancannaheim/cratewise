# Baseline

Measured on 2026-12-26 before the redesign, on the user's laptop (i5-10210U, 8 threads,
Windows 11), nothing else running. Version 1.0 must be at or better than this.

| What | Before | After the Phase 0 change |
|---|---|---|
| Python tests | 636 passed, 2 timing tests failed under load, 1 skipped | 638 passed, 1 skipped |
| Startup (`cratewise serve` until it answers) | 3.6 s | same |
| UI bundle | JS 424 KB (138 KB gzip), CSS 85 KB (17 KB gzip) | same |
| Overview numbers, 50,000 tracks (limit 500 ms) | 388 ms | 246–262 ms |
| Overview insights, 50,000 tracks (limit 500 ms) | 228 ms | same |
| Genre tree, 50,000 tracks (limit 300 ms) | 161 ms | same |
| Library list, 50,000 tracks (limit 300 ms) | 31–113 ms, the slowest is title order far down | same |

Times are medians. The speed tests use the best of three runs and must run on their own:

    uv run pytest tests/test_tracks_perf.py
