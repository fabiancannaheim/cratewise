# Tests only you can do

Things that need your hardware, your keys or your ears. Everything else about these features
is built and tested. Tick them off or just tell Claude what happened.

| # | What | Needs | Status |
|---|---|---|---|
| 1 | M12 Identify online | AcoustID keys | open |
| 2 | M18 USB stick on the XDJ-1000MK2 | empty FAT32 stick, the player | **two tries froze the player** (2026-12-27); fixed (D-060), third try open |
| 3 | M4 BPM and key against Rekordbox | Rekordbox, about 20 tracks | partly done: 11 tracks on 2026-12-24, BPM 11 of 11 |
| 4 | M9 Playlist matching | one real Spotify playlist | open |
| 5 | The desktop app on your PC (Checkpoint 2) | 10 minutes | open |
| 6 | M13 Sound models | 5 minutes, plus a long analysis | open |
| 7 | M17 Moods | the sound models, 5 minutes | open |
| 8 | M16 AI fact search | an Anthropic key, about 20 cents | open |

**Still open** (2026-12-28), most useful first:
- 40 the parts of a song (does "Drop" end in the right place?), 41 cues from a playlist, 42 "Is it the same song?" with a friend's file
- 49 samples by sound, 50 dragging into Ableton, 51 a kick like in a song, 52 what fits a song, 53 structure for Ableton, 54 tuning and the other new attributes
- 48 swing, pumping and the other measured attributes, 46 the library in 3D and the new attributes (replaces 43), 47 the tone of the kick, 44 upgrades, 45 similar moments
- once, when the PC is free: Filters → "Intro and breaks" → "Find the parts"
- 25 to 27 and 29 to 37, when there is time


1. **Identify online.** Settings → Online services: enter both AcoustID keys, press "Check
   key", switch the three services on. Run "Identify new tracks" on the **test copy**. Report
   how many were accepted, asked and not found, and whether a few accepted ones are right.
   From 1 January 2027 AcoustID refuses lookups without the personal ("user") key. It is free
   for non-commercial use: sign in at https://acoustid.org/api-key and copy it.
2. **USB stick.** ☑ Works on the XDJ-1000MK2 without tags (2026-12-27). At home, not before a gig. Start with a playlist of 2 or 3 tracks, then a bigger one.
   If the player freezes again: switch it off and on, and export the same playlist to the same stick
   (formatted again) with Rekordbox. Does that one work? Then Claude can compare the two. In the app: Playlists → open one with about 20
   tracks → "Export to USB…". Eject it, put it in the XDJ-1000MK2. Is it recognised? Do the
   playlist, covers, waveform, BPM and key show? Does quantize land on the beat, also on a track
   Rekordbox never analysed? Then export another playlist to the same stick and look again.
3. **Rekordbox check.** Compare BPM and key of about 20 tracks.
4. **Real playlist.** Import one, go through the matches. Goal: you agree with 9 of 10.
5. **The desktop app.** Installer: `dist\Cratewise_0.1.0_x64-setup.exe` in the repo folder. It uses
   your real library data (only reading music), so close `cratewise serve` first.
   1. Run the installer. Windows says "unknown publisher" (no certificate yet): More info → Run
      anyway. It must not ask for an administrator.
   2. Start Cratewise from the start menu. Its own window, your library in it, no browser, no
      black window. Was it quick?
   3. Play a track, scrub in the waveform, open the genre map.
   4. Settings → add folder: does the normal Windows folder window open? Cancel it.
   5. Playlists → a link to Spotify opens in your browser. If you like, disconnect and connect
      Spotify again: the app should notice the login by itself.
   6. Start "Find duplicates" and close the window at once: it should ask before it quits.
   7. Move and resize the window, close, start again: same place and size?
   8. Start it a second time while it runs: the first window comes to the front.
   9. Task manager after quitting: nothing named Cratewise is left.
   10. Settings → Apps → uninstall. Install again: is your library still there?
