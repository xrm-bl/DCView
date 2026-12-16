# For end use and not for commercial purposes.
# (Statement required by section 1.4 of the Hamamatsu DCAM-SDK4 licence agreement for
#  published source code that shows part of the communication protocol of DCAM-API.)
"""
Minimal ctypes wrapper for Hamamatsu DCAM-API (dcamapi4).

Only the functions needed by DCView are wrapped. Struct layouts and
constants follow dcamapi4.h / dcamprop.h of DCAM-SDK4.
If anything disagrees with the headers in your SDK, the SDK headers win.
"""
import ctypes as C
import os
import sys

import numpy as np

int32 = C.c_int32
HDCAM = C.c_void_p
HDCAMWAIT = C.c_void_p


def _s32(x):
    """unsigned 32-bit hex -> signed int32 (DCAM error codes are negative)."""
    return x - (1 << 32) if x & 0x80000000 else x


# ---- error codes -------------------------------------------------------------
DCAMERR_ABORT = _s32(0x80000102)
DCAMERR_TIMEOUT = _s32(0x80000106)

# ---- capture / wait ---------------------------------------------------------
DCAMCAP_START_SEQUENCE = -1
DCAMCAP_START_SNAP = 0

DCAMWAIT_CAPEVENT_TRANSFERRED = 0x0001
DCAMWAIT_CAPEVENT_FRAMEREADY = 0x0002
DCAMWAIT_CAPEVENT_CYCLEEND = 0x0004
DCAMWAIT_CAPEVENT_EXPOSUREEND = 0x0008
DCAMWAIT_CAPEVENT_STOPPED = 0x0010

# ---- pixel types ------------------------------------------------------------
DCAM_PIXELTYPE_MONO8 = 0x00000001
DCAM_PIXELTYPE_MONO16 = 0x00000002

# ---- device strings ---------------------------------------------------------
DCAM_IDSTR_BUS = 0x04000101
DCAM_IDSTR_CAMERAID = 0x04000102
DCAM_IDSTR_VENDOR = 0x04000103
DCAM_IDSTR_MODEL = 0x04000104
DCAM_IDSTR_CAMERAVERSION = 0x04000105
DCAM_IDSTR_DRIVERVERSION = 0x04000106
DCAM_IDSTR_MODULEVERSION = 0x04000107
DCAM_IDSTR_DCAMAPIVERSION = 0x04000108
DCAM_IDSTR_CAMERA_SERIESNAME = 0x0400012C

# ---- property listing (dcamprop_getnextid / getattr / getname / getvaluetext) ----
DCAMPROP_OPTION_SUPPORT = 0x00000000
DCAMPROP_ATTR_HASRANGE = 0x80000000
DCAMPROP_ATTR_HASSTEP = 0x40000000
DCAMPROP_ATTR_HASDEFAULT = 0x20000000
DCAMPROP_ATTR_HASVALUETEXT = 0x10000000
DCAMPROP_ATTR_WRITABLE = 0x00020000
DCAMPROP_ATTR_READABLE = 0x00010000
DCAMPROP_TYPE_MASK = 0x0000000F
DCAMPROP_TYPE_NAMES = {1: "mode", 2: "long", 3: "real"}
DCAMPROP_ATTR2_ARRAYBASE = 0x08000000
DCAMPROP_UNIT_NAMES = {1: "s", 2: "°C", 3: "K", 4: "m/s", 5: "1/s", 6: "°", 7: "µm"}

# ---- properties -------------------------------------------------------------
DCAM_IDPROP_TRIGGERSOURCE = 0x00100110
DCAM_IDPROP_TRIGGERACTIVE = 0x00100120
DCAM_IDPROP_TRIGGERPOLARITY = 0x00100220
DCAM_IDPROP_EXPOSURETIME = 0x001F0110
DCAM_IDPROP_SENSORTEMPERATURE = 0x00200310
DCAM_IDPROP_CONTRASTGAIN = 0x00300120
DCAM_IDPROP_DEFECTCORRECT_MODE = 0x00470010
DCAM_IDPROP_BITSPERCHANNEL = 0x00420130
DCAM_IDPROP_BINNING = 0x00401110
DCAM_IDPROP_SUBARRAYHPOS = 0x00402110
DCAM_IDPROP_SUBARRAYHSIZE = 0x00402120
DCAM_IDPROP_SUBARRAYVPOS = 0x00402130
DCAM_IDPROP_SUBARRAYVSIZE = 0x00402140
DCAM_IDPROP_SUBARRAYMODE = 0x00402150
DCAM_IDPROP_INTERNALFRAMERATE = 0x00403810
DCAM_IDPROP_IMAGE_WIDTH = 0x00420210
DCAM_IDPROP_IMAGE_HEIGHT = 0x00420220
DCAM_IDPROP_IMAGE_ROWBYTES = 0x00420230
DCAM_IDPROP_IMAGE_PIXELTYPE = 0x00420270

