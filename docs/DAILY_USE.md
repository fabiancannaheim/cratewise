# Cratewise with your real library

A short guide for the day you start for real. There are two separate worlds, and they never touch each other.

| | Every day | Trying out |
|---|---|---|
| Which Cratewise | the installed app | the one in the project folder |
| Which music | your real library | the test copy, or invented songs |
| Where its data is | `%LOCALAPPDATA%\Cratewise` | the folder in `CRATEWISE_HOME` |
| Address | http://127.0.0.1:8765 | http://127.0.0.1:8766 |
| Protect my files | on from the start | off |

Both can run at the same time. The one from the project folder refuses to open the real data by itself.

## Before the first start

1. **Copy your music to another drive** and look into the copy: do a few songs play? kDrive is not a backup, because whatever changes here changes there too.
2. If the installed app holds test data: Settings → "Your answers" → "Save as a file". That takes your genre tree, answers and comparisons along.
3. If you also want the playlists and cues from Rekordbox: there, File → "Export Collection in xml format".

## The first days

1. Settings → Music folders: add your real folders. Cratewise only reads.
2. The Setup guide (Ctrl+K, then type "Setup guide") shows what to run, in which order. The long steps can run overnight; closing Cratewise only pauses them.
3. Settings → "Your answers" → take in the file from above. Songs are recognised by their sound, so run the analysis first.
4. Playlists → Import… → Rekordbox, if you want that.
5. Leave **Protect my files** on. Everything works except moving files: listening, genres, games, playlists, the stick.

## When you want to clean up

1. Make a fresh copy of your music on the other drive.
2. Settings → Protect my files → off. Start with a few songs, look at them under Activity → History, and put them back once, so you know the way.
3. Nothing is deleted. Files go to the quarantine folder and can come back until you empty that folder yourself.

## If something goes wrong

- **Genres or playlists look wrong:** Settings → Backups → "Restore…". Today's state is kept: "Return to where I was…" on the same page brings it back.
- **"The library can't be opened":** Cratewise shows the copies by itself. Take the newest.
- **Files moved by mistake:** Activity → History → Undo. This also works after a restore.

Copy the backups to another drive now and then, in PowerShell:

```powershell
New-Item -ItemType Directory -Force "E:\cratewise-backups"
Copy-Item "$env:LOCALAPPDATA\Cratewise\backups\*" "E:\cratewise-backups" -Force
```

(`E:` stands for your backup drive, not for a stick from Rekordbox.)

## Trying out a new version

In the project folder, with a data folder of its own:

```powershell
$env:CRATEWISE_HOME = "$HOME\cratewise-tryout"
uv sync
uv run cratewise serve
```

This starts empty: add the folder with the *test copy* there, never the real one.

## Updates

The installed app is updated only with a release you approved. Before an update changes the database, Cratewise makes a copy of it; the last five are listed under Backups.
