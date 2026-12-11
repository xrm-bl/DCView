"""Write-speed test without a camera:  DCView.exe --bench-write D:\\temp  [--gb 6] [--size 4096x2304]

Writes synthetic 16-bit frames to HIS files in the given folder with each of DCView's
write modes, prints / saves the speeds and deletes the test files. Separates the speed of
the drive (and DCView's writing) from the load of acquisition and display.

Each test ends with FlushFileBuffers, so data still waiting in the Windows file cache is
counted, and there is a pause between tests. The first mode is repeated at the end: if it
is much slower the second time, the drive itself slowed down (e.g. an SSD's fast cache
area was used up), and the order of the tests matters.
"""
import os
import shutil
import time

import numpy as np

from .hisfile import HisWriter, is_network_path, write_options

MODES = [  # label, io_threads, unbuffered
    ("simple (1 by 1)", 1, False),
    ("parallel x4", 4, False),
    ("unbuffered x4, 32 MB", 4, True),
    ("unbuffered x16, 32 MB", 16, True),
    ("simple again", 1, False),
]
PAUSE_S = 10


def _flush(path):
    """Wait until everything of the file has reached the drive."""
    with open(path, "r+b") as f:
        os.fsync(f.fileno())


def run(folder, gb=6.0, size=(2304, 4096), log=print):
    h, w = size
    fb = h * w * 2
    n = max(8, int(gb * 1024**3 // fb))
    free = shutil.disk_usage(folder).free
    if free < n * fb * 1.2:
        n = max(8, int(free / 1.2 // fb))
    rng = np.random.default_rng(0)
    frames = [rng.integers(0, 4096, (h, w), dtype=np.uint16) for _ in range(4)]
    auto = write_options(folder, "auto")
    auto_txt = "unbuffered" if auto["unbuffered"] else ("simple" if auto["io_threads"] == 1 else "parallel")
    out = [f"DCView write test  {time.strftime('%Y-%m-%d %H:%M:%S')}",
           f"folder: {folder}  ({'network drive' if is_network_path(folder) else 'local drive'}; "
           f"automatic choice: {auto_txt})",
           f"frame {w} x {h} x 16 bit = {fb / 1e6:.1f} MB, {n} frames = {n * fb / 1e9:.1f} GB per test, "
           f"flushed to the drive, {PAUSE_S} s pause between tests", ""]
    for line in out:
        log(line)

    buf = np.empty_like(frames[0])
    t = time.perf_counter()
    for i in range(50):
        np.copyto(buf, frames[i % 4])
    dt = time.perf_counter() - t
    line = f"{'memory copy (baseline)':24s} {50 * fb / dt / 1e6:8.0f} MB/s"
    log(line)
    out.append(line)

    for k, (label, threads, unbuf) in enumerate(MODES):
        if k:
            time.sleep(PAUSE_S)
        path = os.path.join(folder, "dcview_write_test.his")
        try:
            wr = HisWriter(path, {}, 16, io_threads=threads, unbuffered=unbuf, block_mb=32)
            t = time.perf_counter()
            for i in range(n):
                wr.write(frames[i % 4], i / 30.0)
            wr.close()
            _flush(path)
            dt = time.perf_counter() - t
            line = (f"{label:24s} {n * fb / dt / 1e6:8.0f} MB/s  "
                    f"({n * fb / dt / fb:5.1f} frames/s, mode {wr.mode})")
        except Exception as e:  # noqa: BLE001
            line = f"{label:24s}  failed: {e}"
        finally:
            try:
                os.remove(path)
            except OSError:
                pass
        log(line)
        out.append(line)
    return "\n".join(out)
