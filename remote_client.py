"""
Interactive client for testing DCView's RemoteEx-compatible commands.

    py remote_client.py                    # connect to this PC (127.0.0.1)
    py remote_client.py 192.168.0.10       # connect to another PC
    py remote_client.py --cmd 1001 --data 1002

Type a command such as  AcqStart(Live)  and press Enter; the response is printed.
Messages sent by DCView on its own (error code 4, e.g. "Sequence finished") are shown too.
ImgDataGet(current,data) also reads the image from the data port and saves it as
remote_image.tif (or .npy if tifffile is not installed).
Type  help  for examples,  quit  to exit.
"""
import argparse
import socket
import sys
import threading
import time

EXAMPLES = """\
  Appinfo(type)
  AcqStart(Live)              AcqStatus()              AcqStop()
  AcqStart(Acquire)
  CamParamSet(Live,Exposure,20ms)       CamParamGet(Live,Exposure)
  CamParamSet(Live,Gain,10)
  CamParamSet(Setup,TimingMode,External timing)    CamParamSet(Setup,TimingMode,Internal timing)
  CamParamSet(Setup,TriggerMode,Edge trigger)      CamParamSet(Setup,TriggerPolarity,pos.)
  SeqParamSet(StoreTo,HD <streaming, LIVE only>)   (HIS)
  SeqParamSet(StoreTo,HD <individual files, all modes>)   (TIFF sequence)
  SeqParamSet(StoreTo,RAM)
  SeqParamSet(FirstImgToStore,C:\\data\\test001.his)
  SeqParamSet(NoOfLoops,100)
  SeqStart()   SeqStatus()   SeqStop()   SeqParamGet(NumberOfSamples)
  SeqSave(HIS,C:\\data\\ram001.his,0)    SeqDelete()
  CamParamSet(AI,NrExposures,10)   AcqStart(AI)
  ImgRoiSet(current,0,4,100,100,200,150)   ImgRoiGet(current,0)
  ImgAnalyze(current,mean,0,100,100,200,150)
  ImgSave(current,TIF,C:\\data\\one.tif,1)
  ImgDataGet(current,data)
  DispParamSet(Rotation,90)   DispParamSet(FlipH,1)
"""


class Client:
    def __init__(self, host, cmd_port, data_port):
        self.c = socket.create_connection((host, cmd_port), timeout=5)
        self.c.settimeout(None)
        self.buf = b""
        self.lock = threading.Condition()
        self.responses = []
        print("command port:", self._read_line_blocking())
        try:
            self.d = socket.create_connection((host, data_port), timeout=5)
            self.d.settimeout(None)
            hello = b""
            while not hello.endswith(b"\r"):
                hello += self.d.recv(1)
            print("data port   :", hello.decode().strip())
        except OSError as e:
            self.d = None
            print("data port   : not connected (", e, ")")
        threading.Thread(target=self._reader, daemon=True).start()

    def _read_line_blocking(self):
        while b"\r" not in self.buf:
            chunk = self.c.recv(4096)
            if not chunk:
                raise ConnectionError("closed")
            self.buf += chunk
        line, self.buf = self.buf.split(b"\r", 1)
        return line.decode("utf-8", errors="replace")

    def _reader(self):
        try:
            while True:
                line = self._read_line_blocking()
                if line.startswith("4,"):
                    print(f"\n  [message] {line}\n> ", end="", flush=True)
                    continue
                with self.lock:
                    self.responses.append(line)
                    self.lock.notify_all()
        except (OSError, ConnectionError):
            print("\nconnection closed")
            with self.lock:
                self.responses.append(None)
                self.lock.notify_all()

    def send(self, text, timeout=120):
        with self.lock:
            self.responses.clear()
        self.c.sendall((text + "\r").encode("utf-8"))
        with self.lock:
            if not self.lock.wait_for(lambda: self.responses, timeout):
                return "(no response)"
            return self.responses.pop(0)

    def read_image(self, w, h, bpp):
        n = w * h * bpp
        data = b""
        while len(data) < n:
            chunk = self.d.recv(min(1 << 20, n - len(data)))
            if not chunk:
                break
            data += chunk
        return data


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("host", nargs="?", default="127.0.0.1")
    ap.add_argument("--cmd", type=int, default=1001)
    ap.add_argument("--data", type=int, default=1002)
    a = ap.parse_args()
    try:
        cl = Client(a.host, a.cmd, a.data)
    except OSError as e:
        print(f"Cannot connect to {a.host}:{a.cmd} ({e}).")
        print("Start DCView and tick 'Enable RemoteEx-compatible server' in the Remote tab.")
        return 1
    print("Type a command (help = examples, quit = exit)")
    while True:
        try:
            text = input("> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not text:
            continue
        if text.lower() in ("quit", "exit", "q"):
            break
        if text.lower() in ("help", "?"):
            print(EXAMPLES)
            continue
        t0 = time.perf_counter()
        r = cl.send(text)
        if r is None:
            break
        print(f"  {r}    ({(time.perf_counter() - t0) * 1000:.0f} ms)")
        if text.lower().startswith("imgdataget") and r.startswith("0,") and cl.d is not None:
            p = r.split(",")
            w, h, bpp = int(p[2]), int(p[3]), int(p[4])
            raw = cl.read_image(w, h, bpp)
            try:
                import numpy as np
                img = np.frombuffer(raw, dtype="<u%d" % bpp).reshape(h, w)
                print(f"  image {w}x{h}, {8 * bpp} bit, min {img.min()} mean {img.mean():.1f} max {img.max()}")
                try:
                    import tifffile
                    tifffile.imwrite("remote_image.tif", img)
                    print("  saved remote_image.tif")
                except ImportError:
                    np.save("remote_image.npy", img)
                    print("  saved remote_image.npy")
            except ImportError:
                print(f"  received {len(raw)} bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
