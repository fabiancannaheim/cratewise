# Tests only you can do

Things that need your hardware, your keys or your ears. Everything else about these features
is built and tested. Tick them off or just tell Claude what happened.

| # | What | Needs | Status |
|---|---|---|---|
| 1 | M12 Identify online | AcoustID keys | open |
| 2 | M18 USB stick on the XDJ-1000MK2 | empty FAT32 stick, the player | open |
| 3 | M4 BPM and key against Rekordbox | Rekordbox, about 20 tracks | partly done: 11 tracks on 2026-12-24, BPM 11 of 11 |
| 4 | M9 Playlist matching | one real Spotify playlist | open |

1. **Identify online.** Settings → Online services: enter both AcoustID keys, press "Check
   key", switch the three services on. Run "Identify new tracks" on the **test copy**. Report
   how many were accepted, asked and not found, and whether a few accepted ones are right.
   From 1 January 2027 AcoustID refuses lookups without the personal ("user") key. It is free
   for non-commercial use: sign in at https://acoustid.org/api-key and copy it.
2. **USB stick.** In PowerShell, in the repo folder:
   `uv run scripts/usb_spike.py --out E:\ "<track1>" "<track2>" "<track3>"` (E: = the stick).
   On the player: is the stick recognised, does the "Cratewise test" playlist show, do the
   tracks play, are BPM and waveform there, does quantize land on the beat?
3. **Rekordbox check.** Compare BPM and key of about 20 tracks.
4. **Real playlist.** Import one, go through the matches. Goal: you agree with 9 of 10.
