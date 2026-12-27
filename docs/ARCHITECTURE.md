# Architecture

## Overview

Cratewise is a single local application: a Python process that runs a small web server on
`127.0.0.1` and serves a browser UI. All state is in one SQLite database in the user's
app-data directory.

```
┌───────────────────────────────────────────────────────────────┐
│ Browser UI (Svelte, static files served by the app)           │
│  Library · Track detail · Overview · Duplicates · Issues ·    │
│  Quarantine/History · Jobs · Settings                         │
└──────────────────────────────┬────────────────────────────────┘
                               │ HTTP/JSON  (+ SSE for job progress)
┌──────────────────────────────┴────────────────────────────────┐
│ API layer (FastAPI)                     CLI (Typer)            │
├───────────────────────────────────────────────────────────────┤
│ Core services                                                  │
│  Config · LibraryService · Scanner · JobRunner · PluginRegistry│
│  Analyzer pipeline · Action engine (quarantine/undo)           │
│  Duplicate finder · Issue finder · Query service               │
├───────────────────────────────────────────────────────────────┤
│ Persistence: SQLite (WAL) + numbered SQL migrations            │
└───────────────────────────────────────────────────────────────┘
          ▲ plugins: analyzers/  actions/  (later: enrichers/, exporters/, integrations/)
```

## Tech stack

| Concern | Choice | Notes |
|---|---|---|
| Language | Python 3.12 | |
| Env/packaging | uv (only — no pip/conda) | Python version, venv, deps, run, build; `uv.lock` + `.python-version` committed |
| Web server | FastAPI + Uvicorn | bind to 127.0.0.1 only |
| CLI | Typer | `cratewise scan`, `cratewise analyze`, `cratewise serve`, `cratewise status` |
| DB | SQLite via stdlib `sqlite3` | WAL mode, foreign keys on, own tiny migration runner |
| Tags/file info | mutagen | pure Python, all formats |
| Decoding | ffmpeg (bundled binary) | via `subprocess` with arg lists; decode to mono float PCM |
| BPM / key / energy | numpy + scipy (own code, D-018), swappable | see ANALYSIS.md |
| Loudness | ffmpeg `ebur128` filter | EBU R128 LUFS + true peak (D-018) |
| Fingerprint | Chromaprint `fpcalc` (bundled binary) | |
| Frontend | Svelte 5 + Vite + TypeScript | built to static files, shipped inside the package |
| Table | virtualized list, server-side filtering/sorting/paging | must handle 50k+ rows |
| Config | TOML file in app-config dir | `platformdirs` for locations |
| Logging | stdlib `logging`, rotating file in app-log dir | |
| Tests | pytest, generated audio fixtures | |
| Lint/types | ruff, mypy | |
| Builds | PyInstaller in GitHub Actions | windows-latest, macos-latest, ubuntu-latest |

Node is needed only to develop/build the frontend. End users never need Node or Python.

### Why not Essentia directly?

Essentia's Python package has no official Windows support. Version 1 uses numpy/scipy.
For version 2 (genre/mood models), use pretrained models exported to **ONNX** and run them
with `onnxruntime`, which works on all three platforms. Record this in DECISIONS.md if it
changes.

## Repository layout

