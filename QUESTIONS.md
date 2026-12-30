# Questions for you

Things I decided while you were away. Each has a default that is already in place, so nothing
is waiting. Tell me the number and what you prefer if you want one changed.

## 1. Where do the visualizations live?

- **a) In the Library, connected to the list (chosen).** The Library has three views: *List*,
  *Split* (charts above the list) and *Explore* (charts fill the page). Every chart is a filter:
  select 122–126 BPM and the key wheel, genres, years and list all follow.
- b) Only on a page of their own, separate from the list.

## 2. Which view does the Library open with?

- **a) Split the first time, then whatever you used last (chosen).** You asked for an app that
  invites people to explore, so the charts are visible from the start.
- b) Always the plain list.

## 3. What is Overview for, now that the Library has charts?

- **a) Health and what to do next, plus how the collection grew (chosen).** Its charts open the
  Library with that filter.
- b) Remove Overview.

## 4. How much does the Library table show?

- **a) All default columns at 1440 px, plus a small waveform per track (chosen).** Dense, like
  DJ software. You can hide columns with the button at the top right.
- b) Fewer columns, calmer look. The design critic would have liked this more.

## 5. Duplicates: what does a card show?

- **a) Only what differs, with everything equal in one line below (chosen).** About three songs
  fit on the screen instead of one.
- b) Every detail for every copy, as before.

## 6. Where does the app install on Windows?

- **a) `%LOCALAPPDATA%\Programs\Cratewise` (chosen).** The place for apps without administrator
  rights. The usual default would have been the folder your library data is in.
- b) Program Files, with an administrator question at every update.

## 7. When does a version reach you and others?

- **a) A tag builds everything as a draft; you press "Publish" on GitHub (chosen).** Nothing goes
  out by accident. Updates inside the app also need a key only you create (docs/SIGNING.md).
- b) Publish on its own as soon as the build works.

## 8. USB export: what if the player can't play a file (FLAC, ALAC)?

- **a) Use another copy of the same song when there is one, else leave it out; both are listed
  (chosen).**
- b) Always ask. c) Convert to AIFF or WAV (not planned in M18).

## 9. USB export: what happens to tracks that are no longer in a playlist?

- **a) They leave the stick at the next export; the dialog says how many before you start
  (chosen).** Files you put on the stick yourself are never touched.
- b) Keep everything until the stick is full.

## 10. USB export: which sticks?

- **a) FAT32 (and HFS+) only, never one Rekordbox wrote to (chosen).** The XDJ-1000MK2 can't read
  exFAT and NTFS, so writing them would only disappoint at the club.
- b) Write to any stick, with a warning.

## 11. Sound models: how should the song map look when it is arranged by sound?

- **a) A second arrangement of the song map in Explore, one click away; the dots fly over
  (chosen).** One map to learn, and all filters work on both.
- b) A page of its own. c) Replace the tempo and energy map.

## 12. Sound models: may they set genres on their own?

- **a) No, they only suggest; you answer on Review (chosen).** They are often right, not always.
- b) Yes, for tracks without any genre. c) No suggestions at all.

## 13. Discogs: how do its facts get into your library?

- **a) Cratewise reads Discogs' free monthly data once, about 11 GB, and keeps what fits your
  tracks (chosen).** No account, allowed to be kept for good, nothing about your music is sent.
- b) Ask Discogs about each track. Quick for a few tracks, but the answers may only be shown for 6
  hours.

## 14. Discogs: may its styles set genres?

- **a) Yes, for tracks without a genre, or a finer one below a broad file tag such as
  "Electronic" (chosen, as in the plan).** Never where you chose the genre yourself.
- b) Only suggest them on Review.

## 15. Moods: which labels, and what do they mean?

- **a) The lists from the plan (chosen).** Mood: warm, dark, euphoric, melancholic, dreamy, hypnotic,
  groovy, uplifting, tense. Time: morning, day, sunset, evening, night, late night. Set role:
  opener, warm-up, build, peak, cool-down, closing, tool. You can change all of them in Settings.
- The rules, in words: *peak* = high energy, intense, party, fast. *Opener* = calm, low energy,
  slow. *Late night* = dark, deep, no voice. *Morning* = calm, bright, relaxing. *Sunset* =
  dreamy, melodic, romantic. *Tool* = no voice, little melody. Tell me which ones feel wrong.

## 16. Moods: are guesses shown right away?

- **a) Yes, dashed, and filters use them (chosen).** Useful from the first minute.
- b) Only after you confirm each one.

## 17. AI fact search: which facts?

- **a) Label, catalogue number and year (chosen).** Cratewise has a place for these.
- b) Also remixer, producer credits, samples and background. Needs new fields first.