DCAMPROP_MODE_OFF = 1
DCAMPROP_MODE_ON = 2

DCAMPROP_TRIGGERSOURCE_INTERNAL = 1
DCAMPROP_TRIGGERSOURCE_EXTERNAL = 2
DCAMPROP_TRIGGERSOURCE_SOFTWARE = 3
DCAMPROP_TRIGGERACTIVE_EDGE = 1
DCAMPROP_TRIGGERACTIVE_LEVEL = 2
DCAMPROP_TRIGGERACTIVE_SYNCREADOUT = 3
DCAMPROP_TRIGGERPOLARITY_NEGATIVE = 1
DCAMPROP_TRIGGERPOLARITY_POSITIVE = 2


# ---- structs ----------------------------------------------------------------
class DCAMAPI_INIT(C.Structure):
    _fields_ = [("size", int32),
                ("iDeviceCount", int32),
                ("reserved", int32),
                ("initoptionbytes", int32),
                ("initoption", C.POINTER(int32)),
                ("guid", C.c_void_p)]


class DCAMPROP_ATTR(C.Structure):
    _fields_ = [("cbSize", int32), ("iProp", int32), ("option", int32), ("iReserved1", int32),
                ("attribute", int32), ("iGroup", int32), ("iUnit", int32), ("attribute2", int32),
                ("valuemin", C.c_double), ("valuemax", C.c_double),
                ("valuestep", C.c_double), ("valuedefault", C.c_double),
                ("nMaxChannel", int32), ("iReserved3", int32), ("nMaxView", int32),
                ("iProp_NumberOfElement", int32), ("iProp_ArrayBase", int32),
                ("iPropStep_Element", int32)]


class DCAMPROP_VALUETEXT(C.Structure):
    _fields_ = [("cbSize", int32), ("iProp", int32), ("value", C.c_double),
                ("text", C.c_char_p), ("textbytes", int32)]


class DCAMDEV_OPEN(C.Structure):
    _fields_ = [("size", int32),
                ("index", int32),
                ("hdcam", HDCAM)]


class DCAMDEV_STRING(C.Structure):
    _fields_ = [("size", int32),
                ("iString", int32),
                ("text", C.c_char_p),
                ("textbytes", int32)]


class DCAMWAIT_OPEN(C.Structure):
    _fields_ = [("size", int32),
                ("supportevent", int32),
                ("hwait", HDCAMWAIT),
                ("hdcam", HDCAM)]


class DCAMWAIT_START(C.Structure):
    _fields_ = [("size", int32),
                ("eventhappened", int32),
                ("eventmask", int32),
                ("timeout", int32)]


class DCAMCAP_TRANSFERINFO(C.Structure):
    _fields_ = [("size", int32),
                ("iKind", int32),
                ("nNewestFrameIndex", int32),
                ("nFrameCount", int32)]


class DCAM_TIMESTAMP(C.Structure):
    _fields_ = [("sec", C.c_uint32),
                ("microsec", int32)]


class DCAMBUF_FRAME(C.Structure):
    _fields_ = [("size", int32),
                ("iKind", int32),
                ("option", int32),
                ("iFrame", int32),
                ("buf", C.c_void_p),
                ("rowbytes", int32),
                ("type", int32),
                ("width", int32),
                ("height", int32),
                ("left", int32),
                ("top", int32),
                ("timestamp", DCAM_TIMESTAMP),
                ("framestamp", int32),
                ("camerastamp", int32)]


# ---- library ----------------------------------------------------------------
_lib = None


