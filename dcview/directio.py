"""Sequential file writing that bypasses the Windows file cache (like Explorer's copy).

Writing through the file cache works well on local disks, but on a network drive the
data first piles up in the cache of this PC and is then sent by Windows at its own pace.
AlignedStreamWriter instead

* packs the byte stream into large blocks (BLOCK bytes, aligned to 4096 in memory),
* writes each full block with FILE_FLAG_NO_BUFFERING at its place in the file,
  several blocks at the same time from several threads (each with its own handle),
* writes the last partial block padded to 4096 bytes and finally cuts the file to its
  exact length.

Unbuffered I/O needs file offsets, lengths and memory addresses that are multiples of the
sector size; 4096 covers 512- and 4096-byte sectors and network drives.

On other systems (or if the unbuffered open fails) a portable backend with ordinary
positional writes is used, so the logic is the same everywhere.
"""
import os
import threading
from concurrent.futures import ThreadPoolExecutor

import numpy as np

ALIGN = 4096
BLOCK = 8 * 1024 * 1024          # bytes per write


def _aligned_buffer(nbytes):
    raw = np.empty(nbytes + ALIGN, np.uint8)
    off = (-raw.ctypes.data) % ALIGN
    return raw[off:off + nbytes]


# ------------------------------------------------------------------ backends
class _PortableFile:
    """Positional writes with an ordinary handle (used for tests and non-Windows)."""

    def __init__(self, path):
        self.f = open(path, "r+b", buffering=0)

    def pwrite(self, buf, offset):
        mv = memoryview(buf)
        if hasattr(os, "pwrite"):
            while len(mv):
                k = os.pwrite(self.f.fileno(), mv, offset)
                if k <= 0:
                    raise OSError("write returned 0")
                mv, offset = mv[k:], offset + k
        else:
            self.f.seek(offset)
            while len(mv):
                k = self.f.write(mv)
                if not k:
                    raise OSError("write returned 0")
                mv = mv[k:]

    def close(self):
        self.f.close()


class _WinUnbufferedFile:
    """CreateFileW(..., FILE_FLAG_NO_BUFFERING) + WriteFile at an explicit offset."""

    _k32 = None

    @classmethod
    def _lib(cls):
        if cls._k32 is None:
            import ctypes
            from ctypes import wintypes
            k = ctypes.WinDLL("kernel32", use_last_error=True)
            k.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                                      wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
            k.CreateFileW.restype = wintypes.HANDLE
            k.WriteFile.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD,
                                    ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]
            k.WriteFile.restype = wintypes.BOOL
            k.CloseHandle.argtypes = [wintypes.HANDLE]
            k.CloseHandle.restype = wintypes.BOOL
            cls._k32 = k
        return cls._k32

    def __init__(self, path):
        import ctypes
        from ctypes import wintypes
        k = self._lib()
        GENERIC_WRITE, SHARE_RW, OPEN_EXISTING = 0x40000000, 0x3, 3
        FILE_FLAG_NO_BUFFERING = 0x20000000
        h = k.CreateFileW(os.path.abspath(path), GENERIC_WRITE, SHARE_RW, None, OPEN_EXISTING,
                          FILE_FLAG_NO_BUFFERING, None)
        if h is None or h == wintypes.HANDLE(-1).value:
            raise OSError(ctypes.get_last_error(), "CreateFileW (unbuffered) failed", path)
        self.h = h

        class OVERLAPPED(ctypes.Structure):
            _fields_ = [("Internal", ctypes.c_size_t), ("InternalHigh", ctypes.c_size_t),
                        ("Offset", wintypes.DWORD), ("OffsetHigh", wintypes.DWORD),
                        ("hEvent", wintypes.HANDLE)]
        self._OV = OVERLAPPED
        self._ct = ctypes
        self._wt = wintypes

    def pwrite(self, buf, offset):
        ct, wt, k = self._ct, self._wt, self._lib()
        addr = buf.ctypes.data
        n = buf.nbytes
        while n:
            ov = self._OV()
            ov.Offset = offset & 0xFFFFFFFF
            ov.OffsetHigh = offset >> 32
            done = wt.DWORD(0)
            # synchronous handle + OVERLAPPED = write at that offset, returns when done
            if not k.WriteFile(self.h, ct.c_void_p(addr), n, ct.byref(done), ct.byref(ov)):
                raise OSError(ct.get_last_error(), "WriteFile (unbuffered) failed")
            if done.value == 0:
                raise OSError("WriteFile wrote 0 bytes")
            addr += done.value
            offset += done.value
            n -= done.value

    def close(self):
        if self.h:
            self._lib().CloseHandle(self.h)
            self.h = None