6. **Sound models.**
   1. Settings → Sound models: read the licence, tick the box, Download (29 MB).
   2. "Listen to … tracks". It takes about as long as the first analysis did; pausing is fine.
   3. Library → Explore → "Sound" under the picture (now "Sounds alike"). Do neighbours really sound alike? Click a few.
   4. Load a track you know well. Do the tracks under "Sounds like this" fit?
   5. Review: are the genre suggestions with "sounds like it" mostly right? If more than one in
      four is wrong, tell me: then I raise the limit.
7. **Moods.** After the sound models: Library → Explore, click "Night", then "Closing". Listen to five
   tracks of each. Do they fit? Which label feels wrong most often?
8. **AI fact search.** Settings → AI fact search: switch it on, paste the key, "Check key". Library:
   select about 10 tracks without a label, right-click → Ask AI. On Review: how many answers are
   right, and were "Not confirmed" ones wrong?
9. **Proof.** With headphones: Issues → Fake lossless, open a track → Sound → "Show the proof" →
   "Only above 16 kHz". Then the same with a track you bought as WAV. Is the difference clear? On
   Duplicates try "Hear the difference" with an MP3 and a WAV of the same song.
10. **Own playlists.** Library: filter for a genre and a tempo, Ctrl+A, then P: make a playlist. Drag a
    few tracks. Open a Spotify playlist → "Make my own". Then USB: are the right things ticked?
11. **Tidy folders, on the test copy first.** Folders → "Show what would move". Does the year fit for
    ten files you remember? Move, look at the folder in Explorer, then History → Undo.
12. **Better genres.** Review → Suggest genres. Answer about 30. How many were right, and which reason
    ("this label mostly is", "sounds like yours" …) was wrong most often? Then Overview → What got
    filled: do the numbers fit your impression?
13. **Club check.** Open a playlist → Check for the club → Check now. Listen to every dropout it names
    ("Listen at …"): is it really a fault, or did the producer want it?
14. **Long lists.** Playlists: fold a group, switch to the list, search. Is any page still tiring to scroll?
15. **Switch to the real library**, when you are ready: Settings → Music folders → "Switch…" beside the
    test copy, choose your real folders. The message says how many tracks kept their answers. Look at
    one track you answered on the test copy: is its genre still there?
16. **A suggested order.** Open one of your own playlists → "Suggest an order…" → Peak. Would you play it
    like that? Which transition is wrong, and why? Undo puts the old order back.
17. **Tags on the stick.** ☑ Works on the XDJ-1000MK2 (2026-12-27). USB → tick "With tags" → export. On the
    player: open a playlist, then hold TRACK FILTER for over a second. (Not TAG LIST: that is the player's own list of
    marked songs, manual p. 30 and 31. The stick with tags loads, 2026-12-27.) Are the tags there, and does choosing one filter the list?
18. **The new Review.** Answer about 20 questions with the keyboard only, without reading any help. Where did
    you hesitate? Undo a few (Z). In a group: T, take some out with X, Enter. Settings → Text and spacing: which
    of the three do you keep?
19. **The new Library.** Find a song for a warm-up, hear it, and put it and two others into a playlist. Did you
    miss a column or a detail? Is it right that the music goes on while you move through the list?
20. **The new Overview, Duplicates and Issues.** Overview: drag over 120 to 126 BPM, what happens? Duplicates: settle
    five songs with the keyboard only. Was it always clear which copy stays, and why? Issues: is the first
    problem shown really the one you'd fix first?
21. **Move columns.** Library: drag "Genre" beside the title, then start the program again. Is it still there?
22. **The new Playlists.** Can you tell a warm-up from a peak-time list by its energy bars? Open an imported playlist:
    find a missing song and a song where your file is another edit. Did you look for a button that is now under "…"?
23. **The new Genres.** Open a genre you know well: does the page sound like it (tempo, keys, artists)? Genres →
    Unknown names: answer five. Was the first guess right?