def _load():
    global _lib
    if _lib is not None:
        return _lib
    if sys.platform != "win32":
        raise OSError("DCAM-API is only available on Windows in this build. "
                      "Use --dummy to run without a camera.")
    path = os.environ.get("DCAMAPI_DLL", "dcamapi.dll")
    lib = C.WinDLL(path)
    sig = {
        "dcamapi_init": [C.POINTER(DCAMAPI_INIT)],
        "dcamapi_uninit": [],
        "dcamdev_open": [C.POINTER(DCAMDEV_OPEN)],
        "dcamdev_close": [HDCAM],
        "dcamdev_getstring": [HDCAM, C.POINTER(DCAMDEV_STRING)],
        "dcamprop_getvalue": [HDCAM, int32, C.POINTER(C.c_double)],
        "dcamprop_setvalue": [HDCAM, int32, C.c_double],
        "dcamprop_getattr": [HDCAM, C.POINTER(DCAMPROP_ATTR)],
        "dcamprop_getnextid": [HDCAM, C.POINTER(int32), int32],
        "dcamprop_getname": [HDCAM, int32, C.c_char_p, int32],
        "dcamprop_getvaluetext": [HDCAM, C.POINTER(DCAMPROP_VALUETEXT)],
        "dcambuf_alloc": [HDCAM, int32],
        "dcambuf_release": [HDCAM, int32],
        "dcambuf_lockframe": [HDCAM, C.POINTER(DCAMBUF_FRAME)],
        "dcambuf_copyframe": [HDCAM, C.POINTER(DCAMBUF_FRAME)],
        "dcamcap_start": [HDCAM, int32],
        "dcamcap_stop": [HDCAM],
        "dcamcap_transferinfo": [HDCAM, C.POINTER(DCAMCAP_TRANSFERINFO)],
        "dcamcap_firetrigger": [HDCAM, int32],
        "dcamwait_open": [C.POINTER(DCAMWAIT_OPEN)],
        "dcamwait_close": [HDCAMWAIT],
        "dcamwait_start": [HDCAMWAIT, C.POINTER(DCAMWAIT_START)],
        "dcamwait_abort": [HDCAMWAIT],
    }
    for name, args in sig.items():
        f = getattr(lib, name)
        f.argtypes = args
        f.restype = int32
    _lib = lib
    return lib


class DcamError(RuntimeError):
    def __init__(self, func, code, text=""):
        self.code = code
        super().__init__(f"{func} failed: 0x{code & 0xFFFFFFFF:08X} {text}")


def _errtext(hdcam, code):
    try:
        buf = C.create_string_buffer(256)
        s = DCAMDEV_STRING(C.sizeof(DCAMDEV_STRING), code, C.cast(buf, C.c_char_p), 256)
        _lib.dcamdev_getstring(hdcam, C.byref(s))
        return buf.value.decode(errors="replace")
    except Exception:
        return ""


def _check(func, err, hdcam=None):
    if err < 0:
        raise DcamError(func, err, _errtext(hdcam, err))
    return err


_api_refcount = 0


def api_init():
    """Initialize DCAM-API. Returns number of devices."""
    global _api_refcount
    lib = _load()
    p = DCAMAPI_INIT()
    p.size = C.sizeof(DCAMAPI_INIT)
    _check("dcamapi_init", lib.dcamapi_init(C.byref(p)))
    _api_refcount += 1
    return p.iDeviceCount


def api_uninit():
    global _api_refcount
    if _api_refcount > 0:
        _api_refcount -= 1
        if _api_refcount == 0:
            _lib.dcamapi_uninit()


