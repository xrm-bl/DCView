"""
HiPic file formats: HIS image sequence (streaming) and ITEX IMG single image.

Layout follows the HiPic 9.5 manual, Appendix "HIS image sequence file"
(standard case, one channel) and "ITEX image (*.img format)":

  0-1   'IM'
  2-3   comment length (ComLen)
  4-5   width
  6-7   height
  8-9   x offset
  10-11 y offset
  12-13 file type (1=8bit, 2=16bit, 3=32bit)
  14-17 number of images in file (first header only, -1=unknown; 0 in later headers)
  18-21 0
  22-29 time stamp of the image (double)
  30-33 marker
  34-63 free
  64..  comment (INI-like status string), then image data (row order, top to bottom)
All values little endian.
"""
import os
import struct
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from .directio import AlignedStreamWriter

HEADER = struct.Struct("<2sHHHHHHiHHdi30s")   # 64 bytes
assert HEADER.size == 64

FILETYPE = {np.dtype(np.uint8): 1, np.dtype(np.uint16): 2, np.dtype(np.uint32): 3}
DTYPE = {1: np.uint8, 2: np.uint16, 3: np.uint32}


def status_string(meta, width, height, xoff=0, yoff=0, bits=12, nbytes=2):
    """Build a HiPic-style status string (sections [Application] ... [Comment])."""
    now = time.localtime()
    ms = int((time.time() % 1) * 1000)
    exp_ms = meta.get("exposure_s", 0) * 1000.0
    binning = meta.get("binning", 1)
    trig = meta.get("trigger", "internal")
    timing = "Internal timing" if trig == "internal" else "External timing"
    trigmode = {"external_level": "Level trigger", "external_sync": "Synchronous readout",
                "software": "Software trigger"}.get(trig, "Edge trigger")
    pol = "pos." if meta.get("trigger_positive", True) else "neg."
    sub = meta.get("subarray") or [0, 0, 0, 0]
    secs = [
        ("Application", [("Encoding", "UTF8"),
                         ("Date", f'"{time.strftime("%d.%m.%Y", now)}"'),
                         ("Time", f'"{time.strftime("%H:%M:%S", now)}.{ms:03d}"'),
                         ("Software", '"DCView"'), ("Application", "1"),
                         ("ApplicationTitle", '"DCView"'), ("SoftwareVersion", '"1.0"')]),
        ("Camera", [("TimingMode", f'"{timing}"'), ("TriggerMode", f'"{trigmode}"'),
                    ("TriggerPolarity", f'"{pol}"'),
                    ("Binning", f'"{binning} x {binning}"'),
                    ("ScanMode", '"Subarray"' if meta.get("subarray") else '"Normal"'),
                    ("SubarrayHOffs", str(sub[0])), ("SubarrayHWidth", str(sub[2])),
                    ("SubarrayVOffs", str(sub[1])), ("SubarrayVWidth", str(sub[3])),
                    ("CameraName", f'"{meta.get("camera", "")}"'),
                    ("SerialNumber", f'"{meta.get("serial", "")}"'),
                    ("ContrastGain", str(meta.get("gain", 0)))]),
        ("Acquisition", [("NrExposure", "1"), ("NrTrigger", "0"),
                         ("ExposureTime", f"{exp_ms:g} ms"), ("AcqMode", "1"),
                         ("DataType", "3" if nbytes == 2 else "1"),
                         ("DataTypeOfSingleImage", "3" if nbytes == 2 else "1"),
                         ("CurveCorr", "0"), ("DefectCorrection", "0"),
                         ("areSource", f'"{xoff},{yoff},{width},{height}"'),
                         ("areGRBScan", f'"{xoff},{yoff},{width},{height}"'),
                         ("pntOrigCh", '"0,0"'), ("pntOrigFB", '"0,0"'),
                         ("pntBinning", f'"{binning},{binning}"'),
                         ("BytesPerPixel", str(nbytes)), ("IsLineData", "0"),
                         ("BacksubCorr", "1" if meta.get("backsub") else "0"), ("ShadingCorr", "0"),
                         ("ZAxisLabel", "Intensity"), ("ZAxisUnit", "Count")]),
        ("DisplayLUT", [("EntrySize", "3"), ("LowerValue", "0"),
                        ("UpperValue", str(2 ** bits - 1)), ("BitRange", f'"{bits} bit"'),
                        ("Color", "2"), ("LUTType", "0"), ("LUTInverted", "0"),
                        ("DisplayNegative", "0"), ("Gamma", "1")]),
        ("Scaling", [("ScalingXType", "1"), ("ScalingXScale", "1"), ("ScalingXUnit", '"No unit"'),
                     ("ScalingXScalingFile", '"No calibration"'), ("ScalingYType", "1"),
                     ("ScalingYScale", "1"), ("ScalingYUnit", '"No unit"'),
                     ("ScalingYScalingFile", '"No calibration"')]),
        ("Comment", [("UserComment", f'"{meta.get("comment", "")}"')]),
    ]
    return "\r\n".join(f"[{name}]," + ",".join(f"{k}={v}" for k, v in toks) for name, toks in secs)