def default_backend():
    return _WinUnbufferedFile if os.name == "nt" else _PortableFile


# ------------------------------------------------------------------ stream writer
class AlignedStreamWriter:
    """Append bytes to a file (from offset `start`, a multiple of ALIGN) with several
    unbuffered writes in flight. Call write() from one thread; close() returns the end."""

    def __init__(self, path, start=0, threads=4, block=BLOCK, backend=None):
        if start % ALIGN:
            raise ValueError("start must be a multiple of 4096")
        self.path = path
        self.backend = backend or default_backend()
        self.threads = max(1, int(threads))
        self.block = int(block) // ALIGN * ALIGN
        self.pos = start                      # stream position (bytes written so far)
        self._blk_off = start                 # file offset of the current block
        self._nblocks = 2 * self.threads + 2
        self._free = [_aligned_buffer(self.block) for _ in range(self._nblocks)]
        self._free_lock = threading.Lock()
        self._slots = threading.Semaphore(self._nblocks)
        self._slots.acquire()
        self._cur = self._take()
        self._fill = 0
        self._pool = ThreadPoolExecutor(max_workers=self.threads, thread_name_prefix="direct-io")
        self._local = threading.local()
        self._handles = []
        self._hlock = threading.Lock()
        self.error = None
        self._probe()                         # fail early if unbuffered open does not work

    def _probe(self):
        h = self.backend(self.path)
        with self._hlock:
            self._handles.append(h)
        self._local.h = h

    def _take(self):
        with self._free_lock:
            return self._free.pop()

    def _give(self, buf):
        with self._free_lock:
            self._free.append(buf)
        self._slots.release()

    def _handle(self):
        h = getattr(self._local, "h", None)
        if h is None:
            h = self.backend(self.path)
            self._local.h = h
            with self._hlock:
                self._handles.append(h)
        return h

    def _job(self, buf, nbytes, offset):
        try:
            if self.error is None:
                self._handle().pwrite(buf[:nbytes], offset)
        except BaseException as e:  # noqa: BLE001
            if self.error is None:
                self.error = e
        finally:
            self._give(buf)

    def _flush_block(self, nbytes):
        """Send the current block (nbytes rounded up to ALIGN) and start a new one."""
        n_al = -(-nbytes // ALIGN) * ALIGN
        if n_al > nbytes:
            self._cur[nbytes:n_al] = 0
        self._pool.submit(self._job, self._cur, n_al, self._blk_off)
        self._blk_off += self.block
        self._slots.acquire()                 # wait for a free block (bounded memory)
        self._cur = self._take()
        self._fill = 0

    def write(self, data):
        if self.error is not None:
            raise self.error
        mv = memoryview(data).cast("B")
        while len(mv):
            k = min(len(mv), self.block - self._fill)
            self._cur[self._fill:self._fill + k] = np.frombuffer(mv[:k], np.uint8)
            self._fill += k
            self.pos += k
            mv = mv[k:]
            if self._fill == self.block:
                self._flush_block(self.block)

    def close(self):
        """Write what is left (padded), wait, close the handles. Returns the exact end
        of the stream; the caller cuts the file to that length."""
        try:
            if self._fill and self.error is None:
                n_al = -(-self._fill // ALIGN) * ALIGN
                self._cur[self._fill:n_al] = 0
                self._pool.submit(self._job, self._cur, n_al, self._blk_off)
                self._cur = None
            self._pool.shutdown(wait=True)
        finally:
            for h in self._handles:
                try:
                    h.close()
                except OSError:
                    pass
        if self.error is not None:
            raise self.error
        return self.pos
