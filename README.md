# Cratewise

A local, cross-platform music library manager for DJs.

Cratewise scans your music folders, analyzes every track (format, quality, tags, BPM, key,
loudness, acoustic fingerprint), stores everything in a local SQLite database, and gives
you an app to explore the library and clean it up: find duplicates, detect fake
lossless files and broken tags, and move unwanted files to a quarantine that can always
be undone.

It runs entirely on your own computer. No account, no cloud, no AI service required.

> Status: first test releases (version 0.x). See [docs/PROGRESS.md](docs/PROGRESS.md).

## Platforms

Windows (primary), macOS, Linux.

## Documentation

| File | What's in it |
|---|---|
| [docs/DAILY_USE.md](docs/DAILY_USE.md) | Short guide: starting with your real library, trying out versions, getting things back |
| [docs/PLAN.md](docs/PLAN.md) | Vision, users, scope of version 1, roadmap |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Components, plugin system, tech stack, cross-platform rules |
| [docs/DATA_MODEL.md](docs/DATA_MODEL.md) | SQLite schema and migrations |
| [docs/ANALYSIS.md](docs/ANALYSIS.md) | How each analyzer works (BPM, key, quality, fingerprint …) |
| [docs/CLEANUP.md](docs/CLEANUP.md) | Duplicate detection, issue detection, quarantine and undo |
| [docs/UI.md](docs/UI.md) | Screens and interactions |
| [docs/MILESTONES.md](docs/MILESTONES.md) | Step-by-step build plan with acceptance criteria |
| [docs/DECISIONS.md](docs/DECISIONS.md) | Log of design decisions and why |
| [docs/PROGRESS.md](docs/PROGRESS.md) | Current status, updated as work happens |
| [CLAUDE.md](CLAUDE.md) | Working rules for AI coding assistants on this repo |

## Using Cratewise

### Install

