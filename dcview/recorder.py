"""
Recording sinks fed by the acquisition thread.

  TiffSequenceWriter : one TIFF per frame, names from a pattern, e.g. NAME0001.tif
  ImgSequenceWriter  : one HiPic IMG per frame, e.g. NAME0001.img
  HisSequenceWriter  : one HIS file (HiPic "HD <streaming>" format)
  RamSequence        : raw frames kept in memory, saved later through a writer
  IntegratorSink     : analog integration (sum of N frames)

The acquisition thread only hands over raw frames. Binning, rotation / flips and ROI
cropping (a FrameProcessor) run in worker threads of the writers, so the acquisition
thread never falls behind the camera because of processing.
"""
from collections import deque
from concurrent.futures import ThreadPoolExecutor
import csv
import json
import os
import queue
import sys
import threading
import time

import numpy as np
import tifffile

from .hisfile import HisWriter, write_img
from .i18n import tr

NAME_PATTERN_HELP = (
    tr("使える置換: {prefix} 接頭辞, {num} 通し番号（例 {num:04d} で4桁ゼロ埋め）")
)


def make_filename(pattern, prefix, num):
    return pattern.format(prefix=prefix, num=num)


IMAGE_EXTS = (".tif", ".tiff", ".his", ".img")


def with_ext(name, ext):
    """`name` with the extension `ext` (an image extension already there is replaced).
    Unlike os.path.splitext, a name that is only an extension (".his") stays as it is."""
    if name.lower().endswith(ext):
        return name
    for e in IMAGE_EXTS:
        if name.lower().endswith(e):
            return name[:-len(e)] + ext
    return name + ext