# ---- camera -----------------------------------------------------------------
class DcamCamera:
    """Thin object wrapper around one DCAM device."""

    is_dummy = False

    def __init__(self, index=0):
        self.index = index
        self.hdcam = None
        self.hwait = None
        self.nbuf = 0
        self.model = ""
        self.serial = ""

    # -- open / close --
    def open(self):
        n = api_init()
        if n < 1:
            api_uninit()
            raise RuntimeError("No DCAM camera found.")
        if self.index >= n:
            api_uninit()
            raise RuntimeError(f"Camera index {self.index} not found ({n} devices).")
        p = DCAMDEV_OPEN()
        p.size = C.sizeof(DCAMDEV_OPEN)
        p.index = self.index
        _check("dcamdev_open", _lib.dcamdev_open(C.byref(p)))
        self.hdcam = p.hdcam
        w = DCAMWAIT_OPEN()
        w.size = C.sizeof(DCAMWAIT_OPEN)
        w.hdcam = self.hdcam
        _check("dcamwait_open", _lib.dcamwait_open(C.byref(w)), self.hdcam)
        self.hwait = w.hwait
        self.model = self.get_string(DCAM_IDSTR_MODEL)
        self.serial = self.get_string(DCAM_IDSTR_CAMERAID)

    def close(self):
        if self.hdcam is None:
            return
        try:
            self.stop()
            self.release()
        except DcamError:
            pass
        if self.hwait:
            _lib.dcamwait_close(self.hwait)
            self.hwait = None
        _lib.dcamdev_close(self.hdcam)
        self.hdcam = None
        api_uninit()

    def get_string(self, idstr):
        buf = C.create_string_buffer(256)
        s = DCAMDEV_STRING(C.sizeof(DCAMDEV_STRING), idstr, C.cast(buf, C.c_char_p), 256)
        err = _lib.dcamdev_getstring(self.hdcam, C.byref(s))
        return buf.value.decode(errors="replace") if err >= 0 else ""

    # -- properties --
    def getprop(self, iprop):
        if self.hdcam is None:
            raise DcamError("dcamprop", 0x80000807, "camera is closed")
        v = C.c_double()
        _check("dcamprop_getvalue", _lib.dcamprop_getvalue(self.hdcam, iprop, C.byref(v)), self.hdcam)
        return v.value

    def setprop(self, iprop, value):
        if self.hdcam is None:
            raise DcamError("dcamprop", 0x80000807, "camera is closed")
        _check("dcamprop_setvalue", _lib.dcamprop_setvalue(self.hdcam, iprop, float(value)), self.hdcam)
        return self.getprop(iprop)

    def info_strings(self):
        """Identification of the camera and its software, as [(label, text), ...]."""
        items = (("Vendor", DCAM_IDSTR_VENDOR), ("Model", DCAM_IDSTR_MODEL),
                 ("Series", DCAM_IDSTR_CAMERA_SERIESNAME), ("Camera ID", DCAM_IDSTR_CAMERAID),
                 ("Bus", DCAM_IDSTR_BUS), ("Camera version", DCAM_IDSTR_CAMERAVERSION),
                 ("Driver version", DCAM_IDSTR_DRIVERVERSION),
                 ("Module version", DCAM_IDSTR_MODULEVERSION),
                 ("DCAM-API version", DCAM_IDSTR_DCAMAPIVERSION))
        if self.hdcam is None:
            return []
        return [(label, text) for label, text in ((lb, self.get_string(i)) for lb, i in items) if text]

    def list_properties(self):
        """Every property the camera supports, in the order DCAM lists them. Each entry is a
        dict: id, name, value, text (name of the value for mode properties), unit, type,
        min, max, step, default (None when the camera gives none), readable, writable,
        array (True: one value per element / view; only the first one is listed).
        Reading values is allowed while the camera is capturing."""
        if self.hdcam is None:
            return []
        out = []
        iprop = int32(0)
        buf = C.create_string_buffer(64)
        while len(out) < 2000:
            if _lib.dcamprop_getnextid(self.hdcam, C.byref(iprop), DCAMPROP_OPTION_SUPPORT) < 0:
                break
            pid = iprop.value
            if pid == 0:
                break
            name = ""
            if _lib.dcamprop_getname(self.hdcam, pid, buf, len(buf)) >= 0:
                name = buf.value.decode(errors="replace")
            a = DCAMPROP_ATTR()
            a.cbSize = C.sizeof(DCAMPROP_ATTR)
            a.iProp = pid
            have_attr = _lib.dcamprop_getattr(self.hdcam, C.byref(a)) >= 0
            attr = a.attribute & 0xFFFFFFFF if have_attr else 0
            d = dict(id=pid, name=name, value=None, text="", unit="", type="",
                     min=None, max=None, step=None, default=None,
                     readable=bool(attr & DCAMPROP_ATTR_READABLE),
                     writable=bool(attr & DCAMPROP_ATTR_WRITABLE),
                     array=bool(have_attr and (a.attribute2 & DCAMPROP_ATTR2_ARRAYBASE)))
            if have_attr:
                d["unit"] = DCAMPROP_UNIT_NAMES.get(a.iUnit, "")
                d["type"] = DCAMPROP_TYPE_NAMES.get(attr & DCAMPROP_TYPE_MASK, "")
                if attr & DCAMPROP_ATTR_HASRANGE:
                    d["min"], d["max"] = a.valuemin, a.valuemax
                if attr & DCAMPROP_ATTR_HASSTEP:
                    d["step"] = a.valuestep
                if attr & DCAMPROP_ATTR_HASDEFAULT:
                    d["default"] = a.valuedefault
            v = C.c_double()
            if _lib.dcamprop_getvalue(self.hdcam, pid, C.byref(v)) >= 0:
                d["value"] = v.value
                if attr & DCAMPROP_ATTR_HASVALUETEXT:
                    tbuf = C.create_string_buffer(64)
                    vt = DCAMPROP_VALUETEXT(C.sizeof(DCAMPROP_VALUETEXT), pid, v.value,
                                            C.cast(tbuf, C.c_char_p), len(tbuf))
                    if _lib.dcamprop_getvaluetext(self.hdcam, C.byref(vt)) >= 0:
                        d["text"] = tbuf.value.decode(errors="replace")
            out.append(d)
        return out

    def prop_value_texts(self, pid, lo, hi):
        """{value: name} of a mode property: the values lo..hi that the camera gives a name."""
        out = {}
        if self.hdcam is None or lo is None or hi is None:
            return out
        for v in range(int(lo), min(int(hi), int(lo) + 255) + 1):
            tbuf = C.create_string_buffer(64)
            vt = DCAMPROP_VALUETEXT(C.sizeof(DCAMPROP_VALUETEXT), pid, float(v),
                                    C.cast(tbuf, C.c_char_p), len(tbuf))
            if _lib.dcamprop_getvaluetext(self.hdcam, C.byref(vt)) >= 0 and tbuf.value:
                out[v] = tbuf.value.decode(errors="replace")
        return out

    def set_exposure(self, sec):
        return self.setprop(DCAM_IDPROP_EXPOSURETIME, sec)

    def get_exposure(self):
        return self.getprop(DCAM_IDPROP_EXPOSURETIME)

    def set_binning(self, b):
        return int(self.setprop(DCAM_IDPROP_BINNING, b))

    def get_binning(self):
        return int(self.getprop(DCAM_IDPROP_BINNING))

    def sensor_size(self):
        """Full-sensor size in pixels (binning 1, subarray off)."""
        return self._sensor_size

    def set_subarray(self, x, y, w, h):
        self.setprop(DCAM_IDPROP_SUBARRAYMODE, DCAMPROP_MODE_OFF)
        self.setprop(DCAM_IDPROP_SUBARRAYHPOS, 0)
        self.setprop(DCAM_IDPROP_SUBARRAYVPOS, 0)
        self.setprop(DCAM_IDPROP_SUBARRAYHSIZE, w)
        self.setprop(DCAM_IDPROP_SUBARRAYVSIZE, h)
        self.setprop(DCAM_IDPROP_SUBARRAYHPOS, x)
        self.setprop(DCAM_IDPROP_SUBARRAYVPOS, y)
        self.setprop(DCAM_IDPROP_SUBARRAYMODE, DCAMPROP_MODE_ON)
        return self.get_subarray()

    def clear_subarray(self):
        self.setprop(DCAM_IDPROP_SUBARRAYMODE, DCAMPROP_MODE_OFF)

    def get_subarray(self):
        return tuple(int(self.getprop(p)) for p in (
            DCAM_IDPROP_SUBARRAYHPOS, DCAM_IDPROP_SUBARRAYVPOS,
            DCAM_IDPROP_SUBARRAYHSIZE, DCAM_IDPROP_SUBARRAYVSIZE))

    def set_trigger(self, mode, positive=True):
        """mode: 'internal' | 'external_edge' | 'external_level' | 'external_sync' | 'software'"""
        if mode == "internal":
            self.setprop(DCAM_IDPROP_TRIGGERSOURCE, DCAMPROP_TRIGGERSOURCE_INTERNAL)
        elif mode == "software":
            self.setprop(DCAM_IDPROP_TRIGGERSOURCE, DCAMPROP_TRIGGERSOURCE_SOFTWARE)
        else:
            self.setprop(DCAM_IDPROP_TRIGGERSOURCE, DCAMPROP_TRIGGERSOURCE_EXTERNAL)
            active = {"external_level": DCAMPROP_TRIGGERACTIVE_LEVEL,
                      "external_sync": DCAMPROP_TRIGGERACTIVE_SYNCREADOUT}.get(mode, DCAMPROP_TRIGGERACTIVE_EDGE)
            self.setprop(DCAM_IDPROP_TRIGGERACTIVE, active)
            self.setprop(DCAM_IDPROP_TRIGGERPOLARITY,
                         DCAMPROP_TRIGGERPOLARITY_POSITIVE if positive else DCAMPROP_TRIGGERPOLARITY_NEGATIVE)

    def image_shape(self):
        return (int(self.getprop(DCAM_IDPROP_IMAGE_HEIGHT)),
                int(self.getprop(DCAM_IDPROP_IMAGE_WIDTH)))

    def get_temperature(self):
        try:
            return self.getprop(DCAM_IDPROP_SENSORTEMPERATURE)
        except DcamError:
            return None

    def get_framerate(self):
        try:
            return self.getprop(DCAM_IDPROP_INTERNALFRAMERATE)
        except DcamError:
            return None

    # -- buffer / capture --
    def alloc(self, nframes):
        _check("dcambuf_alloc", _lib.dcambuf_alloc(self.hdcam, nframes), self.hdcam)
        self.nbuf = nframes
        self._cache_image_format()

    def release(self):
        if self.nbuf:
            _check("dcambuf_release", _lib.dcambuf_release(self.hdcam, 0), self.hdcam)
            self.nbuf = 0

    def start(self, sequence=True):
        mode = DCAMCAP_START_SEQUENCE if sequence else DCAMCAP_START_SNAP
        _check("dcamcap_start", _lib.dcamcap_start(self.hdcam, mode), self.hdcam)

    def stop(self):
        if self.hdcam is not None:
            _lib.dcamcap_stop(self.hdcam)

    def fire_trigger(self):
        _check("dcamcap_firetrigger", _lib.dcamcap_firetrigger(self.hdcam, 0), self.hdcam)

    def wait_frame(self, timeout_ms=1000):
        """Wait for FRAMEREADY. Returns event mask, 0 on timeout, -1 on abort."""
        ws = DCAMWAIT_START()
        ws.size = C.sizeof(DCAMWAIT_START)
        ws.eventmask = DCAMWAIT_CAPEVENT_FRAMEREADY | DCAMWAIT_CAPEVENT_STOPPED
        ws.timeout = int(timeout_ms)
        err = _lib.dcamwait_start(self.hwait, C.byref(ws))
        if err == DCAMERR_TIMEOUT:
            return 0
        if err == DCAMERR_ABORT:
            return -1
        _check("dcamwait_start", err, self.hdcam)
        return ws.eventhappened

    def abort_wait(self):
        if self.hwait:
            _lib.dcamwait_abort(self.hwait)

    def transferinfo(self):
        """Returns (newest_index, total_frame_count)."""
        t = DCAMCAP_TRANSFERINFO()
        t.size = C.sizeof(DCAMCAP_TRANSFERINFO)
        _check("dcamcap_transferinfo", _lib.dcamcap_transferinfo(self.hdcam, C.byref(t)), self.hdcam)
        return t.nNewestFrameIndex, t.nFrameCount

    def _cache_image_format(self):
        """Read the image format for the current settings (call after alloc)."""
        self._pixeltype = int(self.getprop(DCAM_IDPROP_IMAGE_PIXELTYPE))
        self._width = int(self.getprop(DCAM_IDPROP_IMAGE_WIDTH))
        self._height = int(self.getprop(DCAM_IDPROP_IMAGE_HEIGHT))
        self._rowbytes = int(self.getprop(DCAM_IDPROP_IMAGE_ROWBYTES))
        if self._pixeltype == DCAM_PIXELTYPE_MONO16:
            self._dtype, self._bpp = np.uint16, 2
        elif self._pixeltype == DCAM_PIXELTYPE_MONO8:
            self._dtype, self._bpp = np.uint8, 1
        else:
            raise RuntimeError(f"Unsupported pixel type 0x{self._pixeltype:X}")

    def get_frame(self, index):
        """Copy frame `index` (-1 = latest) out of the DCAM ring buffer with
        dcambuf_copyframe. Returns (ndarray, timestamp_sec, framestamp)."""
        stride = self._rowbytes // self._bpp
        out = np.empty((self._height, stride), dtype=self._dtype)
        f = DCAMBUF_FRAME()
        f.size = C.sizeof(DCAMBUF_FRAME)
        f.iFrame = index
        f.buf = out.ctypes.data_as(C.c_void_p)
        f.rowbytes = self._rowbytes
        f.type = self._pixeltype
        f.width = self._width
        f.height = self._height
        _check("dcambuf_copyframe", _lib.dcambuf_copyframe(self.hdcam, C.byref(f)), self.hdcam)
        if stride != self._width:
            out = out[:, :self._width].copy()
        ts = f.timestamp.sec + f.timestamp.microsec * 1e-6
        return out, ts, f.framestamp

    def frame_view(self, index):
        """Zero-copy view of frame `index` inside the DCAM ring buffer (dcambuf_lockframe).
        Valid only until the camera overwrites that slot: copy or consume it at once.
        Returns (ndarray view, timestamp_sec, framestamp)."""
        f = DCAMBUF_FRAME()
        f.size = C.sizeof(DCAMBUF_FRAME)
        f.iFrame = index
        _check("dcambuf_lockframe", _lib.dcambuf_lockframe(self.hdcam, C.byref(f)), self.hdcam)
        stride = f.rowbytes // self._bpp
        raw = (C.c_ubyte * (f.rowbytes * f.height)).from_address(f.buf)
        view = np.frombuffer(raw, dtype=self._dtype).reshape(f.height, stride)[:, :f.width]
        ts = f.timestamp.sec + f.timestamp.microsec * 1e-6
        return view, ts, f.framestamp

    # -- extra features (ORCA-spark: contrast gain 0-240, defect correction) --
    def set_gain(self, value):
        try:
            return int(self.setprop(DCAM_IDPROP_CONTRASTGAIN, value))
        except DcamError:
            return None

    def get_gain(self):
        try:
            return int(self.getprop(DCAM_IDPROP_CONTRASTGAIN))
        except DcamError:
            return None

    def set_defect_correct(self, on):
        try:
            self.setprop(DCAM_IDPROP_DEFECTCORRECT_MODE, DCAMPROP_MODE_ON if on else DCAMPROP_MODE_OFF)
        except DcamError:
            pass

    def bits_per_channel(self):
        try:
            return int(self.getprop(DCAM_IDPROP_BITSPERCHANNEL))
        except DcamError:
            return 16

    def binning_options(self):
        return self._binning_options

    def _init_sensor_size(self):
        b = self.get_binning()
        sub = self.getprop(DCAM_IDPROP_SUBARRAYMODE)
        if b != 1 or sub == DCAMPROP_MODE_ON:
            self.set_binning(1)
            self.clear_subarray()
        h, w = self.image_shape()
        self._sensor_size = (w, h)
        opts = []
        for b in (1, 2, 4, 8):
            try:
                if self.set_binning(b) == b:
                    opts.append(b)
            except DcamError:
                pass
        self.set_binning(1)
        self._binning_options = opts or [1]


def open_camera(index=0):
    cam = DcamCamera(index)
    cam.open()
    cam._init_sensor_size()
    return cam


def list_cameras():
    """List connected cameras without opening them.
    Returns [(index, model, serial, bus), ...]."""
    n = api_init()
    try:
        out = []
        for i in range(n):
            vals = []
            for idstr in (DCAM_IDSTR_MODEL, DCAM_IDSTR_CAMERAID, DCAM_IDSTR_BUS):
                buf = C.create_string_buffer(256)
                s = DCAMDEV_STRING(C.sizeof(DCAMDEV_STRING), idstr, C.cast(buf, C.c_char_p), 256)
                # before dcamdev_open the device index is passed in place of HDCAM (as the SDK samples do)
                err = _lib.dcamdev_getstring(C.c_void_p(i), C.byref(s))
                vals.append(buf.value.decode(errors="replace") if err >= 0 else "")
            out.append((i, *vals))
        return out
    finally:
        api_uninit()