def is_network_path(path):
    r"""True for a UNC path (\\server\share) or a drive letter mapped to a network share."""
    p = os.path.abspath(path)
    if p.startswith(("\\\\", "//")):
        return True
    if os.name == "nt" and len(p) >= 2 and p[1] == ":":
        try:
            import ctypes
            return ctypes.windll.kernel32.GetDriveTypeW(p[:2] + "\\") == 4   # DRIVE_REMOTE
        except Exception:  # noqa: BLE001
            return False
    return False


def write_options(folder, mode="auto", io_threads=16, block_mb=32):
    """HisWriter options for a destination.
    auto: local drive -> one write after the other through the file cache (fastest on
          local disks; writing ahead in parallel makes NTFS fill the gaps with zeros);
          network drive -> unbuffered 32 MB blocks, several at a time (fastest on a share)."""
    mode = (mode or "auto").lower()
    if mode == "auto":
        mode = "unbuffered" if is_network_path(folder) else "simple"
    n = max(2, int(io_threads))
    if mode == "parallel":
        return dict(io_threads=n, unbuffered=False, block_mb=block_mb)
    if mode == "unbuffered":
        return dict(io_threads=n, unbuffered=True, block_mb=block_mb)
    return dict(io_threads=1, unbuffered=False, block_mb=block_mb)


def sensor_offsets(meta):
    """Subarray position for the header; 0 when the image no longer maps 1:1 onto the
    sensor (rotated, flipped, cropped or software-binned)."""
    xoff, yoff = (meta.get("subarray") or [0, 0])[:2]
    if (meta.get("rotation") or meta.get("flip_h") or meta.get("flip_v")
            or meta.get("roi_crop") or list(meta.get("soft_binning") or [1, 1]) != [1, 1]):
        return 0, 0
    return int(xoff), int(yoff)


def _header(width, height, ftype, nimages, timestamp, comlen, xoff=0, yoff=0, marker=0):
    return HEADER.pack(b"IM", comlen, width, height, xoff, yoff, ftype,
                       nimages, 0, 0, float(timestamp), marker, b"\0" * 30)


class HisWriter:
    """Streaming HIS writer. The image count in the first header is patched on close().

    io_threads = 1 : frames are written one after another (fine for local disks).
    io_threads > 1 : every frame has a fixed place in the file (all frames have the same
        size), so several frames are written at the same time, each thread with its own
        file handle. On a network drive this keeps several writes in flight, as Explorer
        does when it copies, instead of waiting for each write to come back.
    unbuffered = True (with io_threads > 1): the stream is packed into 8 MB blocks that are
        written past the Windows file cache (FILE_FLAG_NO_BUFFERING), several at a time,
        as Explorer does for large files. Falls back to the cached writes if that fails.
        `mode` tells which way is used: "simple", "parallel" or "unbuffered".
    """

    def __init__(self, path, meta=None, bits=12, io_threads=1, unbuffered=False, block_mb=8):
        self.path = path
        self.meta = meta or {}
        self.bits = bits
        self.io_threads = max(1, int(io_threads))
        self.f = open(path, "wb", buffering=8 * 1024 * 1024)
        self.n = 0
        self._shape = None
        self._pool = None
        self._stream = None
        self.mode = "simple"
        if unbuffered and self.io_threads > 1:
            try:
                self._stream = AlignedStreamWriter(path, 0, threads=self.io_threads,
                                                   block=int(float(block_mb) * 1024 * 1024))
                self.mode = "unbuffered"
                return
            except OSError:
                self._stream = None              # e.g. the drive refuses unbuffered I/O
        if self.io_threads > 1:
            self.mode = "parallel"
            self._pool = ThreadPoolExecutor(max_workers=self.io_threads, thread_name_prefix="his-io")
            self._slots = threading.Semaphore(2 * self.io_threads)   # frames in flight
            self._local = threading.local()
            self._handles = []
            self._hlock = threading.Lock()
            self._err = None

    def write(self, img, timestamp=0.0, marker=0, done=None):
        """done: optional callback, called once the frame is on its way to the file
        (immediately with io_threads = 1, from an I/O thread otherwise)."""
        try:
            h, w = img.shape
            ftype = FILETYPE[img.dtype]
            xoff, yoff = sensor_offsets(self.meta)
            if self.n == 0:
                self._shape = (h, w, img.dtype)
                com = status_string(self.meta, w, h, xoff, yoff, self.bits,
                                    img.dtype.itemsize).encode("utf-8")
                head = _header(w, h, ftype, -1, timestamp, len(com), xoff, yoff, marker) + com
            else:
                if (h, w, img.dtype) != self._shape:
                    raise ValueError("image size changed during HIS sequence")
                head = _header(w, h, ftype, 0, timestamp, 0, xoff, yoff, marker)
            a = np.ascontiguousarray(img)
            if a.dtype.byteorder == ">":
                a = a.astype(a.dtype.newbyteorder("<"))
            data = memoryview(a).cast("B")                # no extra copy
        except BaseException:
            if done is not None:
                done()
            raise
        if self._stream is not None:
            try:
                self._stream.write(head)
                self._stream.write(data)            # copied into the write blocks here
            finally:
                if done is not None:
                    done()
            self.n += 1
            return
        if self._pool is None:
            try:
                self.f.write(head)
                self.f.write(data)
            finally:
                if done is not None:
                    done()
            self.n += 1
            return
        if self._err is not None:
            if done is not None:
                done()
            raise self._err
        if self.n == 0:
            off = 0
            self._first_len = len(head) + len(data)
            self._stride = HEADER.size + len(data)
        else:
            off = self._first_len + (self.n - 1) * self._stride
        self.n += 1
        self._slots.acquire()
        self._pool.submit(self._pwrite, off, head, data, a, done)

    def _handle(self):
        f = getattr(self._local, "f", None)
        if f is None:
            f = open(self.path, "r+b", buffering=0)
            self._local.f = f
            with self._hlock:
                self._handles.append(f)
        return f

    def _pwrite(self, off, head, data, keep, done):
        try:
            if self._err is None:
                f = self._handle()
                f.seek(off)
                for part in (head, data):
                    mv = memoryview(part)
                    while len(mv):
                        k = f.write(mv)
                        if not k:
                            raise OSError("write returned 0")
                        mv = mv[k:]
        except BaseException as e:  # noqa: BLE001
            if self._err is None:
                self._err = e
        finally:
            del keep                                       # the frame array may go now
            self._slots.release()
            if done is not None:
                done()

    def close(self):
        if self.f.closed:
            return
        err = None
        if self._stream is not None:
            end = None
            try:
                end = self._stream.close()
            except BaseException as e:  # noqa: BLE001
                err = e
            if end is None:
                end = self._stream.pos
            self.f.truncate(end)                  # remove the padding of the last block
        if self._pool is not None:
            self._pool.shutdown(wait=True)
            for f in self._handles:
                try:
                    f.close()
                except OSError as e:
                    err = err or e
            err = self._err or err
        self.f.flush()
        if self.n:
            self.f.seek(14)
            self.f.write(struct.pack("<i", self.n))
        self.f.close()
        if err is not None:
            raise err


