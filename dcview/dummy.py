"""
Simulated camera with the same interface as dcam.DcamCamera.
Lets the GUI and recorder be tested without hardware (python main.py --dummy).
"""
import threading
import time

import numpy as np


class DummyCamera:
    is_dummy = True

    def __init__(self, width=1920, height=1200, max_fps=64.9):
        self.model = "Dummy ORCA-spark"
        self.serial = "S/N 000000"
        self._sensor_size = (width, height)
        self.max_fps = max_fps
        self.exposure = 0.01
        self.binning = 1
        self.subarray = None
        self.trigger = "internal"
        self.nbuf = 0
        self._running = False
        self._count = 0
        self._t0 = 0.0
        self._abort = threading.Event()
        self._frames = None
        self._cache = {}

    # -- open / close --
    def open(self):
        pass

    def close(self):
        self.stop()
        self.release()

    # -- properties --
    def sensor_size(self):
        return self._sensor_size

    def set_exposure(self, sec):
        self.exposure = min(max(sec, 26e-6), 10.0)
        return self.exposure

    def get_exposure(self):
        return self.exposure

    def set_binning(self, b):
        self.binning = b if b in (1, 2) else 1
        return self.binning

    def get_binning(self):
        return self.binning

    def set_subarray(self, x, y, w, h):
        W, H = self._sensor_size
        x, y, w, h = (int(v) // 2 * 2 for v in (x, y, w, h))
        w = max(2, min(w, W)); h = max(2, min(h, H))
        x = min(x, W - w); y = min(y, H - h)
        self.subarray = (x, y, w, h)
        return self.subarray

    def clear_subarray(self):
        self.subarray = None

    def get_subarray(self):
        return self.subarray or (0, 0) + self._sensor_size

    def set_trigger(self, mode, positive=True):
        self.trigger = mode

    def image_shape(self):
        x, y, w, h = self.get_subarray()
        return h // self.binning, w // self.binning

    def set_gain(self, v):
        self.gain = int(v); return self.gain

    def get_gain(self):
        return getattr(self, "gain", 0)

    def set_defect_correct(self, on):
        pass

    def bits_per_channel(self):
        return 12

    def binning_options(self):
        return [1, 2]

    def get_temperature(self):
        return 25.0

    def get_framerate(self):
        return self._fps()

    def _fps(self):
        return min(self.max_fps, 1.0 / self.exposure)

    # -- buffer / capture --
    def alloc(self, n):
        self.nbuf = n
        h, w = self.image_shape()
        rng = np.random.default_rng(0)
        yy, xx = np.mgrid[0:h, 0:w]
        base = 1500 + 1200 * np.exp(-(((xx - w / 2) / (w / 4)) ** 2 + ((yy - h / 2) / (h / 4)) ** 2))
        base += 300 * (((xx // 32) + (yy // 32)) % 2)
        self._frames = [np.clip(base + rng.normal(0, 40, base.shape), 0, 4095).astype(np.uint16)
                        for _ in range(8)]

    def release(self):
        self.nbuf = 0
        self._frames = None

    def start(self, sequence=True):
        self._count = 0
        self._t0 = time.perf_counter()
        self._abort.clear()
        self._running = True

    def stop(self):
        self._running = False
        self._abort.set()

    def fire_trigger(self):
        pass

    def _expected_count(self):
        return int((time.perf_counter() - self._t0) * self._fps())

    def wait_frame(self, timeout_ms=1000):
        if not self._running:
            return -1
        deadline = time.perf_counter() + timeout_ms / 1000
        while True:
            n = self._expected_count()
            if n > self._count:
                self._count = n
                return 0x0002
            if self._abort.is_set():
                return -1
            if time.perf_counter() > deadline:
                return 0
            time.sleep(0.001)

    def abort_wait(self):
        self._abort.set()

    def transferinfo(self):
        return (self._count - 1) % max(self.nbuf, 1), self._count

    def frame_view(self, index):
        """Like the real camera: a view without copying (valid until the next frame)."""
        k = self._count - 1 - ((self._count - 1 - index) % self.nbuf)
        img = self._frames[k % len(self._frames)]
        img[:8, :64] = k % 4096          # frame counter stripe, written in place
        return img, self._t0 + k / self._fps(), k

    def get_frame(self, index):
        # frame k lives at index k % nbuf; reconstruct k from the latest count
        k = self._count - 1 - ((self._count - 1 - index) % self.nbuf)
        img = self._frames[k % len(self._frames)].copy()
        img[:8, :64] = k % 4096          # visible frame counter stripe
        return img, self._t0 + k / self._fps(), k
