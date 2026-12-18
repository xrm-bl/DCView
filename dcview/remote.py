"""
RemoteEx-compatible TCP control for DCView.

Protocol (HiPic RemoteEx Programmer's Handbook):
  * command port (default 1001): text commands like  AcqStart(Live)<CR>
    responses   "ErrorCode,CommandName[,values...]"<CR>
    on connect the server sends "RemoteEx Ready"<CR>
  * data port (default 1002): binary data for ImgDataGet;
    on connect the server sends "RemoteEx Data Ready"<CR>
  Error codes: 0 ok, 1 invalid syntax, 2 unknown command/parameter,
  3 not possible now, 6 missing parameter, 7 cannot execute,
  8 error during execution, 9 cannot send data, 10 value out of range.

Commands are executed in the GUI thread (signal + wait), so the GUI and the
remote client always see the same state.
"""
import math
import os
import re
import socket
import threading
import time

from pyqtgraph.Qt import QtCore

from .roi import HIPIC_TYPE, TYPE_FROM_HIPIC, centroid

OK, SYNTAX, UNKNOWN, NOTPOSSIBLE, MISSING, CANNOT, EXECERR, NODATA, RANGE = 0, 1, 2, 3, 6, 7, 8, 9, 10

_CMD_RE = re.compile(r"^\s*([A-Za-z][A-Za-z0-9_]*)\s*\((.*)\)\s*$", re.S)


class CommLog:
    """Communication log in files, one file per day: <folder>/remote_YYYYMMDD.log
    (folder = "log" next to DCView.exe).  Each line: date, time with ms, text."""

    def __init__(self, folder=None):
        if folder is None:
            from .i18n import app_dir
            folder = os.path.join(app_dir(), "log")
        self.folder = folder
        self.enabled = False
        self.error = ""
        self._f = None
        self._day = None
        self._lock = threading.Lock()

    def path(self, t=None):
        return os.path.join(self.folder, time.strftime("remote_%Y%m%d.log", time.localtime(t)))

    def start(self, note="log on"):
        """Returns None, or the reason why the file cannot be written."""
        if self.enabled:
            return None
        try:
            self._write(time.time(), note)
        except OSError as e:
            self._close()
            self.error = str(e)
            return self.error
        self.enabled = True
        self.error = ""
        return None

    def stop(self, note="log off"):
        if not self.enabled:
            return
        self.write(time.time(), note)
        self.enabled = False
        self._close()

    def write(self, t, text):
        """Never raises: a failure switches the log off (see .error)."""
        if not self.enabled:
            return
        try:
            self._write(t, text)
        except OSError as e:
            self.enabled = False
            self.error = str(e)
            self._close()

    def _write(self, t, text):
        with self._lock:
            lt = time.localtime(t)
            day = time.strftime("%Y%m%d", lt)
            if self._f is None or day != self._day:      # first line, or the date has changed
                if self._f is not None:
                    self._f.close()
                    self._f = None
                os.makedirs(self.folder, exist_ok=True)
                self._f = open(self.path(t), "a", encoding="utf-8")
                self._day = day
            stamp = time.strftime("%Y-%m-%d %H:%M:%S", lt) + ".%03d" % (int(t * 1000) % 1000)
            self._f.write(f"{stamp} {text}\n")
            self._f.flush()

    def _close(self):
        with self._lock:
            if self._f is not None:
                try:
                    self._f.close()
                except OSError:
                    pass
                self._f = None


class Request:
    def __init__(self, text):
        self.text = text
        self.result = None
        self.event = threading.Event()


