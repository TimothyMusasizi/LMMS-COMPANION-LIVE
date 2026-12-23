import time
import threading
import mido

class LiveConductorBridge:
    def __init__(self, bpm=100, beats_per_bar=4):
        self.bpm = bpm
        self.beats_per_bar = beats_per_bar
        self.ppqn = 24  # Standard MIDI clock: 24 pulses per quarter note
        self.running = False
        
        # Open virtual MIDI ports visible to LMMS & PipeWire
        self.out_port = mido.open_output('Companion_Out', virtual=True)
        self.in_port = mido.open_input('Companion_In', virtual=True)
        print("Virtual MIDI ports created: 'Companion_Out' and 'Companion_In'")

    def _clock_loop(self):
        tick_interval = 60.0 / (self.bpm * self.ppqn)
        tick_count = 0
        bar = 1
        beat = 1
        
        self.out_port.send(mido.Message('start'))
        next_tick_time = time.perf_counter()

        while self.running:
            now = time.perf_counter()
            if now >= next_tick_time:
                # Send MIDI Clock pulse to keep LMMS LFOs/delays synced
                self.out_port.send(mido.Message('clock'))
                
                # On every quarter note (beat)
                if tick_count % self.ppqn == 0:
                    beat = ((tick_count // self.ppqn) % self.beats_per_bar) + 1
                    if beat == 1:
                        bar = (tick_count // (self.ppqn * self.beats_per_bar)) + 1
                        print(f"\n[BAR {bar}] ", end="", flush=True)
                        # Play a test C2 bass note (MIDI note 36) on Beat 1
                        self.out_port.send(mido.Message('note_on', note=36, velocity=95, channel=0))
                    elif beat == 2:
                        # Release the test note on Beat 2
                        self.out_port.send(mido.Message('note_off', note=36, velocity=0, channel=0))
                    print(f"Beat {beat}.. ", end="", flush=True)

                tick_count += 1
                next_tick_time += tick_interval
            else:
                # Sleep a tiny fraction to prevent 100% CPU usage while staying accurate
                time.sleep(min(0.0005, next_tick_time - now))

    def _midi_thru_listener(self):
        # Listens for incoming notes from your USB keyboard
        for msg in self.in_port:
            if not self.running:
                break
            if msg.type in ('note_on', 'note_off'):
                print(f"\n  -> Key received: {msg.type} | Note: {msg.note} | Vel: {msg.velocity}")

    def start(self):
        self.running = True
        threading.Thread(target=self._clock_loop, daemon=True).start()
        threading.Thread(target=self._midi_thru_listener, daemon=True).start()
        print(f"Clock running at {self.bpm} BPM. Press Ctrl+C to stop.")
        try:
            while self.running:
                time.sleep(0.5)
        except KeyboardInterrupt:
            self.stop()

    def stop(self):
        self.running = False
        self.out_port.send(mido.Message('stop'))
        # Panic: turn off any hanging notes
        for note in range(128):
            self.out_port.send(mido.Message('note_off', note=note, velocity=0, channel=0))
        self.out_port.close()
        self.in_port.close()
        print("\nBridge stopped cleanly.")

if __name__ == "__main__":
    bridge = LiveConductorBridge(bpm=100, beats_per_bar=4)
    bridge.start()
