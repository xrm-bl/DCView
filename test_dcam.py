"""Hardware check without GUI: open camera, grab frames, report.

    python test_dcam.py [--frames 200] [--exposure 10]
"""
import argparse
import time

import numpy as np

from dcview.dcam import list_cameras, open_camera


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--index", type=int, default=0)
    ap.add_argument("--frames", type=int, default=200)
    ap.add_argument("--exposure", type=float, default=10.0, help="ms")
    a = ap.parse_args()

    for i, model, serial, bus in list_cameras():
        print(f"camera #{i}: {model}  {serial}  [{bus}]")
    cam = open_camera(a.index)
    try:
        print("model   :", cam.model)
        print("serial  :", cam.serial)
        print("sensor  :", cam.sensor_size())
        print("exposure:", cam.set_exposure(a.exposure / 1000), "s")
        print("shape   :", cam.image_shape())
        print("temp    :", cam.get_temperature())
        print("fps(int):", cam.get_framerate())
        nbuf = 64
        cam.alloc(nbuf)
        cam.start()
        t0 = time.perf_counter()
        got, last_fs, gaps = 0, None, 0
        processed = 0
        while got < a.frames:
            if cam.wait_frame(2000) <= 0:
                print("timeout"); break
            newest, count = cam.transferinfo()
            for k in range(max(processed, count - nbuf + 2), count):
                img, ts, fs = cam.get_frame(k % nbuf)
                if last_fs is not None and fs != last_fs + 1:
                    gaps += 1
                last_fs = fs
                got += 1
            processed = count
        dt = time.perf_counter() - t0
        cam.stop()
        print(f"frames {got} in {dt:.2f}s = {got/dt:.1f} fps, framestamp gaps {gaps}")
        print("last frame dtype/shape/min/mean/max:",
              img.dtype, img.shape, img.min(), f"{img.mean():.1f}", img.max())
    finally:
        cam.close()


if __name__ == "__main__":
    main()
