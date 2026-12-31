# Cratewise

**Your library, the way you hear it. For DJs, on your own computer.**

[**Download the beta**](https://github.com/fabiancannaheim/cratewise/releases/tag/v0.2.0-beta.2) for Windows, macOS and Linux ·
[What's new](CHANGELOG.md) · [How to use it](docs/GUIDE.md)

![The start page: every song as a landscape of tempo and energy](docs/pictures/overview.webp)

Ten years of downloads, the same song four times, half of it tagged "Electronic". Cratewise listens to
every file, finds the best copy and writes your playlists to a USB stick for the club. And it learns how
music feels to *you*, and says when it isn't sure.

## What it does

### Genres that are yours

Start with the big ones, House, Techno, Hip-Hop, and go finer where you care. Short listening games turn a
vague feeling into a genre. The world's genre and your own stay side by side, and every step can be undone.

| | |
|---|---|
| ![Packing a library into bags](docs/pictures/bags.webp) | ![The genre map: every dot is a song](docs/pictures/genreglow.webp) |

### Everything about a song at a glance

Tempo, key, energy, mood, groove, bass, breaks and drops, measured from the sound. Every chart is a filter:
click a key or drag over a tempo range, and the list follows.

![The library with its charts, the list and the song beside it](docs/pictures/library.webp)

### Duplicates and bad files

Finds the same recording even under another name, spots fake lossless files, and says why it would keep
which copy. **Nothing is ever deleted:** what you remove goes to a quarantine folder and comes back with one
click. "Protect my files" is on from the start.

![Two copies of a song side by side](docs/pictures/duplicates.webp)

### Ready for the club

Hot cues, loops and beat grids in the waveform. Playlists that mix well. A check for cut-off files, dropouts
and bass that vanishes in mono. Then straight onto a USB stick for Pioneer players, without Rekordbox.

![Setting cues in the waveform](docs/pictures/cues.webp)

### And also

Spotify playlists matched with the files you own · playlists, cues and grids from Rekordbox · building a set and
hearing its transitions · your samples sorted by sound · comparing libraries with friends, without sharing any
music.

## Install

Take the file for your computer from the
[release page](https://github.com/fabiancannaheim/cratewise/releases/tag/v0.2.0-beta.2), under "Assets":

| Your computer | File |
|---|---|
| Windows 10/11 (64-bit) | `Cratewise_<version>_x64-setup.exe` |
| Mac with Apple chip (M1 or newer) | `Cratewise_<version>_aarch64.dmg` |
| Linux (64-bit) | `Cratewise_<version>_amd64.AppImage` or `.deb` |

The app isn't signed with a paid certificate yet, so your computer warns you once:

- **Windows:** "Windows protected your PC" → **More info → Run anyway**. No administrator rights needed.
- **macOS:** drag Cratewise into Applications and open it once. Then **System Settings → Privacy &
  Security → Open Anyway**.
- **Linux:** make the AppImage executable and start it, or install the `.deb`.

Then choose your music folder. Cratewise only reads it. A big library takes a night to analyze; you can close
the app at any time, it goes on where it stopped.

## Your music stays with you

- Everything runs on your computer. No account, no advertising, no tracking. The app asks GitHub whether there
  is a new version.
- Looking things up online (MusicBrainz, Discogs, Spotify, an AI) is optional and off until you start it. Then
  only what is needed goes out, such as artist and title or the song's sound fingerprint. Never the music.
- Cratewise doesn't write into your audio files.
- It copies its own database every day. **It doesn't back up your music**: keep a copy on another drive.

## Good to know

- **This is a beta**, the first published version, made with one DJ and tested most on Windows.
- **Still experimental:** beat grids set by hand (tried on one player) and the import from Rekordbox (compared with
  one real export). Look at the result before you rely on it.
- USB sticks have been tried on an **XDJ-1000MK2**. Other players are untested. Try every new stick before a gig.
- Players that need the newer stick format (Device Library Plus / OneLibrary) aren't supported yet.
- Tempo, key and mood come from algorithms and can be wrong. You can correct genres, beat grids and
  details, and the app shows how far each attribute agrees with your ear.

Something wrong? [Tell me](https://github.com/fabiancannaheim/cratewise/issues/new/choose). Please don't attach music.

## How it is made

Cratewise is "vibe coded": a DJ decides what it should do, listens, and tries it on real players; the code, tests and
documentation are written by AI ([Claude Code](https://claude.com/claude-code)). You should know that before you trust
it with your music, so this is what stands behind it:

- About 1,800 tests of the core and 430 of the interface run on Windows, macOS and Linux for every change.
- Moving a file needs your click, is written down and can be undone. It is locked until you unlock it, and a test
  fails when code that could move or remove a file appears anywhere else.
- Decisions and their reasons are [written down](docs/DECISIONS.md), and so are measurements that turned out badly.

## For developers

Python, SQLite and Svelte in a Tauri window. Start with [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) and
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md). [Contributing](CONTRIBUTING.md) · [Roadmap](docs/ROADMAP.md). Licence: [MIT](LICENSE); the installers also contain ffmpeg and
other programs under their own licences.
