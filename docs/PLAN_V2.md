# Version 2 — Spotify match

Agreed with the user on 2026-12-24 (D-014, D-022). Goal: pick a Spotify playlist (or
"Liked Songs"), see which tracks are already in the library, rebuild the playlist from
own files, and get a shopping list of what's missing.

## What the user does

1. One-time: create a free Spotify developer app (the user has Premium, which Spotify
   requires since Feb 2026), paste its Client ID into Settings, click **Connect Spotify**
   and agree in the browser. Step-by-step guide in the README.
2. **Playlists** page: lists their Spotify playlists (+ Liked Songs). Import one or more.
3. Open an imported playlist: every track shows **owned**, **owned (other edit)**,
   **uncertain** (confirm / reject with one click; remembered), or **missing** (with a
   hint if another version is owned).
4. Export the owned tracks as a playlist file for Rekordbox (M3U8), and the missing
   tracks as a shopping list (copy, CSV, Beatport / Bandcamp search links).
5. **Refresh** pulls changes made on Spotify.

Playlists Spotify blocks for personal apps (Discover Weekly, Spotify-made playlists)
can be imported from a CSV file instead (e.g. made with Exportify).

## Rules

- **Read-only towards Spotify.** Scopes: `playlist-read-private`,
  `playlist-read-collaborative`, `user-library-read`. Cratewise never changes the
  user's Spotify account.
- **Login without a secret:** OAuth "Authorization Code with PKCE". Redirect URI
  `http://127.0.0.1:<port>/api/spotify/callback` (Spotify allows plain http only for the
  loopback IP). The refresh token is stored in a file in the data folder
  (`spotify-token.json`), not in the database, so DB backups don't carry it.
  "Disconnect" deletes it.
- **No new dependencies:** HTTPS calls with the standard library.
- **Network work is a job** in its own lane, so an import never waits behind an
  hours-long analysis.

## Which version counts as "owned" (user's rule)

The same song in another *edit* counts: Radio Edit ↔ Extended Mix ↔ Original Mix ↔
Club Mix ↔ Extended/Radio Version, as long as no remixer is involved.

It does **not** count when it's original ↔ remix, one remixer ↔ another, or a Dub /
Instrumental / Acapella / VIP / Live version. Those show as missing, with the hint
"you own another version: …".

Matching order:

1. **ISRC** (identifies the exact recording; 58 % of the test files have one) → owned.
2. Normalized artist + title (shared helpers in `core/matching.py`), with Spotify's
   "Title - Extended Mix" style split into title and mix:
   - same mix and the length agrees (± 3 s or 2 %) → owned;
   - other edit of the same song, or the same mix name with another length (Spotify
     often leaves the radio edit unlabeled) → owned (other edit);
   - only similar (title nearly the same, or one side lists more artists and the length
     differs) → uncertain.
   The remixer that Spotify lists as an artist is ignored when comparing artists.
   Several files of the same version: the best copy (duplicate keeper scoring) is used.
3. Otherwise missing (+ "other versions you own").

User decisions (this file is / isn't that track) are stored and win over the matcher.

## Milestones

M8 — Spotify connection + playlist import, M9 — matching + Playlists page,
M10 — export + refresh. Details and acceptance criteria in MILESTONES.md.

## Later (not in v2)

Rekordbox XML export with folders, adding missing tracks to a Beatport cart, syncing
playlists back to Spotify, YouTube/Apple Music/Tidal playlists.
