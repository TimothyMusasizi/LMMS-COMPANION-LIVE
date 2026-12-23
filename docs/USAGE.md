# Usage Guide

## Initial setup

1. Install and open LMMS.
2. Connect a MIDI keyboard or virtual controller.
3. Install Python dependencies.
4. Start `python3 looper.py`.
5. Connect `Companion_Out` to LMMS.

## Section playback

Press a section key to queue it. If another section is playing, the queued section starts on the next bar boundary. If no section is playing, the requested section starts immediately.

Preloaded sections can loop continuously or transition to another key. Configure this behavior in `song_config.json`.

## Recording and accompaniment

Press `r`, select agility, play a progression, and press `r` again. Capture quality is improved when you:

- Start in a consistent 2-beat or bar grid
- Hold chords clearly
- Avoid rapid ornamental notes
- Use a keyboard with reliable MIDI timing
- Keep the captured performance to a small number of bars

At agility 1–3, the accompaniment is mostly sustained. At agility 4–7, it adds bass movement and chord voicing shifts. At agility 8–10, it uses faster arpeggios and passing-tone activity.

## Saving generated MIDI

After a capture, the program exposes the result at slot `9`. Press `s`, then select a configured slot from `1`–`6`. The generated MIDI is written to that slot's `file` path and becomes immediately playable.

Press `Esc` or `r` to cancel save mode.

## Export format

The exported file uses:

- 480 ticks per quarter note
- One MIDI track
- Detected BPM tempo metadata
- Channels 4 and 5 for accompaniment
- End-of-track padding to the generated section length

## Running bridge mode

`bridge.py` is useful for confirming that virtual ports and MIDI clock routing work before using the full looper. Stop bridge mode before starting `looper.py` because both processes open the same virtual port names.
