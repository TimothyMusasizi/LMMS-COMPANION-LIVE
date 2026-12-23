import random
import mido

CHORD_VOICINGS = {
    "maj": [0, 4, 7],
    "min": [0, 3, 7],
    "maj7": [0, 4, 7, 11],
    "m7": [0, 3, 7, 10],
    "7": [0, 4, 7, 10],
    "sus4": [0, 5, 7],
    "sus2": [0, 2, 7],
    "dim": [0, 3, 6],
}

class SmartAccompanist:
    def __init__(self, ppqn=24, beats_per_bar=4, strings_ch=3, bass_ch=4):
        self.ppqn = ppqn
        self.beats_per_bar = beats_per_bar
        self.ticks_per_bar = ppqn * beats_per_bar
        self.strings_ch = strings_ch
        self.bass_ch = bass_ch

    def generate_accompaniment(self, analysis, agility=5):
        progression = analysis.get("progression", [])
        mood = analysis.get("mood", "Bright / Major")
        total_beats = analysis.get("total_beats", 4)
        if not progression:
            return None

        agility = max(1, min(10, int(agility)))
        events_by_tick = {}
        total_ticks = total_beats * self.ppqn
        num_bars = max(1, total_beats // self.beats_per_bar)

        if "Minor" in mood:
            base_str_vel = 68
            base_bass_vel = 85
        elif "Ambient" in mood:
            base_str_vel = 62
            base_bass_vel = 78
        else:
            base_str_vel = 76
            base_bass_vel = 95

        num_chords = len(progression)
        for idx, chord_info in enumerate(progression):
            start_beat = chord_info.get("start_beat", 0)
            dur_beats = chord_info.get("duration_beats", 4)
            start_tick = start_beat * self.ppqn
            dur_ticks = dur_beats * self.ppqn

            root_pc = chord_info.get("root")
            quality = chord_info.get("quality", "maj")

            if root_pc is None or quality == "rest":
                continue

            next_chord = progression[(idx + 1) % num_chords]
            next_root_pc = next_chord.get("root") if next_chord.get("root") is not None else root_pc

            intervals = CHORD_VOICINGS.get(quality, [0, 4, 7, 12])

            bass_root = 36 + root_pc
            if bass_root > 45:
                bass_root -= 12

            str_root = 60 + root_pc
            if str_root > 69:
                str_root -= 12

            self._write_bass_segment(
                events_by_tick, start_tick, dur_ticks, dur_beats,
                bass_root, next_root_pc, intervals, agility, base_bass_vel
            )

            self._write_strings_segment(
                events_by_tick, start_tick, dur_ticks, dur_beats,
                str_root, intervals, agility, base_str_vel
            )

        return {
            "name": f"AI Accompaniment (Agility {agility}/10 | {mood})",
            "events": events_by_tick,
            "total_ticks": total_ticks,
            "bars": num_bars,
            "loop": True,
            "next": None
        }

    def _add_note(self, events_by_tick, start_tick, duration_ticks, channel, note, velocity):
        note = max(24, min(108, int(note)))
        vel = max(20, min(127, int(velocity)))
        end_tick = start_tick + max(1, int(duration_ticks))

        events_by_tick.setdefault(start_tick, []).append(
            mido.Message("note_on", channel=channel, note=note, velocity=vel)
        )
        events_by_tick.setdefault(end_tick, []).append(
            mido.Message("note_off", channel=channel, note=note, velocity=0)
        )

    def _write_bass_segment(self, events, start_tick, dur_ticks, dur_beats, root, next_root_pc, intervals, agility, vel):
        fifth = root + intervals[2] if len(intervals) > 2 else root + 7
        octave = root + 12

        next_bass = 36 + next_root_pc
        if next_bass > 45:
            next_bass -= 12
        approach = next_bass - 1 if abs(next_bass - root) > 2 else fifth

        if agility <= 3:
            # Sustained bass across the entire merged chord duration (whether 2, 4, or 8 beats!)
            self._add_note(events, start_tick, dur_ticks - 2, self.bass_ch, root, vel)

        elif agility <= 7:
            if dur_beats <= 2:
                # 2-beat chord: Root on beat 1, fifth/approach on beat 2
                self._add_note(events, start_tick, self.ppqn - 2, self.bass_ch, root, vel)
                self._add_note(events, start_tick + self.ppqn, self.ppqn - 2, self.bass_ch, approach, vel - 8)
            else:
                # 4+ beat chord: Groove with sustained foundation & pickup on final beat
                self._add_note(events, start_tick, self.ppqn + 8, self.bass_ch, root, vel)
                self._add_note(events, start_tick + int(self.ppqn * 1.5), self.ppqn // 2, self.bass_ch, fifth, vel - 10)
                self._add_note(events, start_tick + (self.ppqn * 2), dur_ticks - (self.ppqn * 3) - 2, self.bass_ch, root, vel - 5)
                self._add_note(events, start_tick + dur_ticks - self.ppqn, self.ppqn - 2, self.bass_ch, approach, vel - 8)

        else:
            # High Agility (8-10): Active 8th-note groove scaled dynamically to dur_ticks
            half_beat = self.ppqn // 2
            num_steps = max(1, dur_ticks // half_beat)
            motif = [root, octave, fifth, root, root + intervals[1], fifth, octave - 2, approach]
            for s in range(num_steps):
                note = motif[s % len(motif)]
                v = vel if s % 2 == 0 else vel - 10
                self._add_note(events, start_tick + (s * half_beat), half_beat - 1, self.bass_ch, note, v)

    def _write_strings_segment(self, events, start_tick, dur_ticks, dur_beats, root, intervals, agility, vel):
        chord_notes = [root + iv for iv in intervals[:3]]
        if len(intervals) > 3:
            chord_notes.append(root + intervals[3])

        if agility <= 3:
            # Lush sustained pad held smoothly across the ENTIRE merged duration (no mid-chord retrigger!)
            for idx, n in enumerate(chord_notes):
                v = vel if idx == 0 else vel - 6
                self._add_note(events, start_tick, dur_ticks - 2, self.strings_ch, n, v)

        elif agility <= 6:
            if dur_beats <= 2:
                # 2-beat chord: Single warm chord hold
                for n in chord_notes[:3]:
                    self._add_note(events, start_tick, dur_ticks - 2, self.strings_ch, n, vel)
            else:
                # 4+ beat chord: Hold base voicing for first half, smoothly invert on second half
                half_dur = dur_ticks // 2
                for n in chord_notes[:3]:
                    self._add_note(events, start_tick, half_dur - 2, self.strings_ch, n, vel)

                inverted = [chord_notes[1], chord_notes[2], chord_notes[0] + 12]
                if len(chord_notes) > 3:
                    inverted.append(chord_notes[3])
                for n in inverted:
                    self._add_note(events, start_tick + half_dur, (dur_ticks - half_dur) - 2, self.strings_ch, n, vel - 4)

        else:
            # High Agility (7-10): Continuous 8th-note arpeggiated wave across dur_ticks
            step = self.ppqn // 2
            arp_pool = chord_notes + [chord_notes[0] + 12, chord_notes[1] + 12]
            num_steps = max(1, dur_ticks // step)

            for s in range(num_steps):
                if s < num_steps // 2:
                    note = arp_pool[s % len(arp_pool)]
                else:
                    note = arp_pool[(num_steps - s) % len(arp_pool)]

                if agility >= 9 and s in (3, 7) and random.random() > 0.4:
                    note += 2

                accent = vel + 6 if s % 2 == 0 else vel - 8
                self._add_note(events, start_tick + (s * step), step + 4, self.strings_ch, note, accent)
