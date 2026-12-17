"""
Record several HIS files in a row through DCView's remote commands.

For each file:
    1. storage = HIS, file name set
    2. internal trigger          -> wait (default 10 s)
    3. external trigger          -> wait (default 10 s)
    4. start recording (SeqStart)
    5. end of recording          (after --frames frames, or after --duration seconds)

    py remote_his_series.py D:\\data\\scan --count 5 --frames 1800
        -> D:\\data\\scan001.his ... scan005.his, 1800 frames each
    py remote_his_series.py D:\\data\\scan --count 3 --start 10 --duration 30
        -> scan010.his ... scan012.his, each stopped 30 s after the start
    py remote_his_series.py --files D:\\data\\a.his D:\\data\\b.his --frames 100
        -> the file names as given

Start DCView first and tick "Enable RemoteEx-compatible server" in the Remote tab.
Only the Python standard library is needed.  Ctrl+C stops the recording and exits.
"""
import argparse
import socket
import sys
import time


class RemoteError(RuntimeError):
    pass


class DCView:
    """Minimal client for the command port (the same as the example in REMOTE_COMMANDS.md)."""

    def __init__(self, host="127.0.0.1", port=1001):
        self.s = socket.create_connection((host, port), timeout=10)
        self.s.settimeout(60)
        self.buf = b""
        self._line()                                  # "RemoteEx Ready"

    def _line(self):
        while b"\r" not in self.buf:
            chunk = self.s.recv(4096)
            if not chunk:
                raise ConnectionError("DCView closed the connection")
            self.buf += chunk
        line, self.buf = self.buf.split(b"\r", 1)
        return line.decode("utf-8", errors="replace")

    def cmd(self, text):
        """Send one command; return the values after the command name.  Error -> RemoteError."""
        self.s.sendall((text + "\r").encode("utf-8"))
        while True:
            r = self._line()
            if r.startswith("4,"):                    # message sent by DCView on its own
                continue
            p = r.split(",")
            if p[0] != "0":
                raise RemoteError(f"{text}  ->  {r}")
            return p[2:]


def log(text):
    print(time.strftime("%H:%M:%S"), text, flush=True)


def sleep(seconds, what):
    if seconds > 0:
        log(f"  wait {seconds:g} s ({what})")
        time.sleep(seconds)


def wait_idle(cam, timeout):
    """Wait until the sequence has finished.  timeout 0 = no limit."""
    t0 = time.monotonic()
    while cam.cmd("SeqStatus()")[0] != "idle":
        if timeout and time.monotonic() - t0 > timeout:
            return False
        time.sleep(0.2)
    return True


def record_one(cam, path, a):
    log(f"file {path}")
    # 1. HIS, file name
    cam.cmd("SeqParamSet(StoreTo,HD <streaming, LIVE only>)")
    cam.cmd(f"SeqParamSet(FirstImgToStore,{path})")
    cam.cmd(f"SeqParamSet(NoOfLoops,{a.frames})")
    # 2. internal trigger
    cam.cmd("CamParamSet(Setup,TimingMode,Internal timing)")
    log("  internal trigger")
    sleep(a.wait_internal, "internal trigger")
    # 3. external trigger
    cam.cmd("CamParamSet(Setup,TimingMode,External timing)")
    log("  external trigger")
    sleep(a.wait_external, "external trigger")
    # 4. start; wait until the camera really waits for triggers
    cam.cmd("SeqStart()")
    t0 = time.monotonic()
    while True:
        st = cam.cmd("AsyncCommandStatus()")
        if st[:3] == ["1", "0", "1"]:
            break
        if st[0] == "0":                              # already over (or the start failed)
            break
        if time.monotonic() - t0 > 30:
            raise RemoteError("SeqStart: the camera did not start within 30 s")
        time.sleep(0.05)
    log("  recording started" + (f" ({a.frames} frames)" if a.frames else ""))
    # 5. end
    if a.duration > 0:
        t0 = time.monotonic()
        while time.monotonic() - t0 < a.duration:
            if cam.cmd("SeqStatus()")[0] == "idle":   # reached --frames before the time
                break
            time.sleep(0.2)
        else:
            cam.cmd("SeqStop()")
    if not wait_idle(cam, 0 if a.duration > 0 else a.timeout):
        cam.cmd("SeqStop()")
        wait_idle(cam, 0)
        n = cam.cmd("SeqParamGet(NumberOfSamples)")[0]
        raise RemoteError(f"no end within {a.timeout:g} s; stopped at {n} frames ({path})")
    n = cam.cmd("SeqParamGet(NumberOfSamples)")[0]
    log(f"  recording finished: {n} frames")
    return int(n)