24. **Folders, Activity, Settings.** Folders → "Show what would move": is the picture clear enough to say yes or no?
    Settings: find the text size, and where to connect Spotify, without searching.
25. **Dividers and albums.** Library: drag the line left of the song panel, then double-click it. Is it still as you
    left it after a restart? Run "Look for new music" once, then click an album name in the song panel. Are all your
    songs of it there, in the right order, and none that doesn't belong?
26. **Set cues.** Library: click a song, "Set cues". Play, press 1 to 8 (hot cue A to H) and M (memory point). Do the
    cues sit exactly on the beat you hear? Try a playlist: "…" → "Set cues in these songs", then N for the next song.
27. **Share with a friend.** Friends → "Share my library". Look through the preview: is there anything in it you would not
    want a friend to see? Look at "Left out" too. Send the file to a friend with Cratewise, open theirs. Can you
    find a song in it that you'd like to have?
28. ✔ (2026-12-28: hot cues sit right and play; colours, loop and memory points not reported) **Cues on the player.** Set hot cues A to H, a loop and two memory points for one song in Cratewise, export with "With
    cues" ticked. On the XDJ at home: does the stick load, do the buttons jump exactly to the beat, are the
    colours right, does the loop run, do CUE/LOOP CALL reach the memory points?
29. **Compare with a friend.** Open a friend's file, look at "Only they" and "Not sure". Are the groups right? Put three songs on the
    shopping list and open one on Beatport: is it the right song?
30. **Build a set.** Playlists, "Build a set…": 90 minutes from a genre you play, with your tempo range. Would you play it? Which transitions
    are bad although they aren't marked? Is a marked one fine? Try "Another song here" and "Find a bridge".
31. **Hear the transitions.** In "Build a set", or in one of your own playlists behind "…". Do the kicks lie on each other with your real songs?
    Is 16 bars a good start? Do the moments where it goes over make sense, and does it use your "Outro" and "Intro" cues?
32. **The parts of a song.** Open "Set cues" for five songs you know well. Are the breaks and drops under the waveform where you'd put them?
    Which song is wrong, and what is it really? Do the suggested cues help? Then "Hear the transitions": do they sound better than before?
33. **Find songs by their parts.** Library → Filters → "Intro and breaks" → "Find the parts" (reads every song once more, let it run). Then: intro 32+ bars.
    Are these really songs you can mix into slowly? Which one doesn't belong?
34. **My track against references.** Studio → choose a bounce of your own track → add two or three songs whose sound you like → play, and switch
    with the keys 1 to 4. Do you hear what the sentences under "What differs" say? Is something obvious missing?
35. **A loop for the studio.** Set cues → choose a cue → Loop 16 beats → "Save loop as WAV…" → a folder of samples. Drag it into Ableton Live. Does it
    run in time and without a click when it repeats? Is the name useful in Live's browser?
36. **Versions of a track.** Studio → "Its versions" → the folder with your bounces → a track with two or more. Are the right files together? Is
    what it says about the changes true, and does switching with 1 and 2 stay in step? Write a note and look at it after your next bounce.
37. **Where does someone sing?** (Needed before Cratewise can warn about two clashing vocals.) Name five songs of yours with vocals and write down
    roughly from when to when someone sings, for example "1:02 to 1:30, 2:45 to 3:20".
38. ✔ (2026-12-28, works) **A song longer than 10 minutes on the stick.** Export a playlist with one. On the XDJ: are there beat lines after 10:00, does the waveform fit
    what you hear, and does quantize work there?
39. ✔ (2026-12-28, works) **Wider genres on the stick.** Export with "With tags". On the XDJ: open a playlist, hold TRACK FILTER, choose "House". Do Deep House and Tech
    House songs come too? Is the list of genres still easy to use?
40. **The parts of a song, second try.** "Set cues" for five songs you know: does "Drop" now end where you would say it does? Is "Build-up" where it
    builds up? Say which song and where it is wrong.