```
cratewise/
├── pyproject.toml
├── uv.lock
├── .python-version
├── README.md  CLAUDE.md  LICENSE
├── docs/
├── src/cratewise/
│   ├── __init__.py
│   ├── __main__.py            # python -m cratewise
│   ├── cli.py                 # `cratewise …` commands
│   ├── launcher.py            # desktop app: server thread + small control window, self-test (D-021)
│   ├── config.py              # load/save TOML, defaults, paths via platformdirs
│   ├── paths.py               # all path helpers: normalization, long-path, comparison keys
│   ├── db/
│   │   ├── connection.py      # connect(), pragmas, transaction helpers
│   │   ├── migrate.py         # migration runner (+ backup before upgrading)
│   │   └── migrations/        # 0001_initial.sql, 0002_….sql
│   ├── core/
│   │   ├── library.py         # library roots, track lookup
│   │   ├── scanner.py         # filesystem walk, change detection
│   │   ├── jobs.py            # JobRunner (two lanes: main + file actions), job state, progress
│   │   ├── plugins.py         # registry + base classes
│   │   ├── pipeline.py        # decides which analyzers need to run for which tracks
│   │   ├── audio.py           # shared decoding (ffmpeg → numpy)
│   │   ├── binaries.py        # finds the bundled ffmpeg / fpcalc
│   │   ├── tracks.py  stats.py  preview.py  desktop.py   # browsing API helpers
│   │   ├── duplicates.py      # duplicate groups + keeper scoring
│   │   ├── issues.py          # issue rules
│   │   └── actions.py         # quarantine / undo engine, crash recovery
│   ├── analyzers/             # one module per analyzer plugin
│   │   ├── fileinfo.py  tags.py  loudness.py  tempo_key.py  quality.py  fingerprint.py
│   │   └── …                  # shared helpers (audiofile, riff, titles)
│   ├── api/
│   │   ├── app.py             # FastAPI app factory, static UI mount
│   │   └── routes/            # tracks.py, jobs.py, cleanup.py, settings.py
│   ├── resources/             # window icon
│   ├── static/                # built UI (npm run build; git-ignored)
│   └── bin/                   # ffmpeg / fpcalc for this platform (downloaded; git-ignored)
├── ui/                        # Svelte app
│   ├── package.json
│   └── src/
├── tests/
│   ├── fixtures/              # generator output (git-ignored), no real music
│   └── …
├── scripts/
│   ├── fetch_binaries.py      # downloads ffmpeg + fpcalc for current platform
│   ├── make_fixtures.py       # synthetic test audio
│   ├── make_icon.py           # app icon
│   └── build_app.py           # PyInstaller build + self-test + licenses + zip
├── packaging/                 # PyInstaller spec, entry script, icons, license texts, release notes
└── .github/workflows/
    ├── ci.yml                 # lint + tests on win/mac/linux
    └── release.yml            # app builds on tag v* (or by hand), GitHub Release
```

## Plugin system

Plugins are plain Python classes registered in `core/plugins.py`. Built-in plugins
register themselves on import. Third-party plugins can later be discovered via the
`cratewise.plugins` entry-point group; design the registry so that's a small addition.

### Analyzer interface

```python
class Analyzer(Protocol):
    name: str                 # "tempo_key"; unique, stable, used in DB
    version: int              # bump when output changes meaningfully → triggers re-run
    requires_audio: bool      # True → receives decoded PCM in ctx
    depends_on: tuple[str, ...] = ()   # other analyzers that must run first
    cost: Literal["cheap", "medium", "expensive"]  # for scheduling and UI estimates

    def applies_to(self, track: TrackInfo) -> bool: ...
    def analyze(self, ctx: AnalysisContext) -> AnalyzerResult: ...
```

- `AnalysisContext` gives read-only access to the file path, existing track fields,
  results of dependencies, and (if `requires_audio`) a decoded mono float32 signal at the
  sample rate the analyzer asks for. Decoding is done once per track per job and shared.
- `AnalyzerResult` is a dict of field values plus optional warnings. Analyzers **never**
  touch the DB or the filesystem (other than reading their file). The pipeline writes results.
- An exception in one analyzer marks that analyzer as failed for that track (with the
  error message stored) and continues with the next. It never stops the job.
- The pipeline re-runs an analyzer on a track if: it never ran, its stored version is
  lower than the current version, or the file changed since it ran.

### Action interface

```python
class Action(Protocol):
    name: str                         # "quarantine"
    def plan(self, request) -> ActionPlan: ...     # what would happen, no side effects
    def apply(self, plan: ActionPlan) -> ActionRecord: ...
    def undo(self, record: ActionRecord) -> None: ...
```

Every applied action writes an `action_log` row *before* touching files and updates it
after; see CLEANUP.md for crash safety.

### Future plugin kinds (don't build yet, but keep room)

- **Enricher:** produces *labels* (genre, mood, time of day) into the `labels` table,
  with source and confidence. User-set labels are locked and never overwritten.
- **Exporter:** Rekordbox XML, CSV, M3U.
- **Integration:** Spotify, Discogs, MusicBrainz, Beatport/Bandcamp shopping list.
- **Watcher:** inbox folder processing.

## Job system

- `JobRunner` runs in the server process. One job runs at a time per kind; scan and
  analyze can queue.
- Cheap analyzers (file info, tags) run in a small thread pool: they mostly wait for
  the disk. CPU-heavy analyzer work (M4) runs in a `ProcessPoolExecutor` (workers = half the CPU cores,
  configurable). Each worker decodes and analyzes one track and returns results; the
  main process writes to the DB in batches (e.g. every 50 tracks) in one transaction.
- Job state (`jobs` table) is persisted: status, totals, done count, errors count,
  started/finished. On restart, interrupted jobs are shown as "interrupted" and can be
  resumed; resuming simply re-runs the pipeline, which skips work already done. A scan or
  analysis that ran when the app was closed normally goes on by itself (D-059).
