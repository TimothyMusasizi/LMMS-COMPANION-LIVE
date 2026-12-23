# Architecture

## Runtime flow

```text
MIDI controller
      |
      v
Companion_In (Mido / python-rtmidi)
      |
      v
OfflineMusicAnalyzer
      |  note pairing, BPM estimation, harmony windows
      v
Harmony and mood analysis
      |
      v
SmartAccompanist
      |  bass and strings event generation
      v
SectionLooper
      |  24-PPQN internal clock/events
      v
Companion_Out
      |
      v
LMMS / PipeWire
```

## Looper

`SectionLooper` owns:

- Virtual MIDI input/output ports
- Configuration loading
- MIDI section preloading
- Terminal keyboard input
- Recording state
- Bar and beat clock generation
- Section queue and transition state
- Generated-section export

The engine runs on a single 24-PPQN pulse loop. Every tick sends a MIDI clock pulse. Bar, beat, section, and MIDI event boundaries are derived from `global_tick` and `section_tick`.

## Analyzer

`OfflineMusicAnalyzer` converts raw `note_on` and `note_off` events into complete note intervals. It then:

1. Estimates a dominant beat duration.
2. Divides the performance into 2-beat windows.
3. Scores 12-root chord templates against weighted pitch-class overlap.
4. Merges adjacent identical chords.
5. Calculates a broad mood label.

BPM detection is heuristic and intentionally lightweight; it is not intended to replace a music transcription system.

## Accompanist

`SmartAccompanist` translates merged chord segments into MIDI events:

- Channel 5: bass/groove patterns
- Channel 4: sustained pads or arpeggios
- Internal timing: 24 PPQN
- Export timing: 480 PPQN

Agility is clamped to 1–10 and selects simple, moderate, or active patterns.

## MIDI export

Generated sections remain in memory under key `9`. Saving a section:

1. Converts internal ticks from 24 PPQN to 480 PPQN.
2. Adds BPM tempo metadata.
3. Sorts note-off events before note-on events at each tick.
4. Saves a standard MIDI file.
5. Rebinds the active section without requiring a reload.

## Configuration contract

Each section entry requires:

- `name`: display name
- `file`: MIDI source or export destination

Optional fields:

- `loop`: default `true`
- `next`: key to activate after a non-looping section completes

## Threading model

- Main thread: clock and section engine
- Daemon thread: MIDI input capture
- Daemon thread: terminal keyboard input

Because terminal state, recording state, and engine state are shared, state changes are intentionally small and non-blocking. The current implementation does not use a lock around every shared variable; this is acceptable for the existing coarse-grained workflow but may need synchronization if expanded to a GUI or concurrent API.