class RemoteServer(QtCore.QObject):
    request = QtCore.Signal(object)
    clientsChanged = QtCore.Signal(int, int)    # command clients, data clients
    logged = QtCore.Signal(str)
    logFailed = QtCore.Signal(str)              # the communication log file could not be written

    def __init__(self, cmd_port=1001, data_port=1002, host="127.0.0.1", allowed=None, parent=None):
        """host: "127.0.0.1" = this PC only, "0.0.0.0" = all networks.
        allowed: list of client addresses (wildcards like 192.168.1.* allowed); empty = any."""
        super().__init__(parent)
        self.host = host
        self.allowed = [a.strip() for a in (allowed or []) if a.strip()]
        self.cmd_port = cmd_port
        self.data_port = data_port
        self._socks = []
        self._cmd_clients = set()
        self._data_clients = set()
        self._lock = threading.Lock()
        self._send_lock = threading.Lock()   # keeps successive data blocks in order
        self._running = False
        self.comm_log = None                 # CommLog; written directly from the threads

    def _log(self, text):
        """One line for the communication log file, with the time of this very moment."""
        log = self.comm_log
        if log is not None and log.enabled:
            log.write(time.time(), text)
            if not log.enabled:              # writing failed: the log has switched itself off
                self.logFailed.emit(log.error)

    # ----------------------------------------------------------- control
    def start(self):
        self._running = True
        for port, handler in ((self.cmd_port, self._cmd_client), (self.data_port, self._data_client)):
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            s.bind((self.host, port))
            s.listen(4)
            self._socks.append(s)
            threading.Thread(target=self._accept, args=(s, handler), daemon=True).start()
        scope = "this PC only" if self.host.startswith("127.") else "all networks"
        extra = f", allowed: {', '.join(self.allowed)}" if self.allowed and not self.host.startswith("127.") else ""
        self.logged.emit(f"listening on ports {self.cmd_port} / {self.data_port} ({scope}{extra})")
        self._log(f"server started: ports {self.cmd_port} / {self.data_port} ({scope}{extra})")

    def stop(self):
        self._running = False
        for s in self._socks:
            try:
                s.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                s.close()
            except OSError:
                pass
        self._socks = []
        with self._lock:
            for c in list(self._cmd_clients) + list(self._data_clients):
                try:
                    c.close()
                except OSError:
                    pass
            self._cmd_clients.clear()
            self._data_clients.clear()
        self.clientsChanged.emit(0, 0)
        self._log("server stopped")

    def send_data(self, payload):
        """Queue binary data for all data-port clients (sent from a background thread so
        the GUI never blocks on a slow reader). Returns the number of clients."""
        with self._lock:
            clients = list(self._data_clients)

        def worker(c):
            with self._send_lock:
                try:
                    c.sendall(payload)
                except OSError:
                    self._drop(c, data=True)

        for c in clients:
            threading.Thread(target=worker, args=(c,), daemon=True).start()
        if clients:
            self._log(f"data port: {len(payload)} bytes to {len(clients)} client(s)")
        return len(clients)

    def message(self, text):
        """Send an unsolicited message (error code 4) to all command clients."""
        with self._lock:
            clients = list(self._cmd_clients)
        self._log(f"all ({len(clients)}) < 4,{text}")
        for c in clients:
            try:
                c.sendall(f"4,{text}\r".encode("utf-8"))
            except OSError:
                self._drop(c)

    # ---------------------------------------------------------- threads
    def _accept(self, s, handler):
        while self._running:
            try:
                c, addr = s.accept()
            except OSError:
                break
            if not self._is_allowed(addr[0]):
                self.logged.emit(f"refused connection from {addr[0]} (not in allowed list)")
                self._log(f"{addr[0]}:{addr[1]} refused (not in allowed list)")
                try:
                    c.close()
                except OSError:
                    pass
                continue
            c.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            threading.Thread(target=handler, args=(c, addr), daemon=True).start()

    def _is_allowed(self, ip):
        if not self.allowed or ip in ("127.0.0.1", "::1"):
            return True
        import fnmatch
        return any(fnmatch.fnmatch(ip, pat) for pat in self.allowed)

    def _emit_clients(self):
        with self._lock:
            n1, n2 = len(self._cmd_clients), len(self._data_clients)
        self.clientsChanged.emit(n1, n2)

    def _drop(self, c, data=False):
        with self._lock:
            (self._data_clients if data else self._cmd_clients).discard(c)
        try:
            c.close()
        except OSError:
            pass
        self._emit_clients()

    def _data_client(self, c, addr):
        with self._lock:
            self._data_clients.add(c)
        self._emit_clients()
        self.logged.emit(f"data port connected: {addr[0]}")
        self._log(f"{addr[0]}:{addr[1]} data port connected")
        try:
            c.sendall(b"RemoteEx Data Ready\r")
            while self._running:
                if not c.recv(4096):      # we only send on this port
                    break
        except OSError:
            pass
        self._log(f"{addr[0]}:{addr[1]} data port closed")
        self._drop(c, data=True)

    def _cmd_client(self, c, addr):
        with self._lock:
            self._cmd_clients.add(c)
        self._emit_clients()
        self.logged.emit(f"command port connected: {addr[0]}")
        who = f"{addr[0]}:{addr[1]}"
        self._log(f"{who} command port connected")
        buf = b""
        try:
            c.sendall(b"RemoteEx Ready\r")
            while self._running:
                chunk = c.recv(4096)
                if not chunk:
                    break
                buf += chunk
                while True:
                    m = re.search(rb"[\r\n]", buf)
                    if not m:
                        break
                    line, buf = buf[:m.start()], buf[m.end():]
                    text = line.decode("utf-8", errors="replace").strip()
                    if not text:
                        continue
                    req = Request(text)
                    self._log(f"{who} > {text}")
                    self.request.emit(req)
                    if not req.event.wait(120):
                        req.result = f"{CANNOT},{text.split('(')[0]},timeout"
                    self.logged.emit(f"> {text}   < {req.result}")
                    self._log(f"{who} < {req.result}")
                    c.sendall((req.result + "\r").encode("utf-8"))
        except OSError:
            pass
        self.logged.emit(f"command port closed: {addr[0]}")
        self._log(f"{who} command port closed")
        self._drop(c)


