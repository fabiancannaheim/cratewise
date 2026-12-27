# Plan: share my library with friends (M35)

Status: **accepted** (2026-12-27, D-070). F1 to F6 are built. Asked for by the user.
Only facts about songs are shared, never audio.

## 1. What the user gets

- **S1 A file to send.** "Share my library" makes one file. A friend opens it in Cratewise and can browse,
  search, filter and sort it.
- **S2 A shared folder.** Instead, pick a folder synced by kDrive, Dropbox or similar. Cratewise keeps my file
  there up to date and picks up the files of friends. No server, no accounts.
- **S3 Friends.** Each friend with name, number of songs and last update; rename, remove.
- **S4 Compare.** We both have it, only they have it, only I have it.
- **S5 Shopping list.** Put a friend's song on it.

Not now: audio, covers, waveforms, live server, accounts, chat.

## 2. What is in the file

Exactly these, nothing else. A new column in the database never gets in by itself.

| About each song | About the file |
|---|---|
| artist, title, mix, album, label, year, genres, BPM, key, energy, length, format (e.g. FLAC), ISRC (see section 9) | format version, a random id, the name I choose, date of this update, a running number, number of songs, chosen playlists (name, order of songs) |

Never: paths, file names, comments, dates of files or when I got a song, history, quality findings, moods and
own notes, settings, keys, the computer's or account's name.

Four leaks that a list of fields alone does not stop:

- **Titles that come from the file name.** Without tags, Cratewise reads artist and title from the name of
  the file. Such songs are **left out** until title and artist come from a tag, an online match or the user.
  The preview says how many and lists them.
- **The order of the songs** would show when I got them. The file is sorted by artist and title.
- **Copies.** One entry per recording, the best copy. Songs in quarantine, missing or in a
  folder that is switched off are not in it.
- **Playlists** hold only songs that are in the file. Their names are free text, so each is ticked by hand.

Text inside tags is shared as it is: if a tag itself holds a private note in the title, it is in the file.
That is why the preview can be searched, song by song.

Values found online may go along: label, year and the like come from MusicBrainz and from the monthly Discogs
data, which is free to pass on (D-048).

## 3. The format

`<my name>.cratewise-share`: compressed plain text, one JSON object per line. First a header, then songs,
then playlists, last a line with the counts and a checksum over everything before it.

- **Half a file is recognised:** the last line is missing or the checksum is wrong.
- **Never written half:** first under a temporary name in the same folder, then renamed. The sync program can still
  deliver half a file, which is what the checksum is for.
- **Version:** the main number goes up when an older Cratewise could misread the file. It then says
  "This file needs a newer Cratewise". Unknown extra fields are ignored.
- **Not signed.** Whoever can write in the shared folder can also replace a friend's file there. Worst case:
  a wrong song list. The page says so in one sentence.

## 4. Friends' files are not trusted

- Limits before and while reading: 50 MB packed, 300 MB unpacked, 200,000 songs, 500 letters per text,
  1,000 playlists. Reading stops at the limit, so a small file that unpacks to a huge one does no harm.
- Every value is checked for type and range. A bad value (a tempo of 90,000) is dropped, a bad line rejects
  the file. Control and direction-changing characters are removed. Text is only ever shown as text; links are never taken
  from the file but made by us.
- The new version is read completely, then swapped in with one step. If anything is wrong, the last
  good one stays and the friend's card says what happened and since when.

## 5. The shared folder

- **Off by default.** Turning it on is: choose the folder, see the preview, confirm.
- **My file** is written again after a scan, an analysis or edits, at most every 10 minutes and only if something
  changed.
- **Friends' files** are looked for at the start, every 5 minutes while Cratewise is open, and with "Look now". Cloud
  and network folders don't report changes reliably, so it looks itself. As these files are small, one
  that is only online is fetched. Nothing else in the folder is opened.