def read_his(path, max_frames=None):
    """Read a (single channel) HIS file. Returns (frames ndarray, timestamps, first comment)."""
    frames, stamps, comment0 = [], [], ""
    with open(path, "rb") as f:
        while True:
            hdr = f.read(64)
            if len(hdr) < 64:
                break
            magic, comlen, w, h, xo, yo, ft, n, _, _, ts, marker, _ = HEADER.unpack(hdr)
            if magic != b"IM":
                raise ValueError(f"bad HIS header at frame {len(frames)}")
            com = f.read(comlen)
            if not frames:
                comment0 = com.decode("utf-8", errors="replace")
            dt = np.dtype(DTYPE[ft]).newbyteorder("<")
            data = np.frombuffer(f.read(w * h * dt.itemsize), dtype=dt).reshape(h, w)
            frames.append(data)
            stamps.append(ts)
            if max_frames and len(frames) >= max_frames:
                break
    return np.array(frames), np.array(stamps), comment0


def read_img(path):
    """Read a single ITEX .img file (8 / 16 / 32 bit).
    Returns (image, comment text, x offset, y offset)."""
    with open(path, "rb") as f:
        hdr = f.read(64)
        if len(hdr) < 64 or hdr[:2] != b"IM":
            raise ValueError("not an ITEX image (no 'IM' header)")
        comlen, w, h, xoff, yoff, ftype = struct.unpack("<HHHHHH", hdr[2:14])
        base = {0: np.uint8, 1: np.uint8, 2: np.uint16, 3: np.uint32}.get(ftype)
        if base is None:
            raise ValueError(f"ITEX file type {ftype} is not supported")
        comment = f.read(comlen).decode("utf-8", errors="replace")
        dt = np.dtype(base).newbyteorder("<")
        data = f.read(w * h * dt.itemsize)
    if w == 0 or h == 0 or len(data) < w * h * dt.itemsize:
        raise ValueError("the file is shorter than its header says")
    return np.frombuffer(data, dtype=dt).reshape(h, w).astype(base), comment, xoff, yoff


def write_img(path, img, meta=None, bits=12):
    """Write a single ITEX .img file (HiPic native single-image format)."""
    meta = meta or {}
    h, w = img.shape
    xoff, yoff = sensor_offsets(meta)
    com = status_string(meta, w, h, xoff, yoff, bits, img.dtype.itemsize).encode("utf-8")
    ftype = {1: 0, 2: 2, 4: 3}[img.dtype.itemsize]
    with open(path, "wb") as f:
        f.write(struct.pack("<2sHHHHHH", b"IM", len(com), w, h, xoff, yoff, ftype))
        f.write(b"\0" * (64 - 14))
        f.write(com)
        f.write(np.ascontiguousarray(img).astype("<" + img.dtype.str[1:], copy=False).tobytes())
