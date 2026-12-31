# Changelog

What changed for people who use Cratewise. Versions follow [semver](https://semver.org).

## 0.2.0-beta.2 (31 December 2026)

- **Your own tags:** any word you like, such as "organic", on one song or on many at once (T). Filter by one of
  them or by all, together with genre, tempo and mood. They aren't on the USB stick.
- **Packing your music is clearer:** with fewer bags your biggest genres stay. The questions afterwards say where
  the songs go, and "I don't use this genre" is an answer.
- **"Slow House" is gone.** Its songs are Downtempo now. You can take that back under Genres, "Changes".
- Organic House starts below House only, in new libraries.
- An open dialog can't be covered by the edge of the menu any more.

## 0.2.0-beta.1 (31 December 2026)

The first published version, a beta. Experimental: beat grids by hand and the import from Rekordbox.

- **Pack your music:** Cratewise starts with the mother genres of your library (House, Techno, Hip-Hop …),
  and you go finer where you like. Take away what you don't want.
- **Genre games:** listen and choose. "Where does it live?", "Odd one out", "Two things in here?" and more turn a
  feeling into genres. Cratewise suggests the game that helps most, and every change can be undone.
- **Two layers of genres:** what the world calls a song, and what you call it, side by side or compared.
- **Genre maps:** Universe, Rings, Glow, Space and Islands, and how your genres grew over the years.
- **More than 50 attributes,** from swing to risers, measured from the sound. Teach Cratewise your own by
  comparing songs. A page shows how far each one agrees with your ear.
- **Hot cues, loops and memory points** in the waveform, with suggestions, and on the USB stick.
- **Beat grids by hand:** move the grid, set the first beat, halve or double the tempo.
- **Import from Rekordbox:** playlists, cues, loops and beat grids from its XML export. Rekordbox isn't changed.
- **Build a set** and hear its transitions.
- **Every playlist can be searched,** in any word order and without accents.
- **Songs that may sound wrong are marked in the playlist.** Take them out with one click, or leave them off the stick.
- **Friends:** share a list of your songs (never the music), compare libraries, keep a shopping list.
- **Samples and Studio:** samples sorted by sound, what fits a song, and the structure of a song as an Ableton set.
- **Protect my files** is on from the start: nothing can move until you switch it off.
- **Backups for a year,** with "Restore" in the app and a way back.

- **An app of its own.** Cratewise opens in its own window, with a normal installer. No browser
  tab, no second window. Your library, settings, keys and Spotify login are kept.
- **A new look**, dark and light, made for exploring: every chart in the Library is a filter,
  the song map shows tempo, energy and key of every track, and Explore puts it all on one page.
- **The deck:** the loaded track sits below the list, with its waveform and tracks that mix well.
- **Your own playlists:** make them from the Library (select, then P), drag tracks into order, or copy
  the songs you own out of a Spotify playlist. After a duplicate cleanup they use the copy you kept.
- **Suggest an order:** Cratewise puts a playlist of yours in an order that mixes well: tempo, key, energy,
  sound. Choose a rise, a peak or a wind-down, compare before and after, undo with one click.
- **Select everything a filter shows** with Ctrl+A.
- **Better genres:** for tracks that are only "Electronic", Cratewise compares the album, artist, label
  and sound with the rest of your library and asks on Review.
- **What got filled:** Overview shows how much was missing, what was added and by which source.
- **Club check:** finds dropouts, long silences and bass that disappears in mono. Check a playlist with
  one click; the USB page does it before you export.
- **Made for big libraries:** Review has a tab for each kind of question, and genre questions are answered
  for many tracks at once. Playlists fold, can be searched and sorted, and come as tiles or as a list.
  Long pages keep their filters in view, and Playlists opens much faster.
- **Switch the music folder:** start with a small copy, then switch to your real library in Settings. The
  same files keep your answers, edits and analysis.
- **Tidy folders:** gather your music in one main folder, sorted by the year you got it. You see every
  move first, nothing is overwritten, and one click undoes it.
- **Export to USB,** with its own page: tick playlists, see what fits, and write them
  straight onto a stick for Pioneer players, without Rekordbox. Uses Rekordbox's own beat grids where
  it has them. Exporting again copies only what's new. Sticks written by an earlier test version can
  freeze the player: export to them again before you use them. Long file names are shortened on the stick,
  as Rekordbox does.
- **Tags on the stick:** genre, mood, time of day and set role for the
  player's Track Filter.
- **Safer clean-up:** other copies are only removed while the copy to keep is really there. History shows
  every action, however old, so all of them can be undone.
- **Daily backup:** Cratewise copies its database (your genres, edits, playlists and decisions) once a
  day and keeps older copies in steps.
- **Steadier analysis:** a file that crashes the analysis is left out instead of stopping it, a scan or
  analysis goes on by itself after you closed the app, and moved files aren't analysed again.
- **Cratewise can listen** (optional): download the sound models in Settings, and it hears whether a
  track is calm or intense, dark or bright, with or without voice. "Sounds like this" finds the
  closest tracks you own, and the song map can place everything by sound. All on your computer.
- **Moods, times of day and set roles:** filter for a dark warm-up or a sunset closer. Cratewise
  guesses them from the sound; one click corrects it. The lists are yours to change.
- **Discogs** (optional): fills in missing labels, catalogue numbers, years and genres from Discogs'
  free monthly data. No account needed.
- **Ask AI about missing facts** (optional, costs money): for tracks the free databases don't know, an
  AI searches the web for label, catalogue number and year, with the source. You see the price first,
  set a monthly limit, and accept each answer yourself.
- **See and hear the proof.** Track → Sound → "Show the proof": a picture of the whole track, how
  sure Cratewise is, and a button that plays only the sound above the cutoff. A fake stays almost
  silent there. On Duplicates, "Hear the difference" does it for all copies of a song.
- **Two new checks on Issues:** files that are cut off, and tracks much quieter than the rest, with the
  gain they need.
- Fixed: a file that was being read for a moment, or was loaded in the player, couldn't be moved to
  quarantine on Windows. Cratewise now unloads it and waits a few seconds.
- Fixed: Escape closes a dialog also after you clicked on its text.
- Fixed: genres you set on a copy were not passed on when that copy was cleaned up.
- Settings are saved as you change them.
- Starts about twice as fast, and closes right away.
- Fixed: the light theme was only half applied after a restart.
- Spotify playlists, own genre tree, online identification, review of suggestions and Rekordbox
  export, all built since 0.1.0.

## 0.1.0

Never published. Scan, analysis, duplicates, issues, quarantine with undo.