## 18. AI fact search: which model?

- **a) Claude Haiku 5.5, about 2 cents per track (chosen, as in the plan).** Nearly all of that is the
  web search, not the model.
- b) A stronger model. Several times dearer per track; worth it only if a) finds too little.

No paid question was asked while building. To try it: Settings → AI fact search, your own Anthropic
key, then select about 10 tracks in the library → right-click → Ask AI. That costs about 20 cents.

## 19. Proof: worked out when you open it, or for every track in advance?

- **a) When you open it (chosen).** A few seconds of waiting, but nothing to analyze again.
- b) For every track. Then the list could be filtered by "how sure", at the price of decoding the
  whole library once more.

## 20. Can a track be in one of your playlists twice?

- **a) No (chosen).** Adding it again tells you it is already in.
- b) Yes, for example to play a tool twice in a set.

## 21. Tidy folders: how are the folders inside the main one named?

- **a) By the year you got the file (chosen).** Never changes, needs no tags. Genre, mood and
  playlists are found in Cratewise, not in folders.
- b) By artist or genre. Nicer to browse in Explorer, but files would have to move again whenever a
  genre is corrected.

## 22. Club check: when are tracks read again that were analysed before it existed?

- **a) Only when you ask (chosen).** Per playlist, or all in Settings. New tracks are checked anyway.
- b) With the next analysis. Nothing to think about, but it keeps the PC busy as long as the first one.

## 23. Where do the pages for producers live?

- **a) One menu item "Studio" (chosen).** First "My track against references", later the arrangement map, versions and loops.
- b) Hidden under Playlists or only in Ctrl+K. A shorter menu, but nobody would find it.

## 24. How does Cratewise know which files are versions of one track?

- **a) By their names (chosen).** "Night Bus v3", "Night Bus final 2" and "Night Bus 2026-12-01" are one track.
- b) By listening to all of them. Works with any names, but takes a few seconds per file for the whole folder.

## 25. Upgrades: what happens to a song you don't want to swap?

- **a) Leave it unticked (chosen).** It stays in the list, and nothing more to learn.
- b) A "Keep for now" button that hides it. A shorter list, but one more list of hidden songs to look after.

## 26. Sharing the landscape: a file or a link?

- **a) A file (chosen).** Nothing leaves the computer until the user sends it. Phones often don't open such a file properly from a chat.
- b) A link. Opens everywhere with one tap, but the page has to lie on a website, where everyone with the link sees it, and somebody has to look after that place.

## 27. Do genres from Discogs count on their own, or only as suggestions?

**Answered (2026-12-30): both layers, D-128.** They keep filling gaps, but marked as borrowed; the user's own word goes first, and the public one always stays beside it.

Measured against the yardstick (190 songs with an answer in the tree). 71 of them show a genre that came from Discogs on its own. The user's own word is among the shown genres for 30, for 16 it is only wider or narrower, for 25 it is a different genre.

- **a) They keep counting on their own (as it is; the user's rule from the brief).** More songs have an exact genre, but about one in three of these songs shows a wrong one.
- b) Only suggestions. Of the 71 songs, none would show a genre that contradicts the user, 54 would show a wider or narrower one from the file ("Electronic"), 17 none until the user answers. The 30 right ones would have to be confirmed.

## 28. Imported Spotify playlists: how long are they kept?

**Answered (2026-12-30): b)**, "at least if that is what spotify requires us to do". Next: read the appendix on data protection, then build it.

Spotify's rules were read again on 2026-12-30 ([policy](https://developer.spotify.com/policy), the version valid from 7 January 2027; [terms](https://developer.spotify.com/terms), 8 December 2026; the terms only up to section VIII, the appendix on data protection not yet).

- Its content may be stored only as long as it is needed, not for good (terms IV.3.1), and a person's data must go within five days after they disconnect (policy I.1). Today "Disconnect" removes only the login; imported playlists stay until the user deletes them.
- Analysing its content is forbidden "for any purpose" (III.13), and so is feeding it to AI (III.14). Matching a playlist with one's own files isn't mentioned by name: neither allowed nor forbidden outright.
- Moving the user's own playlists to another service at their wish is allowed (III.9).

Nothing is changed yet, because a change would take something away:

- **a) As it is (for now).** Playlists stay after disconnecting. That doesn't fit the five-day rule.
- b) Disconnecting also deletes what was imported from Spotify, after saying so and offering "Make my own" first. Own playlists and the answers about matches stay. Proposed.
- c) No connection to Spotify at all: only the file with one's own data that Spotify sends on request. Safest, but no "Refresh" any more.