class _WriterBase:
    kind = ""
    workers = 2

    def __init__(self, folder, nframes, meta=None, mem_budget_bytes=2 * 1024**3, frame_bytes=1,
                 processor=None, workers=None):
        self.folder = folder
        self.processor = processor if processor is not None and not processor.identity else None
        self.nframes = nframes
        self.meta = meta or {}
        if workers:
            self.workers = workers
        maxq = max(8, int(mem_budget_bytes // max(frame_bytes, 1)))
        self.q = queue.Queue(maxsize=maxq)
        # reusable frame buffers: copying into fresh memory costs several times more than
        # copying into memory that was used before (page faults), so buffers are recycled
        self._free = queue.LifoQueue()
        self._nbuf = 0
        self._maxbuf = maxq
        self._buf_lock = threading.Lock()
        self._frame_bytes = frame_bytes
        self.peak = 0             # largest number of frames waiting in memory
        self._prefill_stop = threading.Event()
        self._prefill_thread = None
        self.written = 0
        self.dropped = 0          # frames lost because the queue was full
        self.error = None
        self.first_file = None
        self.last_file = None
        self._rows = []
        self._thread = threading.Thread(target=self._run, daemon=True)

    # -- interface --
    def start(self, shape=None, dtype=np.uint16, prealloc=16, prefill=False, ahead=64):
        """shape: raw frame shape; when given, `prealloc` recycled buffers are prepared now
        (memory touched once), so the first frames do not pay for fresh memory.
        prefill=True: a background thread keeps about `ahead` free buffers ready (a few
        seconds of frames) and adds more, a little at a time, as frames pile up - up to the
        memory budget. Preparing the whole budget at once (tens of GB) loaded the PC so much
        that writing fell behind, so memory is only prepared when it may be needed."""
        os.makedirs(self.folder, exist_ok=True)
        self._t_start = time.time()
        if shape is not None:
            for _ in range(min(prealloc, self._maxbuf)):
                b = np.empty(shape, dtype)
                b.fill(0)
                self._free.put(b)
                self._nbuf += 1
        self._open()
        self._thread.start()
        self._ahead = max(8, int(ahead))
        if shape is not None and prefill and self._nbuf < self._maxbuf:
            self._prefill_thread = threading.Thread(target=self._prefill, args=(shape, dtype),
                                                    daemon=True, name="buffer-prefill")
            self._prefill_thread.start()

    def _prefill(self, shape, dtype):
        """Keep about `ahead` free buffers ready (allocated and touched once, GIL mostly
        released), one at a time, until the recording ends, the budget is reached or free
        memory runs low."""
        nbytes = int(np.prod(shape)) * np.dtype(dtype).itemsize
        since_check = 0
        while not self._prefill_stop.is_set():
            if self._free.qsize() >= self._ahead:
                self._prefill_stop.wait(0.02)            # enough ready: check again shortly
                continue
            with self._buf_lock:
                if self._nbuf >= self._maxbuf:
                    break
                self._nbuf += 1
            try:
                b = np.empty(shape, dtype)
                np.bitwise_and(b, 0, out=b)          # touch every page; ufunc runs without the GIL
            except MemoryError:
                with self._buf_lock:
                    self._nbuf -= 1
                    self._maxbuf = self._nbuf
                break
            self._free.put(b)
            since_check += nbytes
            if since_check >= 1 << 30:
                since_check = 0
                avail = available_memory_bytes()
                if avail is not None and avail < MEM_RESERVE_BYTES:
                    with self._buf_lock:
                        self._maxbuf = self._nbuf    # leave the rest to the system
                    break

    @property
    def buffer_frames(self):
        """(frames waiting, frames the memory budget allows, frames already prepared)"""
        return self.q.qsize(), self._maxbuf, self._nbuf

    def put(self, arr, ts, framestamp):
        """Queue a raw frame that the writer may keep (a private copy). Never blocks."""
        try:
            self.q.put_nowait((arr, ts, framestamp, False))
            return True
        except queue.Full:
            self.dropped += 1
            return False

    def put_view(self, view, ts, framestamp):
        """Copy a frame (e.g. a view into the camera buffer) into a recycled buffer and queue
        it. Never blocks; returns False if no buffer is free (memory budget reached)."""
        try:
            buf = self._free.get_nowait()
            if buf.shape != view.shape or buf.dtype != view.dtype:
                buf = None
        except queue.Empty:
            buf = None
        if buf is None:
            with self._buf_lock:
                full = self._nbuf >= self._maxbuf
                if not full:
                    self._nbuf += 1
            if full:
                self.dropped += 1
                return False
            buf = np.empty(view.shape, view.dtype)
        np.copyto(buf, view)
        try:
            self.q.put_nowait((buf, ts, framestamp, True))
            n = self.q.qsize()
            if n > self.peak:
                self.peak = n
            return True
        except queue.Full:
            self._free.put(buf)
            self.dropped += 1
            return False

    def _release(self, buf, pooled):
        if pooled:
            self._free.put(buf)

    def finish(self):
        """End of data. Never blocks forever, even if the writer thread has stopped."""
        while True:
            try:
                self.q.put(None, timeout=0.2)
                return
            except queue.Full:
                if not self._thread.is_alive():
                    return

    def join(self, timeout=None):
        self._thread.join(timeout)

    @property
    def pending(self):
        return self.q.qsize()

    @property
    def done(self):
        return not self._thread.is_alive()

    # -- to implement --
    def _open(self):
        pass

    def _work(self, i, arr, pooled):
        """Runs in a worker thread. Returns whatever _complete() needs. Must release the
        raw buffer (self._release) when it is no longer needed, here or in _complete."""
        raise NotImplementedError

    def _complete(self, i, result, ts, fs):
        """Runs in the writer thread, in frame order. Returns the name for the log."""
        raise NotImplementedError

    def _close(self):
        pass

    def _log_stem(self):
        raise NotImplementedError

    def _process(self, arr):
        return self.processor(arr) if self.processor is not None else arr

    # -- thread --
    def _run(self):
        pool = ThreadPoolExecutor(max_workers=self.workers)
        inflight = deque()
        limit = 2 * self.workers

        def complete(n_keep):
            while len(inflight) > n_keep:
                i, ts, fs, fut = inflight.popleft()
                name = self._complete(i, fut.result(), ts, fs)
                self._rows.append((name, float(ts), int(fs)))
                self.written = i + 1

        i = 0
        try:
            while True:
                item = self.q.get()
                if item is None:
                    break
                arr, ts, fs, pooled = item
                inflight.append((i, ts, fs, pool.submit(self._work, i, arr, pooled)))
                i += 1
                complete(limit)
            complete(0)
        except Exception as e:  # noqa: BLE001
            self.error = str(e)
            # keep consuming (and discarding) until the end mark, so the acquisition
            # thread is never blocked by a writer that has failed
            while True:
                try:
                    item = self.q.get(timeout=5.0)
                except queue.Empty:
                    break
                if item is None:
                    break
                self._release(item[0], item[3])
        finally:
            pool.shutdown(wait=True)
            # give the buffer memory back to the system now, not when the object goes away
            self._prefill_stop.set()
            if self._prefill_thread is not None:
                self._prefill_thread.join()
            while True:
                try:
                    self._free.get_nowait()
                except queue.Empty:
                    break
            _return_memory()
            try:
                self._close()
            except Exception as e:  # noqa: BLE001
                self.error = self.error or str(e)
            self._write_log()

    def _write_log(self):
        if not self._rows:
            return
        stem = self._log_stem()
        try:
            with open(os.path.join(self.folder, stem + "_log.csv"), "w", newline="") as f:
                w = csv.writer(f)
                # frame number and time are relative to the first recorded frame (= 0);
                # framestamp is the camera's counter, also relative to the first frame,
                # so a jump larger than 1 shows a lost frame.
                head = ["frame", "time_ms", "framestamp"]
                if self.kind in ("TIFF", "IMG"):
                    head = ["file"] + head
                w.writerow(head)
                t0, fs0 = self._rows[0][1], self._rows[0][2]
                for k, (name, ts, fs) in enumerate(self._rows):
                    row = [k, f"{(ts - t0) * 1000.0:.3f}", fs - fs0]
                    w.writerow(([name] if self.kind in ("TIFF", "IMG") else []) + row)
            info = dict(self.meta)
            info.update(format=self.kind, first_file=self.first_file, last_file=self.last_file,
                        frames_written=self.written, frames_dropped_queue=self.dropped,
                        buffer_frames=self._maxbuf, buffer_peak_frames=self.peak,
                        buffer_peak_gb=round(self.peak * self._frame_bytes / 1024**3, 3),
                        started=time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(self._t_start)),
                        first_frame_timestamp_s=self._rows[0][1],
                        first_framestamp=self._rows[0][2],
                        log_columns="frame and time_ms start at 0 at the first recorded frame; "
                                    "framestamp is relative to the first frame")
            fss = [r[2] for r in self._rows]
            info["framestamp_gaps"] = int(np.sum(np.diff(fss) > 1)) if len(fss) > 1 else 0
            with open(os.path.join(self.folder, stem + "_info.json"), "w", encoding="utf-8") as f:
                json.dump(info, f, indent=2, ensure_ascii=False)
        except Exception as e:  # noqa: BLE001
            self.error = self.error or f"log write failed: {e}"


class TiffSequenceWriter(_WriterBase):
    """Each worker processes and writes its own files, so several files are written at once."""
    kind = "TIFF"
    workers = 4

    def __init__(self, folder, prefix, start_num, pattern, nframes, **kw):
        super().__init__(folder, nframes, **kw)
        self.prefix = prefix
        self.start_num = start_num
        self.pattern = pattern

    def _name(self, num):
        return make_filename(self.pattern, self.prefix, num)

    def filenames(self):
        return [self._name(self.start_num + i) for i in range(self.nframes)]

    def existing_files(self):
        return [f for f in self.filenames() if os.path.exists(os.path.join(self.folder, f))]

    def _write_file(self, path, img):
        tifffile.imwrite(path, img, photometric="minisblack")

    def _work(self, i, arr, pooled):
        name = self._name(self.start_num + i)
        try:
            self._write_file(os.path.join(self.folder, name), self._process(arr))
        finally:
            self._release(arr, pooled)
        return name

    def _complete(self, i, name, ts, fs):
        if self.first_file is None:
            self.first_file = name
        self.last_file = name
        return name

    def _log_stem(self):
        return os.path.splitext(self._name(self.start_num))[0]


class ImgSequenceWriter(TiffSequenceWriter):
    """One HiPic ITEX .img file per frame (same header and comment as a single IMG)."""
    kind = "IMG"

    def __init__(self, folder, prefix, start_num, pattern, nframes, bits=12, **kw):
        super().__init__(folder, prefix, start_num, pattern, nframes, **kw)
        self.bits = bits

    def _name(self, num):
        return with_ext(make_filename(self.pattern, self.prefix, num), ".img")

    def _write_file(self, path, img):
        write_img(path, img, self.meta, self.bits)


class HisSequenceWriter(_WriterBase):
    """Workers process frames in parallel (binning, rotation, crop); the writer thread
    appends them in order. DCView passes writer_threads (4) as the number of workers."""
    kind = "HIS"
    workers = 4

    def __init__(self, folder, filename, nframes, bits=12, io_threads=1, unbuffered=False, block_mb=8, **kw):
        super().__init__(folder, nframes, **kw)
        filename = with_ext(filename, ".his")
        self.filename = filename
        self.bits = bits
        self.io_threads = io_threads
        self.unbuffered = unbuffered
        self.block_mb = block_mb
        self._his = None

    def existing_files(self):
        return [self.filename] if os.path.exists(os.path.join(self.folder, self.filename)) else []

    def _open(self):
        self._his = HisWriter(os.path.join(self.folder, self.filename), self.meta, self.bits,
                              io_threads=self.io_threads, unbuffered=self.unbuffered,
                              block_mb=self.block_mb)
        self.meta["his_write_mode"] = self._his.mode
        self.meta["his_io_threads"] = self.io_threads
        if self._his.mode == "unbuffered":
            self.meta["his_block_mb"] = self.block_mb
        self.first_file = self.last_file = self.filename

    def _work(self, i, arr, pooled):
        out = self._process(arr)
        if out is not arr:                 # processed copy made: the raw buffer is free now
            self._release(arr, pooled)
            return out, None, False
        return out, arr, pooled

    def _complete(self, i, res, ts, fs):
        out, raw, pooled = res
        # the raw buffer goes back to the pool once its frame has been written
        # (with several I/O threads that happens later, in an I/O thread)
        done = (lambda: self._release(raw, pooled)) if raw is not None else None
        self._his.write(out, ts, done=done)
        return self.filename

    def _close(self):
        if self._his is not None:
            self._his.close()

    def _log_stem(self):
        return os.path.splitext(self.filename)[0]


# ---------------------------------------------------------------- RAM sequence
def _return_memory():
    """Windows gives freed frame buffers back at once; glibc may keep them, so trim there."""
    if sys.platform.startswith("linux"):
        try:
            import ctypes
            ctypes.CDLL("libc.so.6").malloc_trim(0)
        except Exception:  # noqa: BLE001
            pass


MEM_RESERVE_BYTES = 2 * 1024**3      # always left free for Windows and other programs


def buffer_budget_bytes(percent, avail=None):
    """Memory for the writing buffer: `percent` of the free memory, but never more than
    free memory minus MEM_RESERVE_BYTES. None if free memory cannot be read."""
    if avail is None:
        avail = available_memory_bytes()
    if avail is None:
        return None
    return max(0, min(avail * float(percent) / 100.0, avail - MEM_RESERVE_BYTES))


def available_memory_bytes():
    """Free physical memory (Windows: GlobalMemoryStatusEx, else sysconf)."""
    try:
        import ctypes
        if os.name == "nt":
            class MEMSTAT(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("sullAvailExtendedVirtual", ctypes.c_ulonglong)]
            m = MEMSTAT()
            m.dwLength = ctypes.sizeof(MEMSTAT)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
            return int(m.ullAvailPhys)
        return os.sysconf("SC_AVPHYS_PAGES") * os.sysconf("SC_PAGE_SIZE")
    except Exception:  # noqa: BLE001
        return None


class RamSequence:
    """Raw frames kept in main memory (HiPic "RAM" storage). The FrameProcessor of the
    recording (binning, orientation) is kept and applied when frames are shown or saved.

    wrap=False : stop after nframes
    wrap=True  : ring buffer of the latest nframes, runs until stopped (HiPic wrap-around)
    """
    kind = "RAM"

    def __init__(self, nframes, shape, dtype=np.uint16, meta=None, wrap=False, processor=None):
        self.processor = processor
        self.capacity = int(nframes)
        self.wrap = wrap
        self.nframes = 0 if wrap else self.capacity
        self.meta = meta or {}
        self.frames = np.empty((self.capacity,) + tuple(shape), dtype=dtype)
        # touch the memory now: writing to never-used memory during recording is several
        # times slower (page faults) and would make the recording lose frames
        for i in range(self.capacity):
            self.frames[i].fill(0)
        self.ts = np.zeros(self.capacity)
        self.fs = np.zeros(self.capacity, dtype=np.int64)
        self.count = 0          # frames received
        self.dropped = 0
        self.error = None
        self.first_file = self.last_file = "RAM"
        self._done = False
        self.t_start = time.time()

    @staticmethod
    def bytes_needed(nframes, shape, itemsize=2):
        return int(nframes) * int(np.prod(shape)) * itemsize

    # producer interface (put_view: the acquisition thread passes a view of the camera
    # buffer and the frame is copied once, straight into its RAM slot)
    def start(self):
        pass

    def put_view(self, view, ts, fs):
        if view.shape != self.frames.shape[1:]:
            self.dropped += 1
            return False
        if not self.wrap and self.count >= self.capacity:
            return False
        i = self.count % self.capacity
        self.frames[i] = view
        self.ts[i] = ts
        self.fs[i] = fs
        self.count += 1
        return True

    put = put_view

    def finish(self):
        if self.wrap and self.count > self.capacity:
            k = self.count % self.capacity          # oldest frame
            self.frames = np.roll(self.frames, -k, axis=0)
            self.ts = np.roll(self.ts, -k)
            self.fs = np.roll(self.fs, -k)
        n = len(self)
        if n < self.capacity:
            self.frames = self.frames[:n]
            self.ts = self.ts[:n]
            self.fs = self.fs[:n]
        self._done = True

    def join(self, timeout=None):
        pass

    @property
    def written(self):
        return len(self)

    @property
    def done(self):
        return self._done

    def __len__(self):
        return min(self.count, self.capacity)

    def existing_files(self):
        return []

    def frame(self, i):
        """Frame i as shown / saved (processed)."""
        f = self.frames[i]
        return self.processor(f) if self.processor is not None else f

    def save_to(self, writer):
        """Feed all raw frames into a TIFF/HIS writer (already started) that carries the
        processor to apply."""
        for i in range(len(self)):
            while not writer.put(self.frames[i], float(self.ts[i]), int(self.fs[i])):
                writer.dropped -= 1          # queue full: wait and retry, never drop
                time.sleep(0.005)
        writer.finish()


# ---------------------------------------------------------------- analog integration
class IntegratorSink:
    """HiPic "Analog Integration": adds up N raw frames, then applies the processor
    (binning, orientation) once to the result.

    bits32=True  -> result is uint32 (HiPic option 32BitInAI)
    bits32=False -> result is uint16, clipped at 65535
    mean=True    -> result is the average (uint16)  [DCView extension]
    base         -> state() of a previous integration to add to (Clear on start off)
    """
    kind = "AI"

    def __init__(self, nframes, shape, processor=None, bits32=True, mean=False, base=None,
                 sat_level=4095):
        self.nframes = int(nframes)
        self.processor = processor
        self.bits32 = bits32
        self.mean = mean
        self.sat_level = sat_level
        base_count = 0
        if base is not None and base[0].shape == tuple(shape):
            base_count = base[1]
        # uint32 is 4x faster than uint64 and enough while the sum cannot overflow
        safe32 = (base_count + self.nframes) * 65535 < 2**32
        dtype = np.uint32 if safe32 else np.uint64
        if base_count:
            self.acc = base[0].astype(dtype)
            self.base_count = base_count
            self.sat = base[2].copy()
        else:
            self.acc = np.empty(shape, dtype)
            self.acc.fill(0)                    # touched now, not during integration
            self.base_count = 0
            self.sat = np.empty(shape, bool)
            self.sat.fill(False)
        self.count = 0
        self.dropped = 0
        self.error = None
        self.first_file = self.last_file = "AI"
        self._done = False

    def start(self):
        pass

    def put_view(self, view, ts, fs):
        if view.shape != self.acc.shape:
            self.dropped += 1
            return False
        np.add(self.acc, view, out=self.acc, casting="unsafe")
        self.sat |= view >= self.sat_level
        self.count += 1
        return True

    put = put_view

    def finish(self):
        self._done = True

    def join(self, timeout=None):
        pass

    @property
    def written(self):
        return self.count

    @property
    def done(self):
        return self._done

    def existing_files(self):
        return []

    @property
    def total_count(self):
        return self.base_count + self.count

    def state(self):
        """(raw acc, count, raw saturation mask) to continue from (Clear on start off)."""
        return self.acc, self.total_count, self.sat

    def result(self):
        n = max(self.total_count, 1)
        if self.mean:
            r = np.round(self.acc / n).astype(np.uint16)
        elif self.bits32:
            r = np.minimum(self.acc, 2**32 - 1).astype(np.uint32)
        else:
            r = np.minimum(self.acc, 2**16 - 1).astype(np.uint16)
        return self.processor(r) if self.processor is not None else r

    def sat_result(self):
        return self.processor.mask(self.sat) if self.processor is not None else self.sat