- **New friend in the folder:** shown as "found", added with one click. Not added by itself.
- **Same friend twice** (a "conflicted copy" by the sync program): the higher running number counts.
- **Folder not reachable:** said on the page; everything already loaded still works.
- **A friend's file is gone:** the last version stays, marked "no longer shared"; I can remove it.
- **Stop sharing:** removes my file, after checking that it is mine, and says that friends, and the trash of the
  cloud service, may still have a copy. If the folder can't be reached, it says so and tries again at the next start.

## 6. In the program

**Storage** (one migration): `friends`, `friend_tracks` with its own search index, `friend_playlists`,
`friend_playlist_items`, `wishlist`, `share_settings`. Own tables, so no existing page, number, duplicate
search or export can pick up a friend's song by mistake. Reading runs as a job. The daily backup
grows with every friend; how much is measured in step F2.

**Comparing** uses the playlist matching (`match_item`): same ISRC, else artist, title, mix and length.
Its groups become: *both* (also "you have another edit"), *only they* (with a note if I own another version),
*only I*, and *not sure*. It has been used for playlists, never for 50,000 against 50,000 songs. So it runs as a
job, its result is kept, and it is done again when one of the libraries has changed.

**Shopping list.** Today it exists only per Spotify playlist, worked out on the spot. A friend's song needs a list that
lasts: `wishlist`, with Beatport and Bandcamp search links as now. A song I have since got is marked.
Later, missing playlist songs and upgrades (M21) can go on the same list.

**Screen.**
- "Friends" in the menu. One card per friend: name, songs, last update, "38 % in common".
- A friend's library is the Library table without play, menus for editing, selection for clean-up or export. A coloured band with
  their name stays on top at all times. The one action per row is "Add to shopping list".
- Switch: All · Only they · Both · Only I · Not sure. Genre names are shown as theirs, filter included.
- "Share my library" leads through three steps: what is shared (genres on or off, playlists, none ticked), the
  preview (every field, songs to search in, what is left out), send a file or choose a folder.

The server refuses play, edit, quarantine and export for friends' songs by not having them: their ids
belong to other tables and other addresses.

## 7. Steps

| Step | What | Done when |
|---|---|---|
| F1 | Writing the file, the preview data, the privacy test | the test in section 8 passes; no page yet |
| F2 | Reading, checks, storage, job | broken, cut off, too big and newer files each give a clear message and change nothing |
| F3 | Friends page and a friend's library | 50,000 songs scroll, search and sort as fast as my own |
| F4 | "Share my library" with preview, send and open a file | two installs exchange a file both ways |
| F5 | Shared folder: update, look, stop | the same by folder; stopping removes the file |
| F6 | Compare and shopping list | 50,000 against 50,000 runs in the background; time measured and written down: 24 s on the user's PC, other pages waited 0.15 s at most |

One pull request per step or two; F4 is the first that is useful to the user.

## 8. Proof

- **Privacy test:** every text column of every table is filled with its own marker word, then the library is
  exported in every way. Only markers of allowed fields may be in the unpacked file, and its fields must
  be exactly the list in section 2. A column added later is covered without touching the test.
- **Two installs:** two programs with separate data folders exchange libraries by file and by a common folder,
  update, stop. Made-up libraries only.
- **Damage:** the file cut at many places, single bytes changed, wrong types, unpacking to a huge size, newer version.
- **Speed:** the existing 50,000-song test, repeated on a friend's library.
- **User test:** a real exchange with a friend over kDrive.

## 9. Decided by the user (2026-12-27): all three as proposed

1. **ISRC.** It is the public number of a recording, printed in shops and databases. With it, "we both have it"
   is right more often. It wasn't on the user's list. Proposal: share it.
2. **Songs named only by their file name.** Proposal: leave them out, as above. The other way is to share them with the
   artist and title read from the file name, which shows part of the file name.
3. **Order.** Proposal: after the hot cues (M34).