41. **Cues from a playlist.** Open a playlist, click a song, "Set cues", then "Next song" through the list. Is anything still in the way?
42. **Is it the same song?** (Needs a friend's file.) Friends → a friend → "Not sure": listen to your copy and answer. Is it clear what is asked, and
    are the suggestions sensible?
43. **The new Overview.** Look at the landscape with your own songs: do you see at once where your music sits? Choose a genre under it, play a song, scroll
    down slowly, point at a genre in the rings. Is anything too much or too slow? (✔ 2026-12-28: the key wheel looks better, the page is faster.)
44. **Upgrades.** (Clean up → Upgrades.) Download two or three songs again from Beatport as lossless, into any music folder, then scan and
    analyze. Do they show up under "Ready to swap" with the right old file? Listen to both, swap them, look into a playlist that had the old
    file, then undo once in History. Also: Issues → "Low bitrate" → "Get better copies": are the shop links useful?
45. **Similar moments.** Needs the sound models (Settings) and your songs read once ("Read my songs" in the dialog; let it run overnight). Open "Set
    cues" for a song you know, go to its break, press F. Are the first five songs' moments really like it? Try a drop too, and "Tempo fits".
46. **The library in 3D.** Overview: drag a piece out of the landscape, turn it with the right mouse button, then "Every song" and the views "Mood" and
    "Dance floor". Is it smooth on your PC? Then Library → Filters → "Any character": set "Dark" to 80–100 % and listen to ten songs. Are they dark for your
    library? Try two or three other attributes and say which ones are wrong: those should go.
47. **The tone of the kick.** Studio → your own track against two references → the table "Kick". You know the note of your own kick from Ableton: is it right, or
    at most one note beside it? Try three of your tracks. For the other songs: Filters → "Intro and breaks" → "Find the parts" reads the kick too.
48. **Measured attributes.** Filters → "Intro and breaks" → "Find the parts" (reads them too, best overnight). Then "Any character" → Groove: set "Swing" to 80–100 % and
    listen to five songs, then "Pumping", and Bass → "Rumble". Is it what the name says? Overview: the views "Groove", "Breaks and drops", "Hypnotic or melodic".
49. **Samples.** (Samples in the menu.) Add the Splice and Ableton folders it offers; reading takes about a minute. Move over the stars: do alike sounds lie together? Choose a kick you
    use often → "More like this": are the first five usable instead of it? Look into "Not sure" and "Same sound twice". Which kinds are wrong?
50. **Into Ableton.** Desktop app → Samples → drag a sample from the list onto a drum pad or an audio track in Ableton. Does it land there? Also into an Explorer folder: the original must
    still be in its place.
51. **A kick like in a song.** Samples → "A kick like in a song…" → a song whose kick you love. Are the first five usable instead of it?
52. **What fits a song.** Samples → "What fits a song…" → a bounce of yours. Tempo and key right? Try the first five bass sounds over it: does any clash?
53. **Structure for Ableton.** Studio → "Structure of a song…" → a favourite. Open the new file in your Downloads folder with Live: does it open without a message, are tempo and markers there?
54. **Tuning and the other new attributes.** After "Find the parts": Overview → the picture "Tuning". Is a song you know to be at 432 Hz at -32? "Risers and breaks": are the songs at the far end the ones with the biggest build-ups?
55. **A song as a landscape.** Library → click a song → "Landscape". Click into a break and then into the drop: do the valleys and hills say what you hear? Then "8 bars" while it plays: is it smooth?
56. **A playlist as a flight.** A playlist → the three dots → "See it as a flight" → "Fly through". Do you see where the set changes its mood, and do the red steps really clash?
57. **Anatomy.** After "Find the parts": Overview → "Anatomy", then choose a genre you know well. Is what stands out true? Click an attribute → hear both ends: do you hear the difference?
58. **Your ear.** Review → "Compare songs". Press 1 and 2 to listen, ← or → for the song that is more peak time, ↓ if you can't say. After 30 answers a result appears, from about
    100 it is steady; you can stop and go on at any time. How often does the guess today agree with you, how often what was learned? Do "Most peak time" and "Most warm-up" sound right?
    If it is good: "Use it for all my songs", then look at "Your peak time" in the Library's filters and in the pictures.
59. **Share your landscape.** Overview → "Share". Give it a title and save the "Interactive page": it is in your downloads. Double-click it: does it turn with the mouse and go closer with the wheel? Send it to a
    friend: does it open there, and on a phone? Also save the tall image and look at it in a chat. Is there anything in it that you wouldn't show?
60. **Sort by an attribute.** Library → the columns button at the top right → "Add an attribute…" → for example Swing. Click its name: the most swing comes first. Listen to the first five and the last five
    (click the name again). Does it fit? Which attributes are useful this way, and which are wrong?
61. **Teach any attribute.** Review → "Compare songs": choose one that matters to you, or make your own (for example
    "Sunrise"). After 30 answers: how often does Cratewise agree with you? Which attributes can it learn, and which not?
62. **"Aggressive", second try.** Review → "Compare songs" → Aggressive: without a new answer, the result should now say it is better than the guess. Switch it on, sort the Library by "Aggressive, by your ear", listen to the first ten and the last ten. Is it your order?
63. ✅ (2026-12-29) **The yardstick.** Review → "Yardstick": say the genre of 200 songs by ear, in short sittings (about 1.5 hours in all). Everything about genres is measured with it. Keys: type, Enter, Enter; → 30 seconds on; ↑ borderline; ↓ can't tell; Ctrl+Z back.
64. **Your answers as a file.** Settings → "Your answers" → "Save as a file". Keep the file somewhere safe: with it, tree, answers and yardstick go to the real library later.
65. **The genre games.** ☑ Look chosen: Field for both (2026-12-30). Still open: Genres → "Play with your genres" → "Where does it live?" with "Electronic". Put a few songs between two genres. Does the sentence below say what
    you mean? Were the genres offered the right ones? Were the songs that "sound much the same" right? Then "Odd one out" with Deep House. Was it fun, and was it over too soon or too late?
    Everything can be taken back: "Undo it all", or Genres → Changes.
66. **An AI assistant.** Only if you use one that runs on this computer, such as Claude's desktop app. Settings → AI assistants: read what goes out, switch it on, copy the lines into the assistant's settings, restart it. Ask it for a
    warm-up playlist of 10 slow songs. Does the draft appear on Review? Switch it off again: does it get nothing any more?
67. **What a friend has that suits you.** Friends → a friend → "Only they": the songs that suit your library best come first, with the reason. Are the first 20 more interesting to you than 20 from the middle? Are the reasons right?
68. **My ears and the world.** Genres → Map → "My ears": only the songs you answered for shine. "Compare": where do you and the labels part ways? Click the widest ribbon and listen: is it really your word? Then make a genre of your own, put five songs
    in it, open it and look at "In the world's words": is the suggestion right?
69. **Three new genre maps.** Genres → Map → Glow, Space, Islands, next to Universe and Rings. Fly into House, click songs in the overlap of Deep House and Tech House: do they really sound like both? Drag a song into another genre, then "Undo".
    Which one do you want to keep: one, several or none? Universe stays in any case. Does it run smoothly?
70. **Can you tell them apart?** Genres → "Play with your genres" → "Can you tell them apart?" with Deep House. Was the second genre a sensible one? Does the result match your feeling? Did you miss an answer?
71. **Pack your music.** Genres → find "Pack your music" (Ctrl+K): is the first guess sensible? What did you have to change, and was anything placed wrongly that everybody would place differently? Was it done in ten minutes?
72. **The setup guide.** Ctrl+K → "Setup guide": is it clear what each step is for? Would a friend understand it?
73. **Groove for all songs.** Song info → "Groove, bass and structure" → Measure (about 5 seconds per song, best overnight). Then Overview → Groove: do Slow House and Afro House lie where you hear them?
74. **Your ear.** The new item in the menu: is it clear at once what Answer, Shape, Teach and Test are for? Is the suggestion on top one you'd follow?
75. **Slow songs.** After "Analyze" once: Library, sort by BPM, fastest first. Is anything still shown at double tempo? Is anything now at half tempo that you play fast?
76. **How good are the attributes?** Song info → "Look and listen": open "Dark", "Melodic" and "Syncopation" and hear both ends. Which attributes are clearly wrong for you?
77. **Something's off.** Open a song whose genre feels wrong (Library, panel on the right) → "Something's off": were the genres offered sensible, and was it quick enough to do in passing? The same button is on every genre's page.
78. **Two things in here?** Your ear → Shape → "Two things in here?" with Tech House or Deep House: did one of the four pairs differ in a way you know? After ten songs: did Cratewise hear the border too, and are its suggestions right?
79. **Collect the vibe.** Your ear → Shape → "Collect the vibe": start from a song with a feeling you have no word for. How many of the 30 songs had it? Did the six get better from round to round? Would you rather make it a genre or a playlist?
80. **Wander.** Your ear → Shape → "Wander": of the ten songs, how many were really in the wrong genre? Did "Find out" at the end lead to a sensible answer?
81. **Groove by your ear, and the maps.** Your ear → Teach → Groovy: click "Measure them" (about 7 minutes for 60 songs), then: does "Groovy, to you, means" sound right, and do the songs under "Most" and "Least" fit? 20 to 50 more pairs make it steadier; "Use it for all my songs" if it convinces you (songs without measured rhythm get no value, see 73). Genres → Space: do the genres lie clearly side by side, and is what's inside a genre easy to find on the right?
82. **Over time.** Genres → Map → "Over time" → "Watch it grow": do you recognise what you did, and is it a pleasure to watch? Is "What changed" right?
83. **Beat grids by hand.** Set cues → "Beat grid" (G): take a song whose grid is wrong, "Set the 1 here" at the start, "Fit the tempo to this beat" at the end. Does it fit in between? Does the click sit on the kick, or audibly beside it? Then export: on the XDJ, do quantize, beat sync and a 4-beat loop run right for a song with a moved grid, and for one with two tempos? The first export after this update writes only the changed songs' analysis again.
84. **Import from Rekordbox.** In Rekordbox: File → "Export Collection in xml format", save it into the folder with the copy of your Rekordbox data. Then Playlists → Import… → "Import from Rekordbox…": are the numbers right, and do playlists, cues, loops and grids of a few songs you know sit where they do in Rekordbox (also the colours of the cues)? Then "Undo the import": is all of it gone again?
85. **Backups.** Settings → Backups: is it clear what is in a copy and what isn't? Make a playlist you don't need, "Restore…" the newest copy (the playlist is gone), then restore "before you went back" (it is there again).
86. **The next game.** Your ear shows one suggestion on top, and so does the end of every game: is it the one you would have picked too? Do the songs that "sound like something else" really sound off?
87. **Pack your music, now from the mother genres.** Your ear → "Pack my music": are the bags on top the ones you expected? Is a finer genre in the wrong place, or a bag missing? Try × on one bag, and give a finer genre a bag of its own.
88. **Groovy with your own examples.** Your ear → Teach → Groovy: add five to ten songs you find groovy (slow house too), answer 30 more pairs. Under "Your own examples": do they lie high? Before that, "Measure all songs" (some hours, can run at night), or songs without measured rhythm can't be in the lists.
89. **Songs that may sound wrong.** Open a playlist: are the marked songs really the ones with a fault? "May sound wrong" → "Take out", then Undo. On the USB page: leave them out, export, and look on the player.
90. **The first release.** Install 0.2.0 from the release page over your version: is everything still there (genres, playlists, answers)? Does the README tell somebody who doesn't know Cratewise what it is?
