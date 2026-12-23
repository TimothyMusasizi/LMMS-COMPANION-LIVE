import numpy as np

NOTE_NAMES = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B']

CHORD_TEMPLATES = {
    "maj": [0, 4, 7],
    "min": [0, 3, 7],
    "maj7": [0, 4, 7, 11],
    "m7": [0, 3, 7, 10],
    "7": [0, 4, 7, 10],
    "sus4": [0, 5, 7],
    "sus2": [0, 2, 7],
    "dim": [0, 3, 6],
}

class OfflineMusicAnalyzer:
    def __init__(self, beats_per_bar=4, quantize_beats=2):
        self.beats_per_bar = beats_per_bar
        self.quantize_beats = quantize_beats  # 2-beat (half-bar) grid resolution

    def analyze_session(self, raw_events):
        notes = self._pair_notes(raw_events)
        if len(notes) < 2:
            return {"error": "Not enough notes captured to analyze."}

        bpm = self._detect_tempo(notes)
        beat_dur = 60.0 / bpm
        slot_dur = beat_dur * self.quantize_beats

        t0 = notes[0]["start"]
        total_duration = max(n["end"] for n in notes) - t0

        # Snap total length to nearest 2-beat grid, then round up to full bars
        raw_slots = max(1, round(total_duration / slot_dur))
        slots_per_bar = max(1, self.beats_per_bar // self.quantize_beats)
        if raw_slots % slots_per_bar != 0:
            raw_slots += (slots_per_bar - (raw_slots % slots_per_bar))

        num_bars = (raw_slots * self.quantize_beats) // self.beats_per_bar
        total_beats = raw_slots * self.quantize_beats

        # 1. Analyze harmony on every 2-beat quantized slot
        raw_progression = []
        for s in range(raw_slots):
            s_start = t0 + (s * slot_dur)
            s_end = s_start + slot_dur
            chord_info = self._analyze_window_harmony(notes, s_start, s_end)
            raw_progression.append({
                "start_beat": s * self.quantize_beats,
                "duration_beats": self.quantize_beats,
                **chord_info
            })

        # 2. Merge adjacent identical chords so 4-beat/8-beat chords hold smoothly!
        merged_progression = self._merge_consecutive_chords(raw_progression)
        mood = self._classify_mood(merged_progression)

        return {
            "bpm": bpm,
            "beats_per_bar": self.beats_per_bar,
            "num_bars": num_bars,
            "total_beats": total_beats,
            "mood": mood,
            "progression": merged_progression,
            "notes": notes,
            "t0": t0
        }

    def _merge_consecutive_chords(self, slots):
        """Fuses consecutive slots with the same chord into one continuous duration."""
        if not slots:
            return []
        merged = [dict(slots[0])]
        for current in slots[1:]:
            prev = merged[-1]
            if current["root"] == prev["root"] and current["quality"] == prev["quality"]:
                prev["duration_beats"] += current["duration_beats"]
                # Keep union of detected tones
                for tone in current["detected_tones"]:
                    if tone not in prev["detected_tones"]:
                        prev["detected_tones"].append(tone)
            else:
                merged.append(dict(current))
        return merged

    def _pair_notes(self, raw_events):
        active = {}
        completed = []
        last_time = raw_events[-1]["time"] if raw_events else 0.0

        for ev in raw_events:
            n = ev["note"]
            t = ev["time"]
            if ev["type"] == "note_on" and ev["vel"] > 0:
                if n not in active:
                    active[n] = (t, ev["vel"])
            elif ev["type"] == "note_off" or (ev["type"] == "note_on" and ev["vel"] == 0):
                if n in active:
                    start_t, vel = active.pop(n)
                    dur = max(0.05, t - start_t)
                    completed.append({"note": n, "start": start_t, "end": t, "dur": dur, "vel": vel})

        for n, (start_t, vel) in active.items():
            dur = max(0.1, last_time - start_t)
            completed.append({"note": n, "start": start_t, "end": last_time, "dur": dur, "vel": vel})

        completed.sort(key=lambda x: x["start"])
        return completed

    def _detect_tempo(self, notes):
        onsets = []
        for n in notes:
            if not onsets or (n["start"] - onsets[-1]) > 0.045:
                onsets.append(n["start"])

        if len(onsets) < 2:
            return 100

        iois = np.diff(onsets)
        valid_iois = [dt for dt in iois if 0.12 <= dt <= 3.5]
        if not valid_iois:
            return 100

        beat_candidates = []
        for dt in valid_iois:
            val = dt
            while val > 0.92:
                val /= 2.0
            while val < 0.38:
                val *= 2.0
            beat_candidates.append(val)

        hist, bin_edges = np.histogram(beat_candidates, bins=16, range=(0.38, 0.92))
        best_bin = int(np.argmax(hist))
        in_bin = [
            x for x in beat_candidates
            if bin_edges[best_bin] <= x <= bin_edges[best_bin + 1]
        ]
        avg_beat = float(np.mean(in_bin)) if in_bin else float(np.median(beat_candidates))
        return int(round(60.0 / avg_beat))

    def _analyze_window_harmony(self, notes, w_start, w_end):
        pc_weights = np.zeros(12)
        lowest_note = 128
        bass_pc = None

        for n in notes:
            overlap = min(n["end"], w_end) - max(n["start"], w_start)
            if overlap > 0.02:
                weight = overlap * (n["vel"] / 100.0)
                if w_start - 0.05 <= n["start"] <= w_end:
                    weight *= 1.25
                pc = n["note"] % 12
                pc_weights[pc] += weight
                if n["note"] < lowest_note and overlap > 0.12:
                    lowest_note = n["note"]
                    bass_pc = pc

        if np.sum(pc_weights) == 0:
            return {"chord": "N.C.", "root": None, "quality": "rest", "detected_tones": []}

        best_score = -1.0
        best_root = 0
        best_qual = "maj"

        for root in range(12):
            for qual, intervals in CHORD_TEMPLATES.items():
                chord_pcs = [(root + iv) % 12 for iv in intervals]
                in_chord_weight = sum(pc_weights[pc] for pc in chord_pcs)
                out_chord_weight = sum(pc_weights[pc] for pc in range(12) if pc not in chord_pcs)

                score = in_chord_weight - (0.65 * out_chord_weight)
                if bass_pc == root:
                    score += 0.25 * pc_weights[root]

                if score > best_score:
                    best_score = score
                    best_root = root
                    best_qual = qual

        root_name = NOTE_NAMES[best_root]
        chord_label = f"{root_name}{'' if best_qual == 'maj' else best_qual}"
        active_pcs = [NOTE_NAMES[i] for i in range(12) if pc_weights[i] > 0.05]

        return {
            "chord": chord_label,
            "root": best_root,
            "quality": best_qual,
            "detected_tones": active_pcs
        }

    def _classify_mood(self, progression):
        qualities = [b["quality"] for b in progression if b["quality"] != "rest"]
        if not qualities:
            return "Ambient / Neutral"
        minor_count = sum(1 for q in qualities if q in ("min", "m7", "dim"))
        sus_count = sum(1 for q in qualities if q in ("sus2", "sus4"))
        ratio = minor_count / len(qualities)

        if sus_count >= len(qualities) * 0.5:
            return "Ambient / Suspended"
        elif ratio >= 0.5:
            return "Melancholic / Minor"
        else:
            return "Bright / Major"