# ====================================================================== helpers
def split_args(s):
    s = s.strip()
    if not s:
        return []
    return [a.strip() for a in s.split(",")]


def parse_bool(v):
    v = str(v).strip().lower()
    if v in ("true", "on", "yes"):
        return True
    if v in ("false", "off", "no"):
        return False
    try:
        return float(v) != 0
    except ValueError:
        raise ValueError(f"not a boolean: {v}")


_UNITS = {"ns": 1e-9, "us": 1e-6, "µs": 1e-6, "ms": 1e-3, "s": 1.0, "m": 60.0, "h": 3600.0}


def parse_time_s(v):
    """'10ms', '10 ms', '0.5s', '200us' -> seconds. A bare number is taken as ms (HiPic style)."""
    m = re.match(r"^\s*([-+0-9.eE]+)\s*([a-zµ]*)\s*$", str(v))
    if not m:
        raise ValueError(f"bad time: {v}")
    num, unit = float(m.group(1)), m.group(2).lower() or "ms"
    if unit not in _UNITS:
        raise ValueError(f"bad unit: {unit}")
    return num * _UNITS[unit]


def fmt_ms(sec):
    return f"{sec * 1000:.6g} ms"


# ====================================================================== commands
class RemoteCommands:
    """Translates RemoteEx commands into MainWindow API calls (runs in GUI thread)."""

    APP_NAME = "DCView"   # default answer of Appinfo(type); settings key "remote_appinfo"

    def __init__(self, win):
        self.win = win
        self.table = {
            "appinfo": self.appinfo, "appstart": self.ok, "append": self.ok,
            "appshowentry": self.ok, "shutdown": self.ok, "status": self.status, "stop": self.stop,
            "asynccommandstatus": self.asyncstatus,
            "remotelogset": self.remotelogset, "remotelogget": self.remotelogget,
            "acqstart": self.acqstart, "acqstop": self.acqstop, "acqstatus": self.acqstatus,
            "acqparamget": self.acqparamget, "acqparamset": self.acqparamset,
            "acqparamslist": self.acqparamslist,
            "camparamget": self.camparamget, "camparamset": self.camparamset,
            "camparamslist": self.camparamslist,
            "seqparamget": self.seqparamget, "seqparamset": self.seqparamset,
            "seqparamslist": self.seqparamslist,
            "seqstart": self.seqstart, "seqstop": self.seqstop, "seqstatus": self.seqstatus,
            "seqsave": self.seqsave, "seqdelete": self.seqdelete,
            "seqimgexist": self.seqimgexist,
            "imgsave": self.imgsave, "imgdataget": self.imgdataget,
            "imgroiget": self.imgroiget, "imgroiset": self.imgroiset,
            "imgroilistget": self.imgroilistget, "imgroianalyze": self.imgroianalyze,
            "imgcentroidget": self.imgcentroidget,
            "imgroiselectedroiget": self.imgroiselget, "imgroiselectedroiset": self.imgroiselset,
            "imganalyze": self.imganalyze, "imgdatapointintensityget": self.imgpoint,
            "lutsetauto": self.lutsetauto,
            "dispparamget": self.dispparamget, "dispparamset": self.dispparamset,
        }

    # ---------------------------------------------------------------- entry
    def execute(self, text):
        m = _CMD_RE.match(text)
        if not m:
            return f"{SYNTAX},{text},Invalid syntax"
        name, args = m.group(1), split_args(m.group(2))
        fn = self.table.get(name.lower())
        if fn is None:
            return f"{UNKNOWN},{name},Unknown command"
        try:
            res = fn(name, args)
        except IndexError:
            return f"{MISSING},{name},Missing parameter"
        except ValueError as e:
            return f"{RANGE},{name},{e}"
        except Exception as e:  # noqa: BLE001
            return f"{EXECERR},{name},{e}"
        if res is None:
            return f"{OK},{name}"
        if isinstance(res, tuple):     # (code, text)
            code, msg = res
            return f"{code},{name}" + (f",{msg}" if msg != "" else "")
        return f"{OK},{name},{res}"

    # ---------------------------------------------------------------- general
    def ok(self, name, a):
        return None

    def appinfo(self, name, a):
        what = (a[0] if a else "type").lower()
        if what == "type":
            return self.win.s.get("remote_appinfo") or self.APP_NAME
        if what == "version":
            from . import __version__
            return f"DCView {__version__}"
        if what == "directory":
            from .i18n import app_dir
            return app_dir()
        if what == "date":
            return "2026"
        return (UNKNOWN, f"unknown parameter {a[0]}")

    def remotelogset(self, name, a):
        """RemoteLogSet(1/0) — communication log file on / off (DCView extension)."""
        err = self.win.api_set_remote_log(parse_bool(a[0]), "remote command")
        return (CANNOT, err) if err else None

    def remotelogget(self, name, a):
        log = self.win.comm_log
        return f"{1 if log.enabled else 0},{log.path()}"

    def _busy(self):
        w = self.win
        if w.is_recording():
            return "busy," + w.api_seq_activity()
        if w.is_live():
            return "busy,Live"
        return "idle"

    def status(self, name, a):
        return self._busy()

    def stop(self, name, a):
        self.win.api_seq_stop()
        return None

    def asyncstatus(self, name, a):
        """iPending,iPreparing,iActive,sCommand (HiPic): iPreparing is 1 from the response of
        AcqStart / SeqStart until the camera capture really runs."""
        pending, preparing, active, command = self.win.api_async_status()
        return f"{int(pending)},{int(preparing)},{int(active)},{command}"

    # ---------------------------------------------------------------- acquisition
    def acqstart(self, name, a):
        mode = (a[0] if a else "live").lower()
        if self.win.is_recording():
            return (NOTPOSSIBLE, "sequence running")
        if mode == "live":
            self.win.api_live_start()
        elif mode in ("acquire", "singlelive"):
            self.win.api_acquire_single()
        elif mode == "ai":
            err = self.win.api_integrate()
            if err:
                return (CANNOT, err)
        else:
            return (UNKNOWN, f"mode {a[0]} not supported")
        return None

    def acqstop(self, name, a):
        w = self.win.writer
        if w is not None and w.kind == "AI":
            self.win.api_ai_stop()
            return None
        if self.win.is_recording():
            return (NOTPOSSIBLE, "sequence running, use SeqStop")
        self.win.api_live_stop()
        return None

    def acqstatus(self, name, a):
        w = self.win.writer
        if w is not None and w.kind == "AI":
            return "busy,AI"
        if self.win.is_live() and not self.win.is_recording():
            return "busy,Live"
        return "idle"

    # ---------------------------------------------------------------- camera
    def acqparamslist(self, name, a):
        return "2,32BitInAI,MeanInAI"

    def acqparamget(self, name, a):
        p = a[0].lower()
        if p == "32bitinai":
            return "1" if self.win.ai_32.isChecked() else "0"
        if p == "meaninai":
            return "1" if self.win.ai_mean.isChecked() else "0"
        return (UNKNOWN, f"unknown parameter {a[0]}")

    def acqparamset(self, name, a):
        p, v = a[0].lower(), a[1]
        if p == "32bitinai":
            self.win.ai_32.setChecked(parse_bool(v))
        elif p == "meaninai":
            self.win.ai_mean.setChecked(parse_bool(v))
        else:
            return (UNKNOWN, f"unknown parameter {a[0]}")
        return None

    CAM_PARAMS = ["Exposure", "Gain", "ContrastGain", "TimingMode", "TriggerMode",
                  "TriggerPolarity", "Binning", "ScanMode", "HOffs", "HWidth", "VOffs",
                  "VWidth", "CameraName", "CameraInfo", "DefectCorrection",
                  "NrExposures", "ClearOnStart", "SoftBinning"]

    # HiPic: "Dcam2SetupProp_xxxx" / "DCam3SetupProp_xxxx" / "DCam3AcqProp_xxxx" name a DCAM property
    # by its label; blanks and underscores are ignored.
    _DCAM_PROP_RE = re.compile(r"^dcam[23]?(?:setup|acq)?prop_?(.+)$", re.I)

    @staticmethod
    def _prop_key(text):
        return re.sub(r"[^0-9a-z]", "", text.lower())

    def _dcam_props(self):
        try:
            return self.win.cam.list_properties()
        except Exception:  # noqa: BLE001
            return []

    def _dcam_prop_get(self, label):
        """Value of the DCAM property `label` (read only): the name of the value for mode
        properties, else the number."""
        key = self._prop_key(label)
        for d in self._dcam_props():
            if self._prop_key(d["name"]) != key:
                continue
            if d["value"] is None:
                return (CANNOT, f"property {d['name']} cannot be read now")
            if d["text"]:
                return d["text"].replace(",", ";")
            v = d["value"]
            return str(int(v)) if float(v).is_integer() and abs(v) < 1e15 else f"{v:.10g}"
        return (UNKNOWN, f"unknown DCAM property {label}")

    # Properties DCView sets itself from its own controls. Writing them directly would leave the
    # window showing something else and the next "apply" would overwrite the value.
    _DCAM_MANAGED = {0x00100110: "TimingMode", 0x00100120: "TriggerMode", 0x00100220: "TriggerPolarity",
                     0x001F0110: "Exposure", 0x00300120: "Gain", 0x00470010: "DefectCorrection",
                     0x00401110: "Binning", 0x00402110: "HOffs", 0x00402120: "HWidth",
                     0x00402130: "VOffs", 0x00402140: "VWidth", 0x00402150: "ScanMode"}

    def _dcam_prop_value(self, d, text):
        """Number to write: `text` is a number or the name of a value of a mode property."""
        t = text.strip()
        try:
            v = float(t)
        except ValueError:
            v = None
        if v is not None:
            if v != v or v in (float("inf"), float("-inf")):
                raise ValueError(f"bad value {t}")
            return v
        try:
            texts = self.win.cam.prop_value_texts(d["id"], d["min"], d["max"])
        except Exception:  # noqa: BLE001
            texts = {}
        key = self._prop_key(t)
        for v, vname in texts.items():
            if self._prop_key(vname) == key:
                return float(v)
        raise ValueError(f"unknown value {t} for {d['name']}"
                         + (" (" + " / ".join(texts.values()) + ")" if texts else ""))

    def _dcam_prop_set(self, label, text):
        key = self._prop_key(label)
        for d in self._dcam_props():
            if self._prop_key(d["name"]) != key:
                continue
            if d["id"] in self._DCAM_MANAGED:
                return (CANNOT, f"{d['name']} is set by DCView: use "
                                f"CamParamSet(Setup,{self._DCAM_MANAGED[d['id']]},...)")
            if not d["writable"]:
                return (CANNOT, f"property {d['name']} is read only")
            if self.win.is_recording():
                return (CANNOT, "not possible while a sequence is running")
            value = self._dcam_prop_value(d, text)
            if d["min"] is not None and d["max"] is not None and not d["min"] <= value <= d["max"]:
                raise ValueError(f"{d['name']}: {d['min']:g} to {d['max']:g}")
            self.win.api_set_dcam_prop(d["id"], value)
            return None
        return (UNKNOWN, f"unknown DCAM property {label}")

    def camparamslist(self, name, a):
        names = list(self.CAM_PARAMS)
        seen = set()
        for d in self._dcam_props():
            label = "".join(s[:1].upper() + s[1:].lower() for s in re.split(r"[^0-9A-Za-z]+", d["name"]) if s)
            if label and label not in seen and d["readable"]:
                seen.add(label)
                names.append("Dcam2SetupProp_" + label)
        return f"{len(names)}," + ",".join(names)

    def camparamget(self, name, a):
        p = a[1].lower()
        w = self.win
        cam = w.cam
        m = self._DCAM_PROP_RE.match(a[1].strip())
        if m:
            return self._dcam_prop_get(m.group(1))
        if p in ("exposure", "exposuretime"):
            return fmt_ms(cam.get_exposure())
        if p in ("gain", "contrastgain"):
            return str(cam.get_gain())
        trig = w.api_get_trigger()
        if p == "timingmode":
            return "Internal timing" if trig[0] == "internal" else "External timing"
        if p == "triggermode":
            return {"external_level": "Level trigger", "external_sync": "Synchronous readout",
                    "software": "Software trigger"}.get(trig[0], "Edge trigger")
        if p == "triggerpolarity":
            return "pos." if trig[1] else "neg."
        if p == "binning":
            b = cam.get_binning()
            return f"{b} x {b}"
        if p == "scanmode":
            return "Subarray" if w.api_get_subarray()[0] else "Normal"
        sub = w.api_get_subarray()[1]
        if p in ("hoffs", "hwidth", "voffs", "vwidth"):
            return str(sub[{"hoffs": 0, "voffs": 1, "hwidth": 2, "vwidth": 3}[p]])
        if p == "cameraname":
            return cam.model
        if p == "camerainfo":
            return f"{cam.model} {cam.serial}"
        if p == "defectcorrection":
            return "1" if w.defect.isChecked() else "0"
        if p == "nrexposures":
            return str(w.ai_n.value())
        if p == "softbinning":
            return f"{w.sbin_h.currentData()} x {w.sbin_v.currentData()}"
        if p == "clearonstart":
            return "1" if w.ai_clear.isChecked() else "0"
        return (UNKNOWN, f"unknown parameter {a[1]}")

    def camparamset(self, name, a):
        p, v = a[1].lower(), a[2]
        w = self.win
        m = self._DCAM_PROP_RE.match(a[1].strip())
        if m:
            return self._dcam_prop_set(m.group(1), v)
        if p in ("exposure", "exposuretime"):
            w.api_set_exposure(parse_time_s(v))
            return None
        if p in ("gain", "contrastgain"):
            g = int(float(v))
            if not 0 <= g <= 240:
                raise ValueError("gain 0-240")
            w.api_set_gain(g)
            return None
        if p == "timingmode":
            lv = v.lower()
            if "int" in lv:
                w.api_set_trigger(mode="internal")
            elif "soft" in lv:
                w.api_set_trigger(mode="software")
            elif "ext" in lv:
                cur = w.api_get_trigger()[0]
                w.api_set_trigger(mode=cur if cur.startswith("external") else "external_edge")
            else:
                raise ValueError(f"unknown timing mode {v}")
            return None
        if p == "triggermode":
            lv = v.lower()
            mode = ("external_level" if "level" in lv else
                    "external_sync" if "sync" in lv or "readout" in lv else
                    "software" if "soft" in lv else
                    "internal" if "int" in lv else "external_edge")
            w.api_set_trigger(mode=mode)
            return None
        if p == "triggerpolarity":
            lv = v.lower()
            w.api_set_trigger(positive=lv.startswith("pos") or lv in ("1", "+", "rising"))
            return None
        if p == "binning":
            b = int(re.match(r"\s*(\d+)", v).group(1))
            if b not in w.cam.binning_options():
                raise ValueError(f"binning {b} not supported")
            w.api_set_binning(b)
            return None
        if p == "scanmode":
            on, sub = w.api_get_subarray()
            w.api_set_subarray("sub" in v.lower(), sub)
            return None
        if p in ("hoffs", "hwidth", "voffs", "vwidth"):
            on, sub = w.api_get_subarray()
            sub = list(sub)
            sub[{"hoffs": 0, "voffs": 1, "hwidth": 2, "vwidth": 3}[p]] = int(float(v))
            w.api_set_subarray(on, sub)
            return None
        if p == "defectcorrection":
            w.defect.setChecked(parse_bool(v))
            return None
        if p == "softbinning":
            m = re.match(r"\s*(\d+)\s*(?:[xX*×]\s*(\d+))?\s*$", v)
            if not m:
                raise ValueError("SoftBinning: 'H x V', e.g. 4 x 2")
            bh = int(m.group(1))
            bv = int(m.group(2)) if m.group(2) else bh
            from .processing import BIN_FACTORS_H, BIN_FACTORS_V
            if bh not in BIN_FACTORS_H or bv not in BIN_FACTORS_V:
                raise ValueError("SoftBinning: H 1, 2, 4, 8, 16, 32, 64; V 1, 2, 4, 8, 16")
            w.api_set_soft_binning(bh, bv)
            return None
        if p == "nrexposures":
            n = int(float(v))
            if n < 1:
                raise ValueError("NrExposures >= 1")
            w.ai_n.setValue(n)
            return None
        if p == "clearonstart":
            w.ai_clear.setChecked(parse_bool(v))
            return None
        return (UNKNOWN, f"unknown parameter {a[1]}")

    # ---------------------------------------------------------------- sequence
    SEQ_PARAMS = ["NoOfLoops", "StoreTo", "FirstImgToStore", "AcquireImages",
                  "DoAcquireWrap", "SaveRoiOnly", "NumberOfSamples", "CurrentSample"]

    def seqparamslist(self, name, a):
        return f"{len(self.SEQ_PARAMS)}," + ",".join(self.SEQ_PARAMS)

    def seqparamget(self, name, a):
        p = a[0].lower()
        w = self.win
        if p == "noofloops":
            return str(w.nframes.value())
        if p == "storeto":
            # TIFF and IMG are both "individual files"; the type follows FirstImgToStore
            return {"HIS": "HD <streaming, LIVE only>", "RAM": "RAM"}.get(
                w.api_get_format(), "HD <individual files, all modes>")
        if p in ("doacquirewrap", "enableacquirewrap"):
            return "1" if w.ram_wrap.isChecked() else "0"
        if p == "saveroionly":
            return "1" if w.roi_only.isChecked() else "0"
        if p == "firstimgtostore":
            return w.api_first_filename()
        if p == "acquireimages":
            return "1"
        if p == "numberofsamples":
            return str(w.api_ram_count() if w.api_get_format() == "RAM" else w.api_seq_count())
        if p == "currentsample":
            return str(w.ram_slider.value())
        return (UNKNOWN, f"unknown parameter {a[0]}")

    def seqparamset(self, name, a):
        p, v = a[0].lower(), ",".join(a[1:])
        w = self.win
        if w.is_recording():
            return (NOTPOSSIBLE, "sequence running")
        if p == "noofloops":
            n = int(float(v))
            if n < 0:
                raise ValueError("NoOfLoops >= 0")
            w.nframes.setValue(n)
            return None
        if p == "storeto":
            lv = v.lower()
            if lv.strip() == "ram":
                w.api_set_format("RAM")
            elif "stream" in lv or "his" in lv:
                w.api_set_format("HIS")
            elif lv.strip() == "img":
                w.api_set_format("IMG")
            elif "individual" in lv:
                # HiPic decides the file type by the extension of FirstImgToStore
                if w.api_get_format() not in ("TIFF", "IMG"):
                    w.api_set_format("TIFF")
            elif "tif" in lv:
                w.api_set_format("TIFF")
            else:
                return (CANNOT, f"storage {v} not supported")
            return None
        if p in ("doacquirewrap", "enableacquirewrap"):
            w.ram_wrap.setChecked(parse_bool(v))
            return None
        if p == "saveroionly":
            w.roi_only.setChecked(parse_bool(v))
            return None
        if p == "currentsample":
            w.api_ram_show(int(float(v)))
            return None
        if p == "firstimgtostore":
            w.api_set_first_filename(v)
            return None
        if p == "acquireimages":
            return None
        return (UNKNOWN, f"unknown parameter {a[0]}")

    def seqdelete(self, name, a):
        if self.win.is_recording():
            return (NOTPOSSIBLE, "sequence running")
        self.win.api_ram_discard()
        return None

    def seqimgexist(self, name, a):
        return "1" if self.win.api_ram_count() else "0"

    def seqstart(self, name, a):
        err = self.win.api_seq_start()
        return (CANNOT, err) if err else None

    def seqstop(self, name, a):
        self.win.api_seq_stop()
        return None

    def seqstatus(self, name, a):
        if self.win.is_recording():
            return "busy," + self.win.api_seq_activity()
        return "idle"

    def seqsave(self, name, a):
        """SeqSave(ImageType,FileName,Overwrite) — saves the RAM sequence (asynchronous;
        poll SeqStatus until idle)."""
        kind = a[0].lower()
        if kind == "his":
            fmt = "HIS"
        elif kind in ("tif", "tiff", "data2tiff", "data2tif"):
            fmt = "TIFF"
        elif kind == "img":
            fmt = "IMG"
        else:
            return (UNKNOWN, f"image type {a[0]} not supported (HIS, TIF, IMG)")
        path = a[1] if len(a) > 1 and a[1] else None
        overwrite = parse_bool(a[2]) if len(a) > 2 else False
        err = self.win.api_ram_save(fmt, path, overwrite=overwrite)
        return (CANNOT, err) if err else None

    # ---------------------------------------------------------------- images
    def imgsave(self, name, a):
        kind = a[1].lower()
        path = a[2]
        overwrite = parse_bool(a[3]) if len(a) > 3 else False
        err = self.win.api_save_image(path, kind, overwrite)
        return (CANNOT, err) if err else None

    def imgdataget(self, name, a):
        typ = a[1].lower() if len(a) > 1 else "data"
        if typ not in ("data",):
            return (UNKNOWN, f"type {a[1]} not supported")
        img = self.win.current_image()
        if img is None:
            return (CANNOT, "no image")
        bpp = img.dtype.itemsize
        payload = img.astype("<u%d" % bpp, copy=False).tobytes()
        if self.win.remote.send_data(payload) == 0:
            return (NODATA, "data port not connected")
        h, w = img.shape
        return f"{w},{h},{bpp},0"

    def _roi_type(self, v):
        try:
            t = int(v)
        except ValueError:
            t = {"none": 0, "point": 1, "line": 3, "rect": 4, "horrect": 5,
                 "verrect": 6, "ellipse": 7}.get(v.lower())
            if t is None:
                raise ValueError(f"bad ROI type {v}")
        return t

    def _roi_index(self, v):
        rm = self.win.roiman
        if v.lower() == "selected":
            return rm.selected if rm.selected is not None else 0
        i = int(v)
        if not 0 <= i <= 9:
            raise ValueError("ROI 0-9")
        return i

    def imgroiget(self, name, a):
        rm = self.win.roiman
        i = self._roi_index(a[1])
        r = rm.rois.get(i)
        if r is None:
            return "0,0,0,0,0"
        x, y, dx, dy = r.rect()
        return f"{HIPIC_TYPE[r.kind]},{round(x)},{round(y)},{round(dx)},{round(dy)}"

    def imgroilistget(self, name, a):
        """Number of ROIs, then their indices."""
        idx = sorted(self.win.roiman.rois)
        return ",".join(str(v) for v in [len(idx)] + idx)

    def imgroianalyze(self, name, a):
        """Statistics of an existing ROI: ImgRoiAnalyze(current,index,type)."""
        i = self._roi_index(a[1])
        typ = a[2].lower()
        r = self.win.roiman.rois.get(i)
        if r is None:
            raise ValueError(f"ROI {i} does not exist")
        img = self.win.current_image()
        if img is None:
            return (CANNOT, "no image")
        return self._analyze(img, typ, a[2], r.kind, *r.rect(), width=r.width,
                             threshold=a[3] if len(a) > 3 else None)

    @staticmethod
    def _threshold(v):
        if v is None or str(v).strip() == "":
            return 0.0
        t = float(v)
        if not math.isfinite(t):
            raise ValueError("bad threshold")
        return t

    @staticmethod
    def _centroid_text(sub, mask, threshold, x0, y0):
        c = centroid(sub, mask, threshold)
        if c is None:
            return (NODATA, "no intensity above the threshold")
        return f"{x0 + c[0]:.3f},{y0 + c[1]:.3f},{c[2]:.10g},{c[3]}"

    def imgcentroidget(self, name, a):
        """Centre of gravity of the displayed image: ImgCentroidGet(current[,threshold])."""
        thr = self._threshold(a[1] if len(a) > 1 else None)
        img = self.win.current_image()
        if img is None:
            return (CANNOT, "no image")
        return self._centroid_text(img, None, thr, 0, 0)

    def imgroiset(self, name, a):
        rm = self.win.roiman
        t = self._roi_type(a[2])
        if a[1].lower() == "all":
            if t != 0:
                raise ValueError("'all' is for deleting only (type 0)")
            rm.clear()
            return None
        i = self._roi_index(a[1])
        if t == 0:
            rm.remove(i)
            return None
        if t == 1:                                  # point: dx, dy are not needed
            x, y = float(a[3]), float(a[4])
            dx = dy = 1.0
        else:
            x, y, dx, dy = float(a[3]), float(a[4]), float(a[5]), float(a[6])
        if not all(math.isfinite(v) for v in (x, y, dx, dy)):
            raise ValueError("bad coordinate")
        img = self.win.current_image()
        if img is not None and t in (5, 6):
            h, w = img.shape
            if t == 5:
                x, dx = 0, w
            else:
                y, dy = 0, h
        rm.add(TYPE_FROM_HIPIC[t], x, y, dx, dy, idx=i)
        return None

    def imgroiselget(self, name, a):
        rm = self.win.roiman
        return str(rm.selected if rm.selected is not None else 0)

    def imgroiselset(self, name, a):
        i = self._roi_index(a[1])
        if i not in self.win.roiman.rois:
            raise ValueError(f"ROI {i} does not exist")
        self.win.roiman.select(i)
        return None

    def imganalyze(self, name, a):
        typ = a[1].lower()
        roitype = int(a[2])
        x, y, dx, dy = (float(v) for v in a[3:7])
        img = self.win.current_image()
        if img is None:
            return (CANNOT, "no image")
        kind = "ellipse" if roitype == 1 else "rect"
        return self._analyze(img, typ, a[1], kind, x, y, dx, dy, threshold=a[7] if len(a) > 7 else None)

    def _analyze(self, img, typ, typ_text, kind, x, y, dx, dy, width=1, threshold=None):
        st = self.win.roiman.stats_for(img, kind, x, y, dx, dy, width=width)
        if st is None:
            raise ValueError("empty ROI")
        if typ == "centroid":
            if kind == "line":
                return (CANNOT, "centroid is not available for a line ROI")
            thr = self._threshold(threshold)
            vals, b, mask = self.win.roiman.region_values(img, kind, x, y, dx, dy)
            x0, y0, x1, y1 = b
            return self._centroid_text(img[y0:y1, x0:x1], mask, thr, x0, y0)
        if typ == "all":
            return ",".join(f"{st[k]:.10g}" for k in ("mean", "sd", "min", "max", "sum")) + f",{st['n']}"
        if typ == "maxpos":
            if kind == "line":
                return (CANNOT, "maxpos is not available for a line ROI")
            vals, b, mask = self.win.roiman.region_values(img, kind, x, y, dx, dy)
            x0, y0, x1, y1 = b
            sub = img[y0:y1, x0:x1].astype(float)
            if mask is not None:
                sub = sub.copy()
                sub[~mask] = -1
            yy, xx = divmod(int(sub.argmax()), sub.shape[1])
            return f"{st['max']:g},{st['n']},{x0 + xx},{y0 + yy}"
        key = {"mean": "mean", "sd": "sd", "count": "sum", "min": "min", "max": "max"}.get(typ)
        if key is None:
            return (UNKNOWN, f"type {typ_text} not supported")
        return f"{st[key]:.10g},{st['n']}"

    def imgpoint(self, name, a):
        img = self.win.current_image()
        if img is None:
            return (CANNOT, "no image")
        x, y = int(a[1]), int(a[2])
        if not (0 <= y < img.shape[0] and 0 <= x < img.shape[1]):
            raise ValueError("outside image")
        return str(int(img[y, x]))

    def lutsetauto(self, name, a):
        self.win.api_auto_lut()
        return None

    # ---------------------------------------------------------------- display (DCView extension)
    def dispparamget(self, name, a):
        p = a[0].lower()
        rot, fh, fv = self.win.api_get_display()
        if p == "rotation":
            return str(rot)
        if p == "fliph":
            return str(int(fh))
        if p == "flipv":
            return str(int(fv))
        if p == "showroi":
            return str(int(self.win.api_show_rois()))
        return (UNKNOWN, f"unknown parameter {a[0]}")

    def dispparamset(self, name, a):
        p, v = a[0].lower(), a[1]
        if p == "rotation":
            r = int(float(v)) % 360
            if r not in (0, 90, 180, 270):
                raise ValueError("rotation 0/90/180/270")
            self.win.api_set_display(rotation=r)
        elif p == "fliph":
            self.win.api_set_display(flip_h=parse_bool(v))
        elif p == "flipv":
            self.win.api_set_display(flip_v=parse_bool(v))
        elif p == "showroi":
            self.win.api_show_rois(parse_bool(v))
        else:
            return (UNKNOWN, f"unknown parameter {a[0]}")
        return None