- One program at a time works on a library: a lock on `cratewise.lock` in the data folder.
- A track that crashes its worker process is found, marked `failed` and left out (D-059).
- Progress is pushed to the UI with Server-Sent Events (`/api/jobs/stream`).
- Pause/cancel are cooperative (checked between tracks).
- On Windows, `ProcessPoolExecutor` uses spawn: all worker functions must be top-level
  and importable; guard entry points with `if __name__ == "__main__":`. PyInstaller
  needs `multiprocessing.freeze_support()`.

## API conventions

- JSON, under `/api/…`. List endpoints support `limit`, `offset` (or cursor), `sort`,
  and filters as query params. Return `{items, total}`.
- `GET /api/tracks` must be fast with 50k rows: filters and sorting happen in SQL on
  indexed columns.
- `GET /api/tracks/{id}/audio` streams the file for the preview player (with HTTP
  range support). Lossless formats the browser can't play (AIFF on some browsers) are
  transcoded on the fly by ffmpeg to a temporary MP3/Opus stream.
- Mutating endpoints (actions) are POST and require a plan ID returned by a prior
  "plan" call, so the UI always shows what will happen before it happens.
- The server binds to 127.0.0.1 only, and refuses requests whose `Host` isn't
  127.0.0.1 / localhost / ::1 (blocks DNS-rebinding tricks).
- Every non-GET `/api/` request must send the header `X-Cratewise: 1`. Browsers don't
  let other web sites add custom headers to cross-site requests (no CORS is allowed),
  so a random web page can't start jobs or apply actions through the user's browser.
  The UI's fetch wrapper adds the header (D-017).

## Configuration

`config.toml` in the platform config dir (`platformdirs.user_config_dir("cratewise")`):

```toml
[library]
# Library roots are NOT configured here: they live in the DB table `library_roots`
# (D-013). Manage them with `cratewise roots ...` or the Settings screen.
quarantine_dir = ""          # default: <first root>/_cratewise_quarantine
exclude_globs = ["**/_cratewise_quarantine/**", "**/.Trash*/**", "**/$RECYCLE.BIN/**"]

[analysis]
workers = 0                  # 0 = auto (half the CPU cores)
analyze_seconds = 90         # length of excerpt used for tempo/key

[server]
port = 8765
open_browser = true
```

The DB lives in `platformdirs.user_data_dir("cratewise")/cratewise.sqlite3`; logs in
`user_log_dir`. The settings screen shows these locations.

## Cross-platform rules

- **Paths:** `pathlib.Path` everywhere. Store `path` as the exact OS string. Also store
  `path_key`: a comparison key = NFC-normalized, and case-folded on Windows/macOS. Use
  `path_key` for lookups and uniqueness.
- **Long paths on Windows:** when opening/moving files, convert absolute paths to the
  `\\?\` extended form via a helper in `paths.py` if they exceed ~240 chars. Test it.
- **Moves:** quarantine uses `os.replace` when source and target are on the same volume
  (instant, atomic); otherwise copy → verify size + hash → delete source.
- **Subprocess:** always argument lists, never `shell=True`. On Windows, pass
  `creationflags=subprocess.CREATE_NO_WINDOW` so no console windows flash up.
- **Binaries:** `ffmpeg` and `fpcalc` are looked up in this order: bundled `bin/` →
  configured path → system PATH. The settings screen shows which one is used.
- **Locked files:** Windows may refuse to move a file that's open (e.g. in Rekordbox).
  Cratewise unloads the track from its own player first, then keeps trying for 6 seconds (it is
  often a virus scanner, kDrive or its own listening). After that: report it clearly ("file is
  in use"), skip it, let the user retry.
- **Cloud placeholders:** OneDrive/Dropbox/kDrive (Lite Sync) "online-only" files must not be force-
  downloaded by a scan. Detect via file attributes on Windows
  (`FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS` / `FILE_ATTRIBUTE_OFFLINE`) and mark them
  `cloud_only` instead of analyzing.
- **Network shares (NAS):** roots may be UNC paths (`\\nas\music`) or mapped drives.
  The long-path helper must produce `\\?\UNC\server\share\...` for UNC paths. SMB shares
  can report coarse mtimes (2 s) and can go offline: an unreachable root is reported as
  *offline*, and its tracks are never marked `missing` because of it.
- **CI** runs the full test suite on windows-latest, macos-latest, ubuntu-latest.
