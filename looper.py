import os
import sys
import tty
import termios
import select
import json
import time
import threading
import mido
from analyzer import OfflineMusicAnalyzer
from accompanist import SmartAccompanist

class SectionLooper:
    def __init__(self, config_path="song_config.json"):
        self.config_path = os.path.abspath(config_path)
        self.project_dir = os.path.dirname(self.config_path)
        with open(self.config_path, "r") as f:
            self.config = json.load(f)

        self.bpm = self.config.get("bpm", 100)
        self.beats_per_bar = self.config.get("beats_per_bar", 4)
        self.ppqn = 24
        self.ticks_per_bar = self.ppqn * self.beats_per_bar

        self.out_port = mido.open_output("Companion_Out", virtual=True)
        self.in_port = mido.open_input("Companion_In", virtual=True)

        self.sections = {}
        self.active_notes = set()
        self.current_key = None
        self.queued_key = None
        self.section_tick = 0
        self.running = False
        self.paused = False

        # Live Capture, Smart Accompanist & Save State
        self.awaiting_agility = False
        self.awaiting_save_slot = False
        self.selected_agility = 5
        self.recording = False
        self.recorded_events = []
        self.analyzer = OfflineMusicAnalyzer(beats_per_bar=self.beats_per_bar)
        self.accompanist = SmartAccompanist(
            ppqn=self.ppqn,
            beats_per_bar=self.beats_per_bar,
            strings_ch=3,  # LMMS Channel 4
            bass_ch=4      # LMMS Channel 5
        )

        self._preload_sections()

    def _preload_sections(self):
        for key, info in self.config["sections"].items():
            path = info["file"]
            if not os.path.isabs(path):
                path = os.path.join(self.project_dir, path)
            if not os.path.exists(path):
                continue

            mid = mido.MidiFile(path)
            scale = self.ppqn / mid.ticks_per_beat
            events_by_tick = {}
            max_tick = 0

            for track in mid.tracks:
                abs_tick = 0
                for msg in track:
                    abs_tick += msg.time
                    if msg.type in ("note_on", "note_off"):
                        engine_tick = round(abs_tick * scale)
                        events_by_tick.setdefault(engine_tick, []).append(msg)
                        if engine_tick > max_tick:
                            max_tick = engine_tick

            bars = max(1, (max_tick + self.ticks_per_bar - 1) // self.ticks_per_bar)
            total_ticks = bars * self.ticks_per_bar

            self.sections[key] = {
                "name": info["name"],
                "events": events_by_tick,
                "total_ticks": total_ticks,
                "bars": bars,
                "loop": info.get("loop", True),
                "next": info.get("next", None)
            }
            print(f"Loaded [{key}] {info['name']} ({bars} bar(s)) from {path}")

    def _export_section_to_midi(self, section_data, filepath):
        """Exports an in-memory 24-PPQN section dict to a standard 480-PPQN multi-channel .mid file."""
        os.makedirs(os.path.dirname(filepath) or ".", exist_ok=True)
        export_ppqn = 480
        scale = export_ppqn // self.ppqn  # 20x upscaling

        mid = mido.MidiFile(ticks_per_beat=export_ppqn)
        track = mido.MidiTrack()
        mid.tracks.append(track)

        # Embed detected BPM metadata into the MIDI file
        track.append(mido.MetaMessage("set_tempo", tempo=mido.bpm2tempo(self.bpm), time=0))

        flat_events = []
        for tick, msgs in section_data["events"].items():
            scaled_tick = tick * scale
            for msg in msgs:
                flat_events.append((scaled_tick, msg.copy()))

        # Ensure note_offs happen slightly before simultaneous note_ons at the same tick
        flat_events.sort(key=lambda x: (x[0], 0 if x[1].type == "note_off" else 1))

        last_tick = 0
        for abs_tick, msg in flat_events:
            msg.time = abs_tick - last_tick
            track.append(msg)
            last_tick = abs_tick

        # Pad end-of-track to exact bar boundary so LMMS knows full loop length
        total_scaled_ticks = section_data["total_ticks"] * scale
        remaining = max(0, total_scaled_ticks - last_tick)
        track.append(mido.MetaMessage("end_of_track", time=remaining))

        mid.save(filepath)

    def prompt_save_slot(self):
        if "9" not in self.sections:
            print("\r\n[Save] No generated accompaniment in slot [9] yet! Press [r] to record one first.", flush=True)
            return

        self.awaiting_save_slot = True
        slot_list = " | ".join(
            f"[{k}] {info['name']}" for k, info in self.config["sections"].items()
        )
        print(f"\r\n[SAVE] Press target slot key to save & assign ({slot_list}) or [Esc] to cancel:", flush=True)

    def save_to_slot(self, target_key):
        self.awaiting_save_slot = False
        if target_key not in self.config["sections"]:
            print(f"\r\n[Save Cancelled] Key '{target_key}' is not defined in song_config.json.", flush=True)
            return

        slot_cfg = self.config["sections"][target_key]
        filepath = slot_cfg["file"]
        if not os.path.isabs(filepath):
            filepath = os.path.join(self.project_dir, filepath)
        slot_name = slot_cfg["name"]
        ai_sec = self.sections["9"]

        # 1. Write standard .mid file to disk
        self._export_section_to_midi(ai_sec, filepath)

        # 2. Bind into active looper slot immediately with the slot's configured name/loop rules
        self.sections[target_key] = {
            "name": slot_name,
            "events": ai_sec["events"],
            "total_ticks": ai_sec["total_ticks"],
            "bars": ai_sec["bars"],
            "loop": slot_cfg.get("loop", True),
            "next": slot_cfg.get("next", None)
        }

        # 3. Seamlessly switch active key pointer from '9' to the newly saved slot without breaking the bar
        if self.current_key == "9":
            self.current_key = target_key

        print(f"\r\n[SAVED ✔] Exported to '{filepath}' and assigned to [{target_key}] {slot_name} ({ai_sec['bars']} bar(s))!", flush=True)

    def flush_active_notes(self):
        for ch, note in list(self.active_notes):
            self.out_port.send(mido.Message("note_off", channel=ch, note=note, velocity=0))
        self.active_notes.clear()

    def queue_section(self, key):
        if key not in self.sections:
            return
        if self.current_key is None:
            self.current_key = key
            self.section_tick = 0
            print(f"\r\n>>> STARTING [{key}] {self.sections[key]['name']}", flush=True)
        else:
            self.queued_key = key
            print(f"\r\n... Queued [{key}] {self.sections[key]['name']} for next bar ...", flush=True)

    def handle_record_workflow(self):
        if not self.recording and not self.awaiting_agility:
            self.flush_active_notes()
            self.current_key = None
            self.queued_key = None
            self.awaiting_agility = True
            print("\r\n[SETUP] Press Agility Level [1-9, or 0 for 10] to start recording...", flush=True)

        elif self.recording:
            self.recording = False
            print(f"\r\n[STOP ■] Analyzing {len(self.recorded_events)} MIDI events...", flush=True)
            result = self.analyzer.analyze_session(self.recorded_events)

            if "error" in result:
                print(f"\r\n[Analysis Error] {result['error']}", flush=True)
                return

            self.bpm = result["bpm"]
            chord_str = " | ".join(f"{b['chord']} ({b['duration_beats']} beats)" for b in result["progression"])

            print(f"\r\n==========================================", flush=True)
            print(f"\r Detected Tempo : {result['bpm']} BPM ({result['num_bars']} bars)", flush=True)
            print(f"\r Detected Mood  : {result['mood']}", flush=True)
            print(f"\r Chords by Bar  : {chord_str}", flush=True)
            print(f"\r==========================================", flush=True)

            ai_section = self.accompanist.generate_accompaniment(result, agility=self.selected_agility)
            if ai_section:
                self.sections["9"] = ai_section
                self.current_key = "9"
                self.section_tick = 0
                print(f"\r\n>>> PLAYING [9] {ai_section['name']} (Press [s] to save to a section slot)\r\n", flush=True)

    def _start_capture_with_agility(self, agility_level):
        self.selected_agility = agility_level
        self.awaiting_agility = False
        self.recorded_events = []
        self.recording = True
        print(f"\r\n[REC ● | Agility {agility_level}/10] Play your progression now, then press [r] to finish!", flush=True)

    def _midi_input_listener(self):
        for msg in self.in_port:
            if not self.running:
                break
            if self.recording and msg.type in ("note_on", "note_off"):
                self.recorded_events.append({
                    "type": msg.type,
                    "note": msg.note,
                    "vel": msg.velocity,
                    "time": time.perf_counter()
                })

    def _terminal_key_listener(self):
        fd = sys.stdin.fileno()
        old_settings = termios.tcgetattr(fd)
        try:
            tty.setcbreak(fd)
            while self.running:
                if select.select([sys.stdin], [], [], 0.05)[0]:
                    ch = sys.stdin.read(1)

                    if self.awaiting_agility:
                        if ch in "123456789":
                            self._start_capture_with_agility(int(ch))
                        elif ch == "0":
                            self._start_capture_with_agility(10)
                        elif ch in ("r", "R", "\x1b"):
                            self.awaiting_agility = False
                            print("\r\n[Cancelled recording setup]", flush=True)
                        continue

                    if self.awaiting_save_slot:
                        if ch in ("\x1b", "r", "R"):
                            self.awaiting_save_slot = False
                            print("\r\n[Save Cancelled]", flush=True)
                        elif ch in self.config["sections"]:
                            self.save_to_slot(ch)
                        else:
                            self.awaiting_save_slot = False
                            print("\r\n[Save Cancelled]", flush=True)
                        continue

                    if ch in self.sections and not self.recording:
                        self.queue_section(ch)
                    elif ch in ("r", "R"):
                        self.handle_record_workflow()
                    elif ch in ("s", "S") and not self.recording:
                        self.prompt_save_slot()
                    elif ch == "x":
                        self.flush_active_notes()
                        self.current_key = None
                        self.queued_key = None
                        print("\r\n[STOPPED Playback]", flush=True)
                    elif ch == " ":
                        self.paused = not self.paused
                        if self.paused:
                            self.flush_active_notes()
                        print(f"\r\n[{'PAUSED' if self.paused else 'RESUMED'}]", flush=True)
                    elif ch in ("q", "Q", "\x03"):
                        self.running = False
                        break
        finally:
            termios.tcsetattr(fd, termios.TCSADRAIN, old_settings)

    def _engine_loop(self):
        global_tick = 0
        previous_bpm = self.bpm
        next_tick_time = time.perf_counter()
        self.out_port.send(mido.Message("start"))

        while self.running:
            now = time.perf_counter()
            if self.bpm != previous_bpm:
                previous_bpm = self.bpm
                next_tick_time = now

            tick_interval = 60.0 / (self.bpm * self.ppqn)

            if now >= next_tick_time:
                self.out_port.send(mido.Message("clock"))

                if not self.paused and not self.recording and not self.awaiting_agility:
                    is_bar_start = (global_tick % self.ticks_per_bar) == 0

                    if is_bar_start:
                        if self.queued_key is not None:
                            self.flush_active_notes()
                            self.current_key = self.queued_key
                            self.queued_key = None
                            self.section_tick = 0
                            print(
                                f"\r\n>>> SWITCHED TO [{self.current_key}] "
                                f"{self.sections[self.current_key]['name']}",
                                flush=True,
                            )
                        elif self.current_key is not None:
                            sec = self.sections[self.current_key]
                            if self.section_tick >= sec["total_ticks"]:
                                self.flush_active_notes()
                                if sec["loop"]:
                                    self.section_tick = 0
                                elif sec["next"] and sec["next"] in self.sections:
                                    self.current_key = sec["next"]
                                    self.section_tick = 0
                                    print(
                                        f"\r\n>>> AUTO-TRANSITION TO [{self.current_key}] "
                                        f"{self.sections[self.current_key]['name']}",
                                        flush=True,
                                    )
                                else:
                                    print(
                                        f"\r\n>>> FINISHED [{self.current_key}] {sec['name']}",
                                        flush=True,
                                    )
                                    self.current_key = None

                    if self.current_key is not None:
                        sec = self.sections[self.current_key]
                        for msg in sec["events"].get(self.section_tick, []):
                            self.out_port.send(msg)
                            if msg.type == "note_on" and msg.velocity > 0:
                                self.active_notes.add((msg.channel, msg.note))
                            elif msg.type == "note_off" or (
                                msg.type == "note_on" and msg.velocity == 0
                            ):
                                self.active_notes.discard((msg.channel, msg.note))
                        self.section_tick += 1

                    if global_tick % self.ppqn == 0:
                        beat = ((global_tick // self.ppqn) % self.beats_per_bar) + 1
                        bar = (global_tick // self.ticks_per_bar) + 1
                        name = (
                            self.sections[self.current_key]["name"]
                            if self.current_key
                            else "Idle"
                        )
                        if beat == 1:
                            print(
                                f"\r\n[Bar {bar} | {self.bpm} BPM | {name}] 1 ",
                                end="",
                                flush=True,
                            )
                        else:
                            print(f"{beat} ", end="", flush=True)

                global_tick += 1
                next_tick_time += tick_interval
            else:
                time.sleep(min(0.0005, next_tick_time - now))

    def start(self):
        self.running = True
        threading.Thread(target=self._midi_input_listener, daemon=True).start()
        threading.Thread(target=self._terminal_key_listener, daemon=True).start()
        print(
            "\nControls: [1-6] Cue section | [9] AI Accompaniment | "
            "[r] Record -> Agility [1-0] | [s] Save [9] to Slot | "
            "[x] Stop | [Space] Pause | [q] Quit"
        )
        self._engine_loop()
        self.stop()

    def stop(self):
        self.running = False
        self.flush_active_notes()
        self.out_port.send(mido.Message("stop"))
        self.out_port.close()
        self.in_port.close()
        print("\r\nLooper shut down cleanly.")


if __name__ == "__main__":
    looper = SectionLooper()
    looper.start()