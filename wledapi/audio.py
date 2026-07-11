"""BlackHole audio capture -> a smoothed 0..1 loudness level.

Same capture strategy as the sibling SpotifyLeds project: find the BlackHole
loopback input, read fixed-size buffers, take RMS, and auto-gain against a
slowly decaying peak so the level stays lively regardless of absolute volume.
Attack/release smoothing gives the level a musical envelope rather than raw
per-buffer jitter.

Runs on its own thread and publishes the latest level behind a lock; the
sender loop samples it at whatever rate it likes (decoupled from the audio
buffer rate of ~43 Hz).
"""

import threading

import numpy as np
import pyaudio


class AudioLevel:
    def __init__(self, sample_rate=44100, frames_per_buffer=1024,
                 peak_decay=0.999, attack=0.6, release=0.15):
        self.sample_rate = sample_rate
        self.frames_per_buffer = frames_per_buffer
        self.peak_decay = peak_decay
        self.attack = attack        # EMA weight when level is rising
        self.release = release      # EMA weight when level is falling
        self._level = 0.0
        self._lock = threading.Lock()
        self._running = False
        self._thread = None

    @staticmethod
    def find_blackhole():
        p = pyaudio.PyAudio()
        try:
            for i in range(p.get_device_count()):
                if "BlackHole" in p.get_device_info_by_index(i)["name"]:
                    return i
            return -1
        finally:
            p.terminate()

    @property
    def level(self):
        with self._lock:
            return self._level

    def start(self):
        idx = self.find_blackhole()
        if idx == -1:
            raise RuntimeError("BlackHole audio device not found")
        self._running = True
        self._thread = threading.Thread(target=self._run, args=(idx,), daemon=True)
        self._thread.start()
        return idx

    def stop(self):
        self._running = False

    def _run(self, device_index):
        p = pyaudio.PyAudio()
        stream = p.open(format=pyaudio.paFloat32, channels=2, rate=self.sample_rate,
                        input=True, input_device_index=device_index,
                        frames_per_buffer=self.frames_per_buffer)
        peak = 1e-6
        smoothed = 0.0
        try:
            while self._running:
                raw = stream.read(self.frames_per_buffer, exception_on_overflow=False)
                data = np.frombuffer(raw, dtype=np.float32)
                if data.size == 0:
                    target = 0.0
                else:
                    rms = float(np.sqrt(np.mean(data ** 2)))
                    peak = max(rms, peak * self.peak_decay)
                    target = min(rms / peak, 1.0)

                # Asymmetric smoothing: snap up fast, fall off slowly.
                weight = self.attack if target > smoothed else self.release
                smoothed += (target - smoothed) * weight
                with self._lock:
                    self._level = smoothed
        finally:
            stream.stop_stream()
            stream.close()
            p.terminate()
