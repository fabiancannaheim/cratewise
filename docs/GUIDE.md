# How to use Cratewise

Starting with your real library? Read [DAILY_USE.md](DAILY_USE.md) first: it is short.

## First scan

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

## Your genres

**Genres → Pack your music** starts with the big genres of your library. Take away what you don't want, give a
finer genre a place of its own. Then **Your ear** suggests a listening game: hear a few songs, choose, and see the
map change. Every step can be undone (**Genres → Changes**). Your word always counts more than a guess.

## Playlists and the USB stick

- Every playlist has a search field. ⚠ beside a song means that it may sound wrong (cut off, dropouts, weak
  sound …): **May sound wrong** shows only those, plays the spot and takes them out if you like.
- **USB stick:** tick playlists, plug in the stick, **Export**. You can leave songs that may sound wrong off the
  stick. The stick then holds exactly what is ticked.
- From Rekordbox: there, File → "Export Collection in xml format", then here **Playlists → Import…**.

## Cleaning up

**Settings → Protect my files** is on at the start, so nothing can move. Switch it off when you want to clean up, and
make a copy of your music on another drive before.


- **Duplicates** lists groups of the same track (exact copies, the same recording in
  different files, or the same name). **Keep** marks the copy Cratewise suggests,
  with the reasons (lossless, real quality, complete tags …). Listen with ▶, pick
  another copy with its number, then **Keep copy …, quarantine the other**.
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

## The quarantine (nothing is ever deleted)

Cratewise never deletes music. Removed files are **moved** into a quarantine folder,
by default `_cratewise_quarantine` inside your first music folder, one subfolder per
action, with the original folder structure inside. The **History** page shows every
action: **Undo** puts a whole action back, **Restore** a single file. When you're sure,
delete the old folders inside the quarantine yourself to free disk space (**History →
Open quarantine folder**).

Tip: close Rekordbox before cleaning up, so no files are in use.

## Spotify playlists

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

## Your data and backups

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
