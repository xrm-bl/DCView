"""
Acquisition thread: runs DCAM sequence capture, feeds the live view at a
limited rate and, while recording, copies every frame to the writer.
"""
import threading
import time

import numpy as np
from pyqtgraph.Qt import QtCore


class DisplayFrame:
    """What the GUI draws: the raw frame, the processed image and its saturation mask."""
    __slots__ = ("raw", "img", "sat")

    def __init__(self, raw, img, sat):
        self.raw, self.img, self.sat = raw, img, sat


class AcquisitionThread(QtCore.QThread):
    newFrame = QtCore.Signal(object, float, int)     # image, timestamp, framestamp
    stats = QtCore.Signal(float, int)                # measured fps, total frame count
    recordProgress = QtCore.Signal(int, int)         # queued, lost
    recordDone = QtCore.Signal(int, int)             # queued, lost (ring overrun)
    error = QtCore.Signal(str)

    def __init__(self, cam, nbuf=64, display_fps=30.0, single=False, parent=None):
        super().__init__(parent)
        self.cam = cam
        self.single = single          # stop after the first frame (HiPic "Acquire")
        self.stop_after_record = True  # end acquisition when a sequence ends (HiPic behaviour)
        self._display_busy = False     # a frame is waiting to be drawn by the GUI
        self.display_proc = None       # FrameProcessor for the live view (set by the GUI)
        self.sat_level = 4095
        self.nbuf = nbuf
        self.display_interval = 1.0 / display_fps
        self._running = False
        self.started = False           # True once the camera capture runs (it now accepts triggers)
        self._failed = False           # the capture could not be started
        self._lock = threading.Lock()
        self._writer = None
        self._rec_remaining = 0
        self._rec_pending = False
        self._rec_next = 0
        self._rec_queued = 0
        self._rec_lost = 0

    # ---- control from GUI thread ----
    def start_recording(self, writer, nframes):
        """nframes <= 0 means: record until cancel_recording()."""
        with self._lock:
            self._writer = writer
            self._rec_remaining = nframes if nframes > 0 else 10**15
            self._rec_pending = True
            self._rec_queued = 0
            self._rec_lost = 0
            failed = self._failed
        if failed:      # the capture never started: close the sequence instead of waiting for ever
            self._check_rec_finished(force=True)

    def cancel_recording(self):
        with self._lock:
            if self._writer is not None:
                self._rec_remaining = 0

    def _display(self, raw):
        """Process a frame for the live view here, not in the GUI thread."""
        proc = self.display_proc
        sat = raw >= self.sat_level
        if proc is not None and not proc.identity:
            return DisplayFrame(raw, proc(raw), proc.mask(sat))
        return DisplayFrame(raw, raw, sat)

    def frame_shown(self):
        """Called by the GUI after drawing a frame. Until then no new frame is sent, so
        frames never pile up in the GUI event queue (display rate adapts to the PC)."""
        self._display_busy = False

    @property
    def recording(self):
        return self._writer is not None

    def stop(self):
        self._running = False
        self.cam.abort_wait()
        self.wait(3000)

    # ---- thread body ----
    def run(self):
        cam = self.cam
        self._running = True
        try:
            cam.alloc(self.nbuf)
            cam.start(sequence=True)
        except Exception as e:  # noqa: BLE001
            self.error.emit(f"capture start failed: {e}")
            try:
                cam.release()
            except Exception:  # noqa: BLE001
                pass
            with self._lock:
                self._failed = True
            self._check_rec_finished(force=True)
            return
        self.started = True

        processed = 0
        last_emit = 0.0
        last_prog = 0.0
        fps_t0, fps_n0 = time.perf_counter(), 0
        safe = max(self.nbuf - 2, 1)   # margin against overwrite during copy
        try:
            while self._running:
                ev = cam.wait_frame(500)
                if ev <= 0:
                    if not self._running:
                        break
                    if ev == 0 and self._check_rec_finished() and self.stop_after_record:
                        break
                    continue
                newest, count = cam.transferinfo()
                if count <= processed:
                    continue

                # ---- recording: copy every new frame ----
                with self._lock:
                    w = self._writer
                    if w is not None and self._rec_pending:
                        self._rec_next = processed
                        self._rec_pending = False
                last_idx = None
                now_p = time.perf_counter()
                if w is not None:
                    direct = hasattr(w, "put_view")    # RAM / integration: copy once from the camera buffer
                    while self._rec_next < count and self._rec_remaining > 0:
                        behind = count - self._rec_next
                        if behind > safe:
                            skip = behind - safe
                            self._rec_lost += skip
                            self._rec_next += skip
                            continue
                        idx = self._rec_next % self.nbuf
                        if direct:
                            view, ts, fs = cam.frame_view(idx)
                            ok = w.put_view(view, ts, fs)
                        else:
                            img, ts, fs = cam.get_frame(idx)
                            ok = w.put(img, ts, fs)
                        last_idx = idx
                        if not ok:
                            self._rec_lost += 1
                        self._rec_queued += 1
                        self._rec_remaining -= 1
                        self._rec_next += 1
                    if self._rec_remaining <= 0 or now_p - last_prog >= 0.1:   # ≤ 10 Hz
                        self.recordProgress.emit(self._rec_queued, self._rec_lost)
                        last_prog = now_p
                    if self._check_rec_finished() and self.stop_after_record:
                        # keep the last recorded frame on screen and stop
                        if last_idx is not None and getattr(w, "kind", "") != "AI":
                            img, ts, fs = cam.get_frame(last_idx)
                            self.newFrame.emit(self._display(img), ts, fs)
                        break

                processed = count

                # ---- live view (rate limited) ----
                now = time.perf_counter()
                if now - last_emit >= self.display_interval and not self._display_busy:
                    img, ts, fs = cam.get_frame(newest)
                    self._display_busy = True
                    self.newFrame.emit(self._display(img), ts, fs)
                    last_emit = now
                    if self.single and self._writer is None:
                        break
                if now - fps_t0 >= 1.0:
                    self.stats.emit((count - fps_n0) / (now - fps_t0), count)
                    fps_t0, fps_n0 = now, count
        except Exception as e:  # noqa: BLE001
            self.error.emit(str(e))
        finally:
            self._check_rec_finished(force=True)
            try:
                cam.stop()
                cam.release()
            except Exception as e:  # noqa: BLE001
                self.error.emit(f"capture stop failed: {e}")

    def _check_rec_finished(self, force=False):
        """Close the sequence if it is complete. Returns True when it was closed now."""
        with self._lock:
            w = self._writer
            if w is None:
                return False
            if self._rec_remaining > 0 and not force:
                return False
            w.finish()
            self._writer = None
            q, lost = self._rec_queued, self._rec_lost
        self.recordDone.emit(q, lost)
        return True