Download the file for your computer from the
[Releases page](https://github.com/fabiancannaheim/cratewise/releases) (under "Assets"):

| Your computer | File |
|---|---|
| Windows 10/11 (64-bit) | `Cratewise_<version>_x64-setup.exe` |
| Mac with Apple chip (M1 or newer) | `Cratewise_<version>_aarch64.dmg` |
| Linux (64-bit) | `Cratewise_<version>_amd64.AppImage` or `.deb` |

No release is published yet; until then, build it yourself (see below).

- **Windows:** run the file; no administrator rights needed. If Windows says "Windows
  protected your PC" (the app isn't signed with a paid certificate): **More info → Run
  anyway**.
- **macOS:** drag Cratewise into Applications. The first time, open it once, then go to
  **System Settings → Privacy & Security** and click **Open Anyway**.
- **Linux:** make the AppImage executable and start it, or install the `.deb`.

Cratewise has its own window and only talks to your own computer. Closing the window ends it;
if it is still working it asks first. Uninstalling keeps your library data and never touches
music or quarantined files.

### First scan

1. Pick your music folder on the welcome screen and click **Start scan**. Cratewise
   only reads your files: nothing is changed, moved or deleted.
2. The scan finds the files and reads tags (a few minutes for a big library). Then the
   audio analysis starts in the background: BPM, key, loudness, quality (fake lossless,
   low bitrate) and a fingerprint for duplicates. It takes about 1–2 seconds per track
   (a 10,000-track library: a few hours). Progress is in the status bar at the bottom.
3. You can browse the **Library** while it works. Quitting is safe: next time it
   continues where it stopped (**Jobs → Analyze new & outdated**).

More folders (e.g. a second drive, a kDrive folder or a NAS share) can be added under
**Settings → Music folders**. Run **Scan now** after adding files; only new and changed
files are analyzed again.

### Cleaning up

- **Duplicates** lists groups of the same track (exact copies, the same recording in
  different files, or the same name). The ★ marks the copy Cratewise suggests keeping,
  with the reasons (lossless, real quality, complete tags …). Listen with ▶, pick
  another copy with its number, then **Resolve**: the other copies go to quarantine.
  **Not duplicates** hides a group for good. Keys: `J`/`K` next/previous, `1`–`9` choose,
  `Enter` resolve, `N` not duplicates, `Space` play.
  Prefer a folder (say your Beatport downloads) or format? **Settings → Which copy to
  keep**.
- **Issues** lists fake lossless files, low bitrates, missing tags, clipping and more,
  each with a sentence explaining it. **Ignore** hides an issue for good; selected tracks
  can be moved to quarantine.
- Any track can also be moved to quarantine from the **Library** (select →
  **Quarantine…**).

Before anything moves, Cratewise shows exactly which files and asks you to confirm.

### The quarantine (nothing is ever deleted)

Cratewise never deletes music. Removed files are **moved** into a quarantine folder,
by default `_cratewise_quarantine` inside your first music folder, one subfolder per
action, with the original folder structure inside. The **History** page shows every
action: **Undo** puts a whole action back, **Restore** a single file. When you're sure,
delete the old folders inside the quarantine yourself to free disk space (**History →
Open quarantine folder**).

Tip: close Rekordbox before cleaning up, so no files are in use.

### Spotify playlists

The **Playlists** page imports Spotify playlists (and your Liked Songs) so Cratewise can
show which tracks you already own. Cratewise only reads; it never changes your Spotify
account. Spotify asks every app to be registered once:

1. Open [developer.spotify.com/dashboard](https://developer.spotify.com/dashboard) and
   log in (the account needs Spotify Premium).
2. **Create app**. Name "Cratewise", any description. As **Redirect URI** add exactly the
   address shown in Cratewise under **Settings → Spotify** (normally
   `http://127.0.0.1:8765/api/spotify/callback`). Tick **Web API**, save.
3. Under **User Management**, add your name and your Spotify e-mail address.
4. Copy the app's **Client ID** into Cratewise (**Settings → Spotify** or the
   Playlists page) and click **Connect Spotify**, then **Agree** on Spotify's page.

No password or secret is stored; the login token is in `spotify-token.json` in the
data folder. **Disconnect** logs out and deletes the imported playlists; the ones you own can stay. Spotify doesn't let personal
apps read playlists Spotify made itself (Discover Weekly, Release Radar, editorial
playlists); import those as a CSV file instead, e.g. made with
[Exportify](https://exportify.app).

### Your data and backups

Cratewise keeps its own data (database, settings, logs) outside the app folder. The
exact locations are on the **Settings** page (section "Tools and files"):

| | Windows | macOS | Linux |
|---|---|---|---|
| Database | `%LOCALAPPDATA%\cratewise\cratewise.sqlite3` | `~/Library/Application Support/cratewise/` | `~/.local/share/cratewise/` |
| Settings (`config.toml`) | `%LOCALAPPDATA%\cratewise\` | `~/Library/Application Support/cratewise/` | `~/.config/cratewise/` |
| Logs | `%LOCALAPPDATA%\cratewise\Logs\` | `~/Library/Logs/cratewise/` | `~/.local/state/cratewise/log/` |

**Backup:** the database (`cratewise.sqlite3`) holds all analysis results, your genres, answers,
playlists and cues, and the History needed to undo quarantine moves. Cratewise copies it once a
day into the folder `backups` (the last seven days, then one a week, then one a month for a
year), and as `cratewise.sqlite3.bak-…` before each update. Settings → Backups brings a copy
back; if the database is damaged, Cratewise opens with that page. The copies are on the same
drive, so copy the folder to another one now and then. Your music is not in it.

**Uninstall:** delete the app folder, and the data folders above if you don't want to
keep the analysis.

### Command line (advanced)

Everything above also works from a terminal in a development checkout, on data of its own
(set `$env:CRATEWISE_HOME` first, see below):

```powershell
uv run cratewise roots add "D:\Music"   # remember a music folder (nothing is read or changed)
uv run cratewise roots list             # show music folders
uv run cratewise scan                   # find audio files (read-only; rerun anytime)
uv run cratewise analyze --cheap-only   # read file info + tags only (fast, read-only)
uv run cratewise analyze                # + BPM, key, loudness, quality, fingerprint (read-only)
uv run cratewise roots remove 1         # forget folder #1 (files stay untouched)
uv run cratewise status                 # where data lives + counts
uv run cratewise serve                  # start the browser UI (server only)
```

## Development quick start

You need [uv](https://docs.astral.sh/uv/) and [Node.js](https://nodejs.org/) (LTS).
Node is only needed to build the UI; people using a released Cratewise need neither.
All commands below are for **PowerShell** and also work on macOS/Linux shells.

Install uv if you don't have it:

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

One-time setup, from the repository folder:

```powershell
uv sync                              # installs Python 3.12 + all dependencies
uv run scripts/fetch_binaries.py     # downloads ffmpeg + fpcalc (checksum-verified)
uv run scripts/make_fixtures.py      # generates synthetic test audio (no real music)
cd ui; npm install; npm run build; cd ..
```

Run the app (opens http://127.0.0.1:8766 in your browser). A run from source has a data folder of
its own and refuses to open the installed app's:

```powershell
$env:CRATEWISE_HOME = "$HOME\cratewise-dev"
uv run cratewise serve
```

Checks (all must pass before a commit):

```powershell
uv run pytest
cd ui; npm run e2e; cd ..   # browser and accessibility tests on a generated demo library
uv run ruff check .
uv run ruff format --check .
uv run mypy src tests scripts
```

Working on the UI with live reload: run `uv run cratewise serve --no-open` in one window
and `cd ui; npm run dev` in another, then open http://localhost:5173.

Building the desktop app yourself needs [Rust](https://rustup.rs) too (on Windows with the
Microsoft C++ build tools), the built UI and the binaries from above:

```powershell
uv run --group build scripts/build_app.py   # -> installer in dist\
cd ui; node desktop-test/smoke.mjs ..\desktop\target\release\Cratewise.exe   # Windows: drives the real window
```

`uv run scripts/set_version.py 0.2.0` sets the version everywhere. Pushing the tag `v0.2.0`
builds and tests all installers and makes a **draft** release; it becomes public when someone
presses Publish on GitHub. Signing: [docs/SIGNING.md](docs/SIGNING.md).