def main():
    ap = argparse.ArgumentParser(
        description="Record several HIS files in a row with DCView "
                    "(internal trigger -> wait -> external trigger -> wait -> record).")
    ap.add_argument("base", nargs="?",
                    help=r"folder and prefix, e.g. D:\data\scan  ->  scan001.his, scan002.his, ...")
    ap.add_argument("--count", type=int, default=1, help="number of files (default 1)")
    ap.add_argument("--start", type=int, default=1, help="first number (default 1)")
    ap.add_argument("--digits", type=int, default=3, help="digits of the number (default 3)")
    ap.add_argument("--files", nargs="+", metavar="FILE",
                    help="give the file names one by one instead of base / --count")
    ap.add_argument("--frames", type=int, default=0,
                    help="frames per file; the recording ends by itself (0 = until --duration)")
    ap.add_argument("--duration", type=float, default=0,
                    help="stop the recording this many seconds after the start")
    ap.add_argument("--wait-internal", type=float, default=10,
                    help="wait after setting the internal trigger [s] (default 10)")
    ap.add_argument("--wait-external", type=float, default=10,
                    help="wait after setting the external trigger [s] (default 10)")
    ap.add_argument("--timeout", type=float, default=0,
                    help="with --frames only: give up after this many seconds (0 = no limit)")
    ap.add_argument("--keep-external", action="store_true",
                    help="leave the external trigger on at the end (default: back to internal)")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=1001)
    a = ap.parse_args()

    if a.files:
        if a.base:
            ap.error("give either base or --files, not both")
        files = [f if f.lower().endswith(".his") else f + ".his" for f in a.files]
    elif a.base:
        if a.count < 1:
            ap.error("--count must be 1 or more")
        base = a.base[:-4] if a.base.lower().endswith(".his") else a.base
        files = [f"{base}{a.start + i:0{a.digits}d}.his" for i in range(a.count)]
    else:
        ap.error("give base (e.g. D:\\data\\scan) or --files")
    if a.frames < 0 or a.duration < 0:
        ap.error("--frames and --duration must not be negative")
    if a.frames == 0 and a.duration == 0:
        ap.error("give --frames (number of frames) or --duration (seconds), or both")

    try:
        cam = DCView(a.host, a.port)
    except OSError as e:
        print(f"Cannot connect to {a.host}:{a.port} ({e}).")
        print("Start DCView and tick 'Enable RemoteEx-compatible server' in the Remote tab.")
        return 1
    log("connected: " + ",".join(cam.cmd("Appinfo(version)")))

    rc = 0
    try:
        if cam.cmd("SeqStatus()")[0] != "idle":
            raise RemoteError("DCView is recording now; stop it first")
        for i, path in enumerate(files, 1):
            log(f"--- {i} / {len(files)}")
            record_one(cam, path, a)
        log("all done")
    except KeyboardInterrupt:
        log("interrupted")
        rc = 130
    except (RemoteError, OSError) as e:
        log(f"ERROR: {e}")
        rc = 1
    # leave the camera in a defined state
    try:
        if cam.cmd("SeqStatus()")[0] != "idle":
            cam.cmd("SeqStop()")
            wait_idle(cam, 10)
        if not a.keep_external:
            cam.cmd("CamParamSet(Setup,TimingMode,Internal timing)")
            log("internal trigger (end)")
    except (RemoteError, OSError) as e:
        log(f"ERROR while cleaning up: {e}")
        rc = rc or 1
    return rc


if __name__ == "__main__":
    sys.exit(main())
