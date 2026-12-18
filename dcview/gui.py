"""DCView main window."""
import json
import os
import re
import threading
import time

import numpy as np
import pyqtgraph as pg
import tifffile
from pyqtgraph.Qt import QtCore, QtGui, QtWidgets

from .acquisition import AcquisitionThread
from .hisfile import write_img, write_options
from .processing import BIN_FACTORS_H, BIN_FACTORS_V, FrameProcessor
from . import background, camparams, errorlog, theme
from .recorder import (NAME_PATTERN_HELP, HisSequenceWriter, IntegratorSink, RamSequence,
                       TiffSequenceWriter, ImgSequenceWriter, available_memory_bytes, buffer_budget_bytes, make_filename, with_ext, IMAGE_EXTS)
from .remote import CommLog, RemoteCommands, RemoteServer
from .roi import COLORS, TYPE_LABEL, RoiManager, write_hipic_profile
from .i18n import tr

pg.setConfigOptions(imageAxisOrder="row-major")

from .i18n import SETTINGS_FILE  # noqa: E402  (next to DCView.exe when frozen)


class DecimatedImageItem(pg.ImageItem):
    """ImageItem that, when the image is shown smaller than 100 %, draws every k-th pixel
    instead of pyqtgraph's block mean (which costs about 10 ms per 1920x1200 frame and yields
    a float image). Display only: self.image stays the full image for the histogram, cursor
    read-out etc."""

    def render(self):
        full = self.image
        if not self.autoDownsample or full is None or full.ndim != 2 or full.size == 0:
            return super().render()
        xds, yds = self._computeDownsampleFactors()
        if xds is None:
            self._unrenderable = True
            return
        self.image = full if (xds, yds) == (1, 1) else np.ascontiguousarray(full[::yds, ::xds])
        self.autoDownsample = False
        try:
            super().render()
        finally:
            self.image = full
            self.autoDownsample = True
        self._lastDownsample = (xds, yds)

DEFAULTS = {
    "exposure_ms": 10.0,
    "binning": 1,
    "subarray_on": False,
    "subarray": [0, 0, 1920, 1200],
    "trigger": "internal",
    "trigger_positive": True,
    "gain": 0,
    "defect_correct": True,
    "format": "TIFF",
    "ram_wrap": False,
    "stop_live_after_record": True,
    "ai_n": 10,
    "ai_32bit": True,
    "ai_clear": True,
    "ai_mean": False,
    "folder": os.path.expanduser("~"),
    "prefix": "image",
    "start_num": 1,
    "nframes": 100,
    "pattern_tiff": "{prefix}{num:04d}.tif",   # TIFF sequence (also RAM): NAME0001.tif
    "pattern_his": "{prefix}.his",             # HIS: one file NAME.his
    "pattern_img": "{prefix}{num:04d}.img",   # HiPic IMG sequence: NAME0001.img
    "auto_levels": True,
    "rotation": 0,
    "flip_h": False,
    "flip_v": False,
    "remote_enabled": False,
    "language": "ja",
    "remote_cmd_port": 1001,
    "remote_data_port": 1002,
    "remote_scope": "local",        # "local" = this PC only, "network" = all networks
    "remote_allowed": "",           # comma separated client IPs (wildcards ok); empty = any
    "remote_log_file": False,       # communication log in log/remote_YYYYMMDD.log (one file per day)
    "remote_appinfo": "DCView",     # answer of Appinfo(type); "HiPic" for old HiPic clients
    "nbuf": 64,                     # minimum camera ring buffer (frames)
    "ring_buffer_s": 2.0,           # ring buffer length in seconds of frames at the current rate
    "ring_buffer_max_gb": 4.0,      # upper limit of the ring buffer memory
    "writer_threads": 4,            # parallel workers for TIFF writing / frame processing
    "his_write_mode": "auto",       # HIS: auto (local: simple, network: unbuffered) / simple / parallel / unbuffered
    "his_io_threads": 16,           # writes in flight for parallel / unbuffered (network drives)
    "his_block_mb": 32,             # size of each unbuffered write [MB] (8 was slower on a 10 GbE share)
    "soft_bin_h": 1,
    "soft_bin_v": 1,
    "save_roi_only": False,
    "profile_auto_y": True,         # profile plot: intensity axis follows the data
    "profile_y_range": [0, 4095],   # used when profile_auto_y is off
    "zone_colors": dict(theme.DEFAULT),   # pale background per window zone (see theme.py)
    "write_buffer_percent": 80,     # main-memory buffer for streaming: % of free memory at start
    "write_buffer_prefill": True,   # prepare buffer memory a few seconds ahead of need, in the background
    "bg_on": False,                 # background subtraction of the displayed image
    "bg_file": "",                  # background image (TIFF / IMG)
    "bg_offset": 0,                 # constant added during the subtraction
    "show_crosshair": False,        # cross-hair lines on the image
    "crosshair_pos": None,          # [x, y] in displayed-image pixels; None = image centre
    "pixel_size_um": 0.0,           # size of one camera pixel at the sample [um]; 0 = not set
    "show_scalebar": False,         # scale bar (needs pixel_size_um)
    "profile_cursors": True,        # two cursors in the profile plot; peak / FWHM between them
}

TRIGGERS = [(tr("内部"), "internal"), (tr("外部（エッジ）"), "external_edge"),
            (tr("外部（レベル）"), "external_level"), (tr("外部（同期読み出し）"), "external_sync"),
            (tr("ソフトウェア"), "software")]


def load_settings():
    s = dict(DEFAULTS)
    d = {}
    try:
        with open(SETTINGS_FILE, encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        pass
    if isinstance(d, dict):
        s.update(d)
        # older versions had one pattern for every format; a changed sequence pattern is kept for TIFF
        s.pop("his_unbuffered", None)          # replaced by his_write_mode
        old = s.pop("pattern", None)
        if (old and "pattern_tiff" not in d and old != "{prefix}{num:03d}.tif"
                and "{num" in old and not old.lower().endswith((".his", ".img"))):
            s["pattern_tiff"] = old
    # a stored pattern that cannot work goes back to the default
    for key in ("pattern_tiff", "pattern_img", "pattern_his"):
        p = s.get(key)
        ok = isinstance(p, str) and p.strip() != ""
        if ok:
            try:
                make_filename(p, "x", 1)
            except (KeyError, ValueError, IndexError):
                ok = False
        if ok and key != "pattern_his" and "{num" not in p:
            ok = False                       # every frame would get the same name
        if not ok:
            s[key] = DEFAULTS[key]
    return s


PATTERN_DEFAULTS = {"TIFF": DEFAULTS["pattern_tiff"], "HIS": DEFAULTS["pattern_his"],
                    "IMG": DEFAULTS["pattern_img"]}
SEQ_EXT = {"TIFF": ".tif", "HIS": ".his", "IMG": ".img"}


def pattern_kind(fmt):
    """Name pattern used by a storage target: RAM is saved later, normally as TIFF."""
    return fmt if fmt in ("HIS", "IMG") else "TIFF"


def save_settings(s):
    try:
        with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
            json.dump(s, f, indent=2, ensure_ascii=False)
    except OSError:
        pass


# ====================================================================== drawing
class DrawViewBox(pg.ViewBox):
    """ViewBox that can draw a rectangle / ellipse / line ROI by mouse drag
    (with Shift: square / circle), and place a point ROI by a click."""
    drawn = QtCore.Signal(str, float, float, float, float)

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.draw_kind = None
        self._rubber = None

    def mouseClickEvent(self, ev):
        if self.draw_kind == "point" and ev.button() == QtCore.Qt.MouseButton.LeftButton:
            ev.accept()
            p = self.mapSceneToView(ev.scenePos())
            self.draw_kind = None
            self.drawn.emit("point", float(np.floor(p.x())), float(np.floor(p.y())), 1.0, 1.0)
            return
        super().mouseClickEvent(ev)

    def mouseDragEvent(self, ev, axis=None):
        if self.draw_kind is None or ev.button() != QtCore.Qt.MouseButton.LeftButton:
            return super().mouseDragEvent(ev, axis)
        ev.accept()
        p0 = self.mapSceneToView(ev.buttonDownScenePos())
        p1 = self.mapSceneToView(ev.scenePos())
        if self.draw_kind == "point":              # a drag instead of a click: the point is put where it ends
            if ev.isFinish():
                self.draw_kind = None
                self.drawn.emit("point", float(np.floor(p1.x())), float(np.floor(p1.y())), 1.0, 1.0)
            return
        # Shift held: square / circle (equal width and height, from the start point
        # towards the cursor); checked on every move, so Shift may be pressed mid-drag
        square = (self.draw_kind in ("rect", "ellipse")
                  and bool(ev.modifiers() & QtCore.Qt.KeyboardModifier.ShiftModifier))
        if square:
            dx, dy = p1.x() - p0.x(), p1.y() - p0.y()
            side = max(abs(dx), abs(dy))
            p1 = QtCore.QPointF(p0.x() + (side if dx >= 0 else -side),
                                p0.y() + (side if dy >= 0 else -side))
        if ev.isStart():
            if self.draw_kind == "line":
                self._rubber = QtWidgets.QGraphicsLineItem()
            elif self.draw_kind == "ellipse":
                self._rubber = QtWidgets.QGraphicsEllipseItem()
            else:
                self._rubber = QtWidgets.QGraphicsRectItem()
            pen = QtGui.QPen(QtGui.QColor("#ffd400"))
            pen.setCosmetic(True)
            pen.setStyle(QtCore.Qt.PenStyle.DashLine)
            self._rubber.setPen(pen)
            self._rubber.setZValue(30)
            self.addItem(self._rubber)
        if self._rubber is not None:
            if self.draw_kind == "line":
                self._rubber.setLine(p0.x(), p0.y(), p1.x(), p1.y())
            else:
                self._rubber.setRect(QtCore.QRectF(p0, p1).normalized())
        if ev.isFinish():
            if self._rubber is not None:
                self.removeItem(self._rubber)
                self._rubber = None
            kind, self.draw_kind = self.draw_kind, None
            if kind == "line":
                self.drawn.emit(kind, p0.x(), p0.y(), p1.x() - p0.x(), p1.y() - p0.y())
            elif square:
                # same whole number of pixels for width and height
                side = max(1, round(abs(p1.x() - p0.x())))
                x0 = round(p0.x()) if p1.x() >= p0.x() else round(p0.x()) - side
                y0 = round(p0.y()) if p1.y() >= p0.y() else round(p0.y()) - side
                self.drawn.emit(kind, x0, y0, side, side)
            else:
                x0, x1 = sorted((p0.x(), p1.x()))
                y0, y1 = sorted((p0.y(), p1.y()))
                self.drawn.emit(kind, round(x0), round(y0), max(1, round(x1 - x0)),
                                max(1, round(y1 - y0)))


# ====================================================================== main window
class MainWindow(QtWidgets.QMainWindow):
    def __init__(self, cam):
        super().__init__()
        self.cam = cam
        self.s = load_settings()
        self.acq = None
        self.writer = None
        self.raw_img = None
        self.disp_img = None
        self._src_img = None         # displayed image before the background subtraction
        self._src_sat = None
        self._src_count = 1
        self.bg = None               # background.Background or None
        self._bg_state = None
        self._levels_set = False
        self._rec_lost = 0
        self._last_seq_count = 0
        self.ram_seq = None          # RamSequence kept in memory until saved / discarded
        self.ram_saved = True
        self._feeder = None
        self.rotation = int(self.s["rotation"])
        self.flip_h = bool(self.s["flip_h"])
        self.flip_v = bool(self.s["flip_v"])
        self.sat_level = int(self.s.get("saturation_level") or (2 ** cam.bits_per_channel() - 1))

        from . import __version__
        self.setWindowTitle(f"DCView {__version__} — {cam.model}  {cam.serial}")
        self.resize(1500, 950)
        self._build_ui()
        self._apply_camera_settings(initial=True)
        self._bg_restore()

        self.remote = None
        self.remote_cmds = RemoteCommands(self)
        if self.s["remote_enabled"]:
            self.remote_on.setChecked(True)

        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self._poll)
        self.timer.start(250)

    # ================================================================== UI
    def _build_ui(self):
        central = QtWidgets.QWidget()
        self.setCentralWidget(central)
        lay = QtWidgets.QHBoxLayout(central)

        # ---------------- left: image + profile/ROI table
        split = QtWidgets.QSplitter(QtCore.Qt.Orientation.Vertical)
        lay.addWidget(split, stretch=1)

        self.vb = DrawViewBox()
        self.vb.invertY(True)
        self.vb.setAspectLocked(True)
        self.vb.drawn.connect(self._roi_drawn)
        self.img_item = DecimatedImageItem()
        self.img_item.setAutoDownsample(True)      # draw at screen resolution, not 1920x1200
        self.vb.addItem(self.img_item)
        self.gview = pg.GraphicsView()
        self.gview.setCentralItem(self.vb)
        self.gview.scene().sigMouseMoved.connect(self._mouse_moved)

        imgw = QtWidgets.QWidget()
        iv = QtWidgets.QVBoxLayout(imgw)
        iv.setContentsMargins(0, 0, 0, 0)
        iv.setSpacing(2)
        topzone = QtWidgets.QWidget()
        topzone.setObjectName("zone_top")
        topzone.setAttribute(QtCore.Qt.WidgetAttribute.WA_StyledBackground, True)
        tz = QtWidgets.QVBoxLayout(topzone)
        tz.setContentsMargins(4, 4, 4, 4)
        tz.setSpacing(2)
        tz.addWidget(self._build_lut_bar())
        iv.addWidget(topzone)
        # info bar below the image: cursor, selected ROI, zoom (own colour zone)
        viewzone = QtWidgets.QWidget()
        viewzone.setObjectName("zone_view")
        viewzone.setAttribute(QtCore.Qt.WidgetAttribute.WA_StyledBackground, True)
        info = QtWidgets.QHBoxLayout(viewzone)
        info.setContentsMargins(4, 3, 4, 3)
        mono = QtGui.QFont("Consolas")
        mono.setStyleHint(QtGui.QFont.StyleHint.Monospace)
        self.lbl_info_cursor = QtWidgets.QLabel(tr("カーソル: -"))
        self.lbl_info_cursor.setFont(mono)
        self.lbl_info_cursor.setMinimumWidth(300)
        self.lbl_info_roi = QtWidgets.QLabel("ROI: -")
        self.lbl_info_roi.setFont(mono)
        info.addWidget(self.lbl_info_cursor)
        info.addWidget(self.lbl_info_roi, stretch=1)
        self.lbl_bg = QtWidgets.QLabel("")       # shown while the background subtraction is on
        self.lbl_bg.setVisible(False)
        info.addWidget(self.lbl_bg)
        info.addSpacing(12)
        info.addWidget(QtWidgets.QLabel(tr("倍率")))
        self.zoom_box = QtWidgets.QComboBox()
        self.zoom_box.setEditable(True)
        self.zoom_box.setInsertPolicy(QtWidgets.QComboBox.InsertPolicy.NoInsert)
        self.zoom_box.setFixedWidth(80)
        self.zoom_box.setToolTip(tr("表示倍率（100% = 画像1画素が画面1ドット）。選ぶか入力して Enter"))
        for z in (10, 25, 50, 100, 200, 400, 800):
            self.zoom_box.addItem(f"{z}%", z)
        self.zoom_box.activated.connect(lambda i: self._set_zoom(self.zoom_box.itemData(i)))
        self.zoom_box.lineEdit().returnPressed.connect(self._zoom_entered)
        info.addWidget(self.zoom_box)
        b = QtWidgets.QPushButton(tr("全体"))
        b.setToolTip(tr("画像全体を表示"))
        b.setFixedWidth(50)
        b.clicked.connect(self._zoom_fit)
        info.addWidget(b)
        b = QtWidgets.QPushButton(tr("等倍"))
        b.setToolTip(tr("1 画素 = 画面 1 ドット（中心を保つ）"))
        b.setFixedWidth(50)
        b.clicked.connect(self._zoom_1to1)
        info.addWidget(b)
        # image with scroll bars (enabled when the zoomed image is larger than the view)
        grid = QtWidgets.QGridLayout()
        grid.setSpacing(0)
        self.hscroll = QtWidgets.QScrollBar(QtCore.Qt.Orientation.Horizontal)
        self.vscroll = QtWidgets.QScrollBar(QtCore.Qt.Orientation.Vertical)
        self.hscroll.valueChanged.connect(self._hscrolled)
        self.vscroll.valueChanged.connect(self._vscrolled)
        grid.addWidget(self.gview, 0, 0)
        grid.addWidget(self.vscroll, 0, 1)
        grid.addWidget(self.hscroll, 1, 0)
        iv.addLayout(grid, stretch=1)
        iv.addWidget(viewzone)
        self.vb.sigRangeChanged.connect(lambda *_: self._update_scrollbars())
        split.addWidget(imgw)

        # The masks are reduced here (_set_overlay: a screen pixel is coloured if ANY of its image
        # pixels is marked), not by pyqtgraph's auto-downsampling: that one averages, so single
        # saturated pixels and thin lines vanished whenever the image was shown smaller than 100 %.
        self.sat_item = pg.ImageItem()
        self.sat_item.setZValue(10)
        self._sat_lut = np.array([[0, 0, 0, 0], [255, 0, 0, 255]], dtype=np.uint8)
        self.vb.addItem(self.sat_item)
        # pixels above the upper display limit (yellow, as in HiPic); red is drawn on top of it
        self.over_item = pg.ImageItem()
        self.over_item.setZValue(9)
        self._over_lut = np.array([[0, 0, 0, 0], [255, 255, 0, 255]], dtype=np.uint8)
        self.vb.addItem(self.over_item)
        self._overlay_f = 1
        self.vb.sigRangeChanged.connect(lambda *_: self._overlay_zoom_changed())
        self.vb.sigResized.connect(lambda *_: self._overlay_zoom_changed())

        # cross-hair (two lines that can be dragged) and scale bar
        cpen = pg.mkPen("#00ff66", width=1)
        chover = pg.mkPen("#00ff66", width=3)
        lab = dict(color="#00ff66", fill=(0, 0, 0, 120))
        self.cross_v = pg.InfiniteLine(angle=90, movable=True, pen=cpen, hoverPen=chover,
                                       label="{value:.0f}", labelOpts=dict(position=0.04, **lab))
        self.cross_h = pg.InfiniteLine(angle=0, movable=True, pen=cpen, hoverPen=chover,
                                       label="{value:.0f}", labelOpts=dict(position=0.04, **lab))
        for ln in (self.cross_v, self.cross_h):
            ln.setZValue(15)
            ln.setVisible(False)
            self.vb.addItem(ln, ignoreBounds=True)
            ln.sigPositionChangeFinished.connect(lambda *_: self._crosshair_moved())
        pos = self.s.get("crosshair_pos")
        self._cross_pos = tuple(pos) if isinstance(pos, (list, tuple)) and len(pos) == 2 else None
        self.scalebar = pg.ScaleBar(size=100, width=4, brush=pg.mkBrush("#ffffff"),
                                    pen=pg.mkPen("#000000"), suffix="m")
        self.scalebar.text.setColor("#ffffff")
        self.scalebar.text.fill = pg.mkBrush(0, 0, 0, 140)
        self.scalebar.setParentItem(self.vb)
        self.scalebar.anchor((1, 1), (1, 1), offset=(-24, -30))
        self.scalebar.setZValue(30)
        self.scalebar.setVisible(False)
        self._scalebar_key = None
        self.vb.sigRangeChanged.connect(lambda *_: self._update_scalebar())

        self.roiman = RoiManager(self.vb)
        self.roiman.changed.connect(self._roi_changed)
        self.roiman.selectionChanged.connect(lambda i: self._roi_changed())

        bottom = QtWidgets.QTabWidget()
        bottom.setObjectName("zone_bottom")
        split.addWidget(bottom)
        split.setSizes([700, 250])

        # profile tab
        pw = QtWidgets.QWidget()
        pl = QtWidgets.QVBoxLayout(pw)
        pl.setContentsMargins(2, 2, 2, 2)
        h = QtWidgets.QHBoxLayout()
        h.addWidget(QtWidgets.QLabel(tr("矩形・楕円ROIの積算方向")))
        self.prof_mode = QtWidgets.QComboBox()
        self.prof_mode.addItem(tr("水平（列ごと）"), "horizontal")
        self.prof_mode.addItem(tr("垂直（行ごと）"), "vertical")
        self.prof_mode.currentIndexChanged.connect(lambda *_: self._update_profile())
        h.addWidget(self.prof_mode)
        h.addSpacing(16)
        self.prof_auto = QtWidgets.QCheckBox(tr("強度軸を自動調整"))
        self.prof_auto.setToolTip(tr("オフにすると強度軸の範囲を固定します（下限・上限で指定。グラフ上のマウス操作でも変えられます）"))
        h.addWidget(self.prof_auto)
        self.prof_lo = QtWidgets.QDoubleSpinBox()
        self.prof_hi = QtWidgets.QDoubleSpinBox()
        for sb, lab in ((self.prof_lo, tr("下限")), (self.prof_hi, tr("上限"))):
            sb.setRange(-1e12, 1e12)
            sb.setDecimals(1)
            sb.setKeyboardTracking(False)
            sb.setMinimumWidth(80)
            h.addWidget(QtWidgets.QLabel(lab))
            h.addWidget(sb)
        h.addStretch(1)
        b = QtWidgets.QPushButton(tr("プロファイル保存…"))
        b.clicked.connect(self._save_profile)
        h.addWidget(b)
        pl.addLayout(h)
        h = QtWidgets.QHBoxLayout()
        self.prof_cur_cb = QtWidgets.QCheckBox(tr("2 本のカーソル"))
        self.prof_cur_cb.setToolTip(tr("グラフに 2 本のカーソルを表示します（ドラッグで移動）。"
                                       "ピークと半値幅はカーソルの間だけで求めます"))
        self.prof_cur_cb.setChecked(bool(self.s.get("profile_cursors", True)))
        h.addWidget(self.prof_cur_cb)
        b = QtWidgets.QPushButton(tr("カーソルを戻す"))
        b.setToolTip(tr("カーソルをプロファイルの両端の近くに戻します"))
        b.clicked.connect(lambda *_: self._prof_cursor_reset())
        h.addWidget(b)
        self.prof_peak = QtWidgets.QLabel(tr("ピーク: -"))
        self.prof_peak.setFont(mono)
        self.prof_peak.setToolTip(tr("プロファイルの最大値の位置と値、半値幅（FWHM）。"
                                     "半値はプロファイルの最小値と最大値の中間で、グラフに破線で示します"))
        h.addWidget(self.prof_peak, 1)
        pl.addLayout(h)
        self.prof_plot = pg.PlotWidget()
        self.prof_plot.showGrid(x=True, y=True, alpha=0.3)
        self.prof_plot.setLabel("left", tr("強度"))
        self.prof_curve = self.prof_plot.plot(pen=pg.mkPen("#ffd400", width=1.5))
        self.prof_fwhm = self.prof_plot.plot(
            pen=pg.mkPen("#ff4040", width=2, style=QtCore.Qt.PenStyle.DashLine))
        # two cursors: peak and FWHM are taken from the part of the profile between them
        self.prof_cursors = []
        self._prof_cur_busy = False
        self._prof_cur_reset = True
        for n in range(2):
            ln = pg.InfiniteLine(angle=90, movable=True, pen=pg.mkPen("#00c0ff", width=1),
                                 hoverPen=pg.mkPen("#00c0ff", width=3), label="{value:.1f}",
                                 labelOpts=dict(position=0.92 - 0.1 * n, color="#00c0ff", fill=(0, 0, 0, 150)))
            ln.setZValue(30)
            ln.setVisible(False)
            self.prof_plot.addItem(ln, ignoreBounds=True)
            ln.sigPositionChanged.connect(lambda *_: self._prof_cursor_moved())
            self.prof_cursors.append(ln)
        self.prof_cur_cb.toggled.connect(lambda *_: self._prof_cursor_moved())
        pl.addWidget(self.prof_plot)
        lo, hi = (list(self.s.get("profile_y_range") or [0, 4095]) + [0, 4095])[:2]
        self.prof_lo.setValue(float(lo))
        self.prof_hi.setValue(float(hi))
        self.prof_auto.setChecked(bool(self.s.get("profile_auto_y", True)))
        self._prof_y_auto(self.prof_auto.isChecked(), keep_current=False)
        self.prof_auto.toggled.connect(self._prof_y_auto)
        self.prof_lo.valueChanged.connect(lambda *_: self._prof_y_fixed())
        self.prof_hi.valueChanged.connect(lambda *_: self._prof_y_fixed())
        pvb = self.prof_plot.getViewBox()
        pvb.sigRangeChangedManually.connect(lambda *_: self._prof_y_from_plot(manual=True))
        pvb.sigStateChanged.connect(lambda *_: self._prof_y_from_plot())
        bottom.addTab(pw, tr("プロファイル"))

        # ROI table tab
        self.roi_table = QtWidgets.QTableWidget(0, 14)
        self.roi_table.setHorizontalHeaderLabels(
            ["#", tr("種類"), "X1", "Y1", "X2", "Y2", tr("幅"), tr("高さ"), tr("平均"), "SD", tr("最小"), tr("最大"), tr("合計"), tr("画素数")])
        self.roi_table.verticalHeader().hide()
        self.roi_table.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.roi_table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.roi_table.cellClicked.connect(self._roi_table_clicked)
        self.roi_table.horizontalHeader().setSectionResizeMode(
            QtWidgets.QHeaderView.ResizeMode.Stretch)
        bottom.addTab(self.roi_table, tr("ROI統計"))
        self.bottom_tabs = bottom

        # ---------------- right: control tabs
        right = QtWidgets.QWidget()
        right.setObjectName("zone_controls")
        right.setAttribute(QtCore.Qt.WidgetAttribute.WA_StyledBackground, True)
        right.setFixedWidth(360)
        rl = QtWidgets.QVBoxLayout(right)
        rl.setContentsMargins(4, 4, 4, 4)
        lay.addWidget(right)

        # live buttons always visible
        h = QtWidgets.QHBoxLayout()
        self.btn_live = QtWidgets.QPushButton(tr("ライブ開始"))
        self.btn_live.setCheckable(True)
        self.btn_live.toggled.connect(self._toggle_live)
        h.addWidget(self.btn_live)
        self.btn_single = QtWidgets.QPushButton(tr("1枚取得"))
        self.btn_single.setToolTip(tr("1フレームだけ取得して止める（HiPic の Acquire）"))
        self.btn_single.clicked.connect(self.api_acquire_single)
        h.addWidget(self.btn_single)
        self.btn_ai = QtWidgets.QPushButton(tr("積算"))
        self.btn_ai.setToolTip(tr("アナログインテグレーション：設定枚数を積算して1枚にする（カメラタブで設定）"))
        self.btn_ai.clicked.connect(self._ai_clicked)
        h.addWidget(self.btn_ai)
        self.btn_soft = QtWidgets.QPushButton(tr("ソフトトリガー"))
        self.btn_soft.clicked.connect(self._fire)
        h.addWidget(self.btn_soft)
        rl.addLayout(h)

        tabs = QtWidgets.QTabWidget()
        rl.addWidget(tabs, stretch=1)
        tabs.addTab(self._build_camera_tab(), tr("カメラ"))
        tabs.addTab(self._build_display_tab(), tr("表示・ROI"))
        tabs.addTab(self._build_save_tab(), tr("保存"))
        tabs.addTab(self._build_remote_tab(), tr("通信"))

        # status
        g = QtWidgets.QGroupBox(tr("状態"))
        g.setObjectName("zone_status")
        f = QtWidgets.QFormLayout(g)
        self.lbl_fps = QtWidgets.QLabel("-")
        self.lbl_shape = QtWidgets.QLabel("-")
        self.lbl_stats = QtWidgets.QLabel("-")
        self.lbl_cursor = QtWidgets.QLabel("-")
        self.lbl_temp = QtWidgets.QLabel("-")
        f.addRow(tr("フレームレート"), self.lbl_fps)
        f.addRow(tr("画像サイズ"), self.lbl_shape)
        f.addRow(tr("最小/平均/最大"), self.lbl_stats)
        f.addRow(tr("カーソル"), self.lbl_cursor)
        f.addRow(tr("センサ温度"), self.lbl_temp)
        rl.addWidget(g)

        self.statusBar().showMessage("Ready")
        self._build_menu()
        self.apply_zone_colors(self.s.get("zone_colors") or theme.DEFAULT)
        QtGui.QShortcut(QtGui.QKeySequence(QtCore.Qt.Key.Key_Delete), self,
                        activated=self._roi_delete_selected)

    def _build_menu(self):
        from .i18n import LANG, LANGUAGES
        m = self.menuBar().addMenu("言語 / Language" if LANG == "ja" else "Language / 言語")
        grp = QtGui.QActionGroup(self)
        for code, name in LANGUAGES:
            a = QtGui.QAction(name, self, checkable=True)
            a.setChecked(code == LANG)
            a.triggered.connect(lambda _=False, c=code: self._set_language(c))
            grp.addAction(a)
            m.addAction(a)
        vm = self.menuBar().addMenu(tr("表示"))
        a = QtGui.QAction(tr("ゾーンの色…"), self)
        a.triggered.connect(self._zone_color_dialog)
        vm.addAction(a)
        cm = self.menuBar().addMenu(tr("カメラ"))
        a = QtGui.QAction(tr("カメラパラメータ…"), self)
        a.triggered.connect(self._show_cam_params)
        cm.addAction(a)
        hm = self.menuBar().addMenu(tr("ヘルプ"))
        a = QtGui.QAction(tr("DCView について"), self)
        a.triggered.connect(self._about)
        hm.addAction(a)

    def apply_zone_colors(self, colors):
        """Pale background per zone (style sheet) and matching plot backgrounds / axis colours."""
        colors = dict(theme.DEFAULT, **(colors or {}))
        self.s["zone_colors"] = colors
        self.setStyleSheet(theme.stylesheet(colors))
        self.gview.setBackground(colors.get("image") or "#000000")
        for widget, zone, axes in ((self.hist, "top", [self.hist.item.axis]),
                                   (self.prof_plot, "bottom",
                                    [self.prof_plot.getAxis("left"), self.prof_plot.getAxis("bottom")])):
            bg = colors.get(zone) or "#000000"
            widget.setBackground(bg)
            for ax in axes:
                ax.setPen(theme.ink(bg))
                ax.setTextPen(theme.ink(bg))
        self._plot_ink = theme.ink(colors.get("bottom") or "#000000")
        # profile curve: yellow on dark, dark orange on pale backgrounds
        self._prof_light = theme.is_light(colors.get("bottom"))
        self._update_profile()

    def _zone_color_dialog(self):
        dlg = theme.ZoneColorDialog(self.s.get("zone_colors") or theme.DEFAULT,
                                    self.apply_zone_colors, self)
        if dlg.exec() == QtWidgets.QDialog.DialogCode.Accepted:
            save_settings(self._collect_settings())

    def _about(self):
        from . import __version__
        import platform
        txt = (f"<h3>DCView {__version__}</h3>"
               + tr("浜松ホトニクス DCAM-API 対応カメラのビューワー兼レコーダー")
               + f"<br><br>{tr('カメラ')}: {self.cam.model} {self.cam.serial}"
               + f"<br>Python {platform.python_version()}, Qt {QtCore.qVersion()}, "
               + f"pyqtgraph {pg.__version__}, numpy {np.__version__}"
               + "<br><br>" + tr("ライセンス: GNU General Public License v3.0（LICENSE を参照）")
               + "<br>" + tr("DCAM-API・HiPic・ORCA は浜松ホトニクス株式会社の製品・商標です。"
                             "DCView は浜松ホトニクスの製品ではありません。"))
        QtWidgets.QMessageBox.about(self, tr("DCView について"), txt)

    def _set_language(self, code):
        from .i18n import LANG
        self.s["language"] = code
        save_settings(self._collect_settings())
        if code == LANG:
            return
        msg = ("Language set to English. Restart DCView to apply." if code == "en"
               else "言語を日本語にしました。DCView を再起動すると切り替わります。")
        QtWidgets.QMessageBox.information(self, "DCView", msg)

    @staticmethod
    def _shrink_gradient(g, rect, tick):
        """Smaller grey-scale bar (rect) and level handles (tick) of a pyqtgraph gradient."""
        try:
            state = g.saveState()
            g.rectSize = rect
            g.tickSize = tick
            g.setMaxDim(rect + tick)
            g.setOrientation(g.orientation)          # rebuild transforms with the new sizes
            g.restoreState(state)                    # recreate the handles at the new size
            g.setLength(g.length)
        except Exception:  # noqa: BLE001  (layout detail only; keep pyqtgraph's default)
            pass

    def _build_lut_bar(self):
        """Horizontal histogram / LUT on top of the image (HiPic style: lower and upper
        limits set independently)."""
        w = QtWidgets.QWidget()
        h = QtWidgets.QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        self.hist = pg.HistogramLUTWidget(orientation="horizontal")
        self.hist.setImageItem(self.img_item)
        # the histogram is refreshed from _poll() (a few Hz) instead of on every frame
        try:
            self.img_item.sigImageChanged.disconnect(self.hist.item.imageChanged)
        except (TypeError, RuntimeError):
            pass
        # axis (20 px) + histogram + grey-scale gradient with level handles (30 px) must all fit;
        # tight margins keep the histogram close to the top
        it = self.hist.item
        try:
            it.layout.setContentsMargins(0, 0, 0, 0)
            it.layout.setSpacing(0)
        except AttributeError:
            pass
        it.vb.setMinimumHeight(30)
        self._shrink_gradient(it.gradient, rect=7.5, tick=10)   # grey bar 1/2, handles 2/3 of pyqtgraph's 15 px
        self.hist.setContentsMargins(0, 0, 0, 0)
        self.hist.setFixedHeight(20 + 34 + 18)
        self.hist.sigLevelsChanged.connect(self._hist_levels_changed)
        h.addWidget(self.hist, stretch=1)
        g = QtWidgets.QGridLayout()
        top = 2 ** 16 - 1
        self.lut_lo = QtWidgets.QSpinBox()
        self.lut_lo.setRange(0, top)
        self.lut_hi = QtWidgets.QSpinBox()
        self.lut_hi.setRange(0, top)
        for sb in (self.lut_lo, self.lut_hi):
            sb.setKeyboardTracking(False)
            sb.setFixedWidth(90)
            sb.valueChanged.connect(self._lut_spin_changed)
        g.addWidget(QtWidgets.QLabel(tr("下限")), 0, 0)
        g.addWidget(self.lut_lo, 0, 1)
        g.addWidget(QtWidgets.QLabel(tr("上限")), 1, 0)
        g.addWidget(self.lut_hi, 1, 1)
        self.auto_levels = QtWidgets.QCheckBox(tr("自動"))
        self.auto_levels.setToolTip(tr("フレームごとに 0.5〜99.5% の範囲へ合わせる"))
        self.auto_levels.setChecked(self.s["auto_levels"])
        g.addWidget(self.auto_levels, 0, 2)
        b = QtWidgets.QPushButton(tr("1回"))
        b.setToolTip(tr("今のフレームで1回だけ自動調整"))
        b.setFixedWidth(50)
        b.clicked.connect(self.api_auto_lut)
        g.addWidget(b, 1, 2)
        b = QtWidgets.QPushButton(tr("全範囲"))
        b.setToolTip(tr('0〜{0}').format(self.sat_level))
        b.setFixedWidth(60)
        b.clicked.connect(lambda: self._set_levels(0, self._value_top(self.disp_img), manual=True))
        g.addWidget(b, 0, 3)
        b = QtWidgets.QPushButton(tr("最小〜最大"))
        b.setFixedWidth(80)
        b.clicked.connect(self._lut_minmax)
        g.addWidget(b, 1, 3)
        h.addLayout(g)
        return w

    def _set_levels(self, lo, hi, manual=False):
        lo, hi = float(lo), float(hi)
        if hi <= lo:
            hi = lo + 1
        if manual:
            self.auto_levels.setChecked(False)
        self.hist.setLevels(lo, hi)
        self._levels_set = True

    def _hist_levels_changed(self, *_):
        lo, hi = self.hist.getLevels()
        for sb, v in ((self.lut_lo, lo), (self.lut_hi, hi)):
            sb.blockSignals(True)
            sb.setValue(int(round(v)))
            sb.blockSignals(False)
        if not getattr(self, "_in_show", False):     # _show() draws the overlays itself
            self._draw_overlays()

    def _lut_spin_changed(self, *_):
        self._set_levels(self.lut_lo.value(), self.lut_hi.value(), manual=True)

    def _lut_minmax(self):
        if self.disp_img is not None:
            self._set_levels(self.disp_img.min(), self.disp_img.max(), manual=True)

    def _build_camera_tab(self):
        w = QtWidgets.QWidget()
        f = QtWidgets.QFormLayout(w)
        self.exp = QtWidgets.QDoubleSpinBox()
        self.exp.setDecimals(3)
        self.exp.setRange(0.026, 10000.0)
        self.exp.setSuffix(" ms")
        self.exp.setValue(self.s["exposure_ms"])
        self.exp.setKeyboardTracking(False)
        self.exp.valueChanged.connect(self._exposure_changed)
        f.addRow(tr("露光時間"), self.exp)

        self.gain = QtWidgets.QSpinBox()
        self.gain.setRange(0, 240)
        self.gain.setValue(int(self.s["gain"]))
        self.gain.setKeyboardTracking(False)
        self.gain.setToolTip(tr("CONTRAST GAIN（0〜240、アナログゲイン 1×〜15.8×）"))
        self.gain.valueChanged.connect(self._gain_changed)
        f.addRow(tr("ゲイン"), self.gain)
        self.defect = QtWidgets.QCheckBox(tr("欠陥画素補正"))
        self.defect.setChecked(self.s["defect_correct"])
        self.defect.toggled.connect(lambda on: self.cam.set_defect_correct(on))
        f.addRow(self.defect)

        sw = QtWidgets.QWidget()
        sl = QtWidgets.QHBoxLayout(sw)
        sl.setContentsMargins(0, 0, 0, 0)
        self.sbin_h = QtWidgets.QComboBox()
        self.sbin_v = QtWidgets.QComboBox()
        for cb, key, factors in ((self.sbin_h, "soft_bin_h", BIN_FACTORS_H),
                                 (self.sbin_v, "soft_bin_v", BIN_FACTORS_V)):
            for b in factors:
                cb.addItem(str(b), b)
            cb.setCurrentIndex(max(0, cb.findData(int(self.s[key]))))
            cb.currentIndexChanged.connect(lambda *_: self._soft_binning_changed())
        sl.addWidget(QtWidgets.QLabel(tr("横")))
        sl.addWidget(self.sbin_h)
        sl.addWidget(QtWidgets.QLabel(tr("× 縦")))
        sl.addWidget(self.sbin_v)
        sl.addStretch(1)
        sw.setToolTip(tr("DCView が行う加算ビニング（横は 1〜64、縦は 1〜16 の2のべき乗）。端の余り画素は切り捨て、"
                         "65535 で頭打ち。表示と保存の両方に適用"))
        f.addRow(tr("ソフトビニング"), sw)
        f.addRow(QtWidgets.QLabel(tr("── 変えるとすぐ反映（ライブは自動で再開）──")))
        self.binning = QtWidgets.QComboBox()
        for b in self.cam.binning_options():
            self.binning.addItem(f"{b}×{b}", b)
        self.binning.setCurrentIndex(max(0, self.binning.findData(self.s["binning"])))
        self.binning.activated.connect(lambda *_: self._cam_combo_changed(tr("ビニング"), self.binning))
        f.addRow(tr("ビニング"), self.binning)

        self.trigger = QtWidgets.QComboBox()
        for label, key in TRIGGERS:
            self.trigger.addItem(label, key)
        self.trigger.setCurrentIndex(max(0, self.trigger.findData(self.s["trigger"])))
        self.trigger.activated.connect(lambda *_: self._cam_combo_changed(tr("トリガー"), self.trigger))
        f.addRow(tr("トリガー"), self.trigger)
        self.trig_pol = QtWidgets.QComboBox()
        self.trig_pol.addItem(tr("正（立ち上がり）"), True)
        self.trig_pol.addItem(tr("負（立ち下がり）"), False)
        self.trig_pol.setCurrentIndex(0 if self.s["trigger_positive"] else 1)
        self.trig_pol.activated.connect(lambda *_: self._cam_combo_changed(tr("トリガー極性"), self.trig_pol))
        f.addRow(tr("トリガー極性"), self.trig_pol)

        self.sub_on = QtWidgets.QCheckBox(tr("サブアレイを使う（オン／オフはすぐ反映）"))
        self.sub_on.setToolTip(tr("チェックするとサブアレイで読み出します。X・Y・幅・高さを変えたときは「サブアレイの値を適用」"))
        self.sub_on.setChecked(self.s["subarray_on"])
        self.sub_on.toggled.connect(self._sub_toggled)
        f.addRow(self.sub_on)
        sw = QtWidgets.QWidget()
        sl = QtWidgets.QGridLayout(sw)
        sl.setContentsMargins(0, 0, 0, 0)
        W, H = self.cam.sensor_size()
        self.sub = []
        for i, (lab, mx) in enumerate([("X", W), ("Y", H), (tr("幅"), W), (tr("高さ"), H)]):
            sb = QtWidgets.QSpinBox()
            sb.setRange(0, mx)
            sb.setSingleStep(2)
            sb.setValue(int(self.s["subarray"][i]))
            sb.valueChanged.connect(lambda *_: self._mark_sub_pending())
            sl.addWidget(QtWidgets.QLabel(lab), i // 2, (i % 2) * 2)
            sl.addWidget(sb, i // 2, (i % 2) * 2 + 1)
            self.sub.append(sb)
        f.addRow(sw)
        b = QtWidgets.QPushButton(tr("選択中の矩形ROIをサブアレイに"))
        b.setToolTip(tr("回転・反転なしの表示のときに使えます"))
        b.clicked.connect(self._subarray_from_roi)
        f.addRow(b)
        self.btn_apply = QtWidgets.QPushButton(tr("サブアレイの値を適用"))
        self.btn_apply.setToolTip(tr("X・Y・幅・高さの変更をカメラに送ります（サブアレイを使うときだけ有効）"))
        self.btn_apply.clicked.connect(self._apply_subarray_values)
        f.addRow(self.btn_apply)
        self._sub_pending = False
        self._update_apply_button()

        g = QtWidgets.QGroupBox(tr("アナログインテグレーション"))
        gf = QtWidgets.QFormLayout(g)
        self.ai_n = QtWidgets.QSpinBox()
        self.ai_n.setRange(1, 1_000_000)
        self.ai_n.setValue(int(self.s["ai_n"]))
        gf.addRow(tr("積算枚数"), self.ai_n)
        self.ai_32 = QtWidgets.QCheckBox(tr("32ビット画像で作る"))
        self.ai_32.setToolTip(tr("オフにすると16ビット（65535で頭打ち）"))
        self.ai_32.setChecked(self.s["ai_32bit"])
        gf.addRow(self.ai_32)
        self.ai_clear = QtWidgets.QCheckBox(tr("開始時にクリア"))
        self.ai_clear.setToolTip(tr("オフにすると前回の積算結果に足し込む"))
        self.ai_clear.setChecked(self.s["ai_clear"])
        gf.addRow(self.ai_clear)
        self.ai_mean = QtWidgets.QCheckBox(tr("平均で出力（16ビット）"))
        self.ai_mean.setChecked(self.s["ai_mean"])
        self.ai_mean.toggled.connect(lambda on: self.ai_32.setEnabled(not on))
        self.ai_32.setEnabled(not self.ai_mean.isChecked())
        gf.addRow(self.ai_mean)
        f.addRow(g)
        return w

    def _build_display_tab(self):
        w = QtWidgets.QWidget()
        v = QtWidgets.QVBoxLayout(w)

        g = QtWidgets.QGroupBox(tr("画像の向き（表示と保存の両方に適用）"))
        f = QtWidgets.QFormLayout(g)
        self.rot_combo = QtWidgets.QComboBox()
        for r in (0, 90, 180, 270):
            self.rot_combo.addItem(tr('{0}°（時計回り）').format(r) if r else "0°", r)
        self.rot_combo.setCurrentIndex(self.rot_combo.findData(self.rotation))
        self.rot_combo.currentIndexChanged.connect(
            lambda *_: self.api_set_display(rotation=self.rot_combo.currentData()))
        f.addRow(tr("回転"), self.rot_combo)
        self.cb_fh = QtWidgets.QCheckBox(tr("左右反転"))
        self.cb_fh.setChecked(self.flip_h)
        self.cb_fh.toggled.connect(lambda on: self.api_set_display(flip_h=on))
        self.cb_fv = QtWidgets.QCheckBox(tr("上下反転"))
        self.cb_fv.setChecked(self.flip_v)
        self.cb_fv.toggled.connect(lambda on: self.api_set_display(flip_v=on))
        h = QtWidgets.QHBoxLayout()
        h.addWidget(self.cb_fh)
        h.addWidget(self.cb_fv)
        f.addRow(h)
        v.addWidget(g)

        g = QtWidgets.QGroupBox(tr("表示"))
        gv = QtWidgets.QVBoxLayout(g)
        self.show_sat = QtWidgets.QCheckBox(tr('飽和画素（≥{0}）を赤で表示').format(self.sat_level))
        self.show_sat.setChecked(True)
        self.show_sat.toggled.connect(lambda *_: self._draw_overlays())
        gv.addWidget(self.show_sat)
        self.show_over = QtWidgets.QCheckBox(tr("表示上限を超えた画素を黄色で表示"))
        self.show_over.setToolTip(tr("ヒストグラム／LUT の上限より大きい画素。飽和画素は赤が優先"))
        self.show_over.setChecked(True)
        self.show_over.toggled.connect(lambda *_: self._draw_overlays())
        gv.addWidget(self.show_over)
        h = QtWidgets.QHBoxLayout()
        self.cb_cross = QtWidgets.QCheckBox(tr("十字線を表示"))
        self.cb_cross.setToolTip(tr("線はドラッグで動かせます（位置は線の端の数字、設定に保存）"))
        self.cb_cross.setChecked(bool(self.s["show_crosshair"]))
        self.cb_cross.toggled.connect(lambda *_: self._crosshair_toggled())
        h.addWidget(self.cb_cross)
        b = QtWidgets.QPushButton(tr("中心に戻す"))
        b.clicked.connect(lambda *_: self._crosshair_place(reset=True))
        h.addWidget(b)
        gv.addLayout(h)
        h = QtWidgets.QHBoxLayout()
        h.addWidget(QtWidgets.QLabel(tr("画素サイズ")))
        self.px_size = QtWidgets.QDoubleSpinBox()
        self.px_size.setRange(0, 100000)
        self.px_size.setDecimals(4)
        self.px_size.setSuffix(" µm")
        self.px_size.setSpecialValueText(tr("未設定"))
        self.px_size.setKeyboardTracking(False)
        self.px_size.setToolTip(tr("試料位置でのカメラ 1 画素（ビニングなし）の大きさ。ビニングとソフトウェアビニングは"
                                   "自動で掛けます。スケールバーと半値幅の µm 表示に使います"))
        self.px_size.setValue(float(self.s.get("pixel_size_um") or 0))
        self.px_size.valueChanged.connect(lambda *_: self._pixel_size_changed())
        h.addWidget(self.px_size, stretch=1)
        self.cb_scalebar = QtWidgets.QCheckBox(tr("スケールバー"))
        self.cb_scalebar.setChecked(bool(self.s["show_scalebar"]))
        self.cb_scalebar.toggled.connect(lambda *_: self._update_scalebar())
        h.addWidget(self.cb_scalebar)
        gv.addLayout(h)
        self._crosshair_toggled()
        v.addWidget(g)

        g = QtWidgets.QGroupBox(tr("バックグラウンド減算（表示）"))
        gv = QtWidgets.QVBoxLayout(g)
        self.bg_on = QtWidgets.QCheckBox(tr("背景画像を引いて表示（0 未満は 0）"))
        self.bg_on.setToolTip(tr("表示・統計・プロファイル・「現在の画像を保存」に適用。"
                                 "連続記録（TIFF／HIS／IMG／RAM）は生データのまま保存"))
        self.bg_on.setChecked(bool(self.s["bg_on"]))
        self.bg_on.toggled.connect(lambda *_: self._bg_changed())
        gv.addWidget(self.bg_on)
        h = QtWidgets.QHBoxLayout()
        self.bg_file = QtWidgets.QLineEdit()
        self.bg_file.setReadOnly(True)
        self.bg_file.setPlaceholderText(tr("背景画像（TIFF / IMG）"))
        h.addWidget(self.bg_file, stretch=1)
        b = QtWidgets.QPushButton("…")
        b.setFixedWidth(32)
        b.setToolTip(tr("背景画像のファイルを選ぶ（表示画像と同じ画素数の TIFF / IMG）"))
        b.clicked.connect(self._bg_browse)
        h.addWidget(b)
        gv.addLayout(h)
        h = QtWidgets.QHBoxLayout()
        h.addWidget(QtWidgets.QLabel(tr("オフセット")))
        self.bg_offset = QtWidgets.QSpinBox()
        self.bg_offset.setRange(0, 65535)
        self.bg_offset.setKeyboardTracking(False)
        self.bg_offset.setFixedWidth(90)
        self.bg_offset.setValue(int(self.s["bg_offset"]))
        self.bg_offset.setToolTip(tr("減算のときに足す定数。暗い部分のノイズが 0 で切れて平均がずれるのを防ぐ"))
        self.bg_offset.valueChanged.connect(lambda *_: self._bg_changed())
        h.addWidget(self.bg_offset)
        h.addStretch(1)
        gv.addLayout(h)
        self.bg_status = QtWidgets.QLabel("")
        self.bg_status.setWordWrap(True)
        gv.addWidget(self.bg_status)
        v.addWidget(g)

        g = QtWidgets.QGroupBox(tr("ROI（画像上をドラッグして描く・最大10個）"))
        gl = QtWidgets.QGridLayout(g)
        self.roi_btns = {}
        bh = QtWidgets.QHBoxLayout()
        for kind, label in [("rect", tr("矩形")), ("ellipse", tr("楕円")), ("line", tr("ライン")),
                            ("point", tr("ポイント"))]:
            b = QtWidgets.QPushButton(label)
            b.setCheckable(True)
            b.toggled.connect(lambda on, k=kind: self._roi_draw_mode(k, on))
            bh.addWidget(b)
            self.roi_btns[kind] = b
        self.roi_btns["point"].setToolTip(tr("画像上をクリックした画素にポイント ROI（十字）を置きます。"
                                             "その画素の値を ROI 統計の「平均」に表示します"))
        gl.addLayout(bh, 0, 0, 1, 3)
        b = QtWidgets.QPushButton(tr("選択ROIを削除"))
        b.clicked.connect(self._roi_delete_selected)
        gl.addWidget(b, 1, 0)
        b = QtWidgets.QPushButton(tr("全削除"))
        b.clicked.connect(self.roiman.clear)
        gl.addWidget(b, 1, 1)
        self.cb_show_roi = QtWidgets.QCheckBox(tr("ROIを表示"))
        self.cb_show_roi.setChecked(True)
        self.cb_show_roi.setToolTip(tr("オフにすると画像上の ROI を隠します（統計とプロファイルは続きます）。"
                                       "新しく ROI を描くとオンに戻ります"))
        self.cb_show_roi.toggled.connect(self.roiman.set_visible)
        gl.addWidget(self.cb_show_roi, 1, 2)
        gl.addWidget(QtWidgets.QLabel(tr("ROIは画面（＝保存画像）の座標で扱います。\nDeleteキーで選択ROIを削除。")), 2, 0, 1, 3)
        # coordinates of the selected ROI: type a value and press Enter
        self.roi_sel_label = QtWidgets.QLabel(tr("選択中のROI: -"))
        gl.addWidget(self.roi_sel_label, 3, 0, 1, 3)
        eg = QtWidgets.QGridLayout()
        self.roi_edits = {}
        for n, (key, lab) in enumerate([("x1", "X1"), ("y1", "Y1"), ("x2", "X2"), ("y2", "Y2"),
                                        ("w", tr("幅")), ("h", tr("高さ"))]):
            le = QtWidgets.QLineEdit()
            le.setEnabled(False)
            le.setToolTip(tr("値を入力して Enter で反映します。X1・Y1・X2・Y2 はその辺（端点）だけが動き、"
                             "幅・高さは X1・Y1 を保ったまま X2・Y2 が変わります"))
            le.returnPressed.connect(lambda k=key: self._roi_edit_entered(k))
            eg.addWidget(QtWidgets.QLabel(lab), n // 2, (n % 2) * 2)
            eg.addWidget(le, n // 2, (n % 2) * 2 + 1)
            self.roi_edits[key] = le
        gl.addLayout(eg, 4, 0, 1, 3)
        h = QtWidgets.QHBoxLayout()
        h.addWidget(QtWidgets.QLabel(tr("ライン幅")))
        self.roi_line_w = QtWidgets.QSpinBox()
        self.roi_line_w.setRange(1, 999)
        self.roi_line_w.setSuffix(tr(" 画素"))
        self.roi_line_w.setKeyboardTracking(False)
        self.roi_line_w.setToolTip(tr("ライン ROI の幅。線に直交する方向にこの画素数を平均してプロファイルにします"
                                      "（1 = 線上の値だけ）。選択中のラインと、これから描くラインに使います"))
        self.roi_line_w.valueChanged.connect(self._roi_line_width_changed)
        h.addWidget(self.roi_line_w)
        h.addStretch(1)
        gl.addLayout(h, 5, 0, 1, 3)
        v.addWidget(g)
        v.addStretch(1)
        return w

    def _build_save_tab(self):
        w = QtWidgets.QWidget()
        f = QtWidgets.QFormLayout(w)
        self.fmt = QtWidgets.QComboBox()
        self.fmt.addItem(tr("TIFF連番（NAME0001.tif …）"), "TIFF")
        self.fmt.addItem(tr("IMG連番（HiPic、NAME0001.img …）"), "IMG")
        self.fmt.addItem(tr("HIS ストリーミング（1ファイル）"), "HIS")
        self.fmt.addItem(tr("RAM に取り込み（後で保存）"), "RAM")
        self.fmt.setCurrentIndex(max(0, self.fmt.findData(self.s["format"])))
        self._patterns = {"TIFF": self.s["pattern_tiff"], "HIS": self.s["pattern_his"], "IMG": self.s["pattern_img"]}
        self._pattern_kind_shown = pattern_kind(self.fmt.currentData())
        self.fmt.currentIndexChanged.connect(lambda *_: self._format_changed())
        f.addRow(tr("記録先"), self.fmt)
        self.ram_wrap = QtWidgets.QCheckBox(tr("ラップアラウンド（RAM のみ）"))
        self.ram_wrap.setToolTip(tr("停止するまで撮り続け、最新の「枚数」分だけを RAM に残す"))
        self.ram_wrap.setChecked(self.s["ram_wrap"])
        self.ram_wrap.toggled.connect(lambda *_: self._update_preview())
        f.addRow(self.ram_wrap)
        h = QtWidgets.QHBoxLayout()
        self.folder = QtWidgets.QLineEdit(self.s["folder"])
        h.addWidget(self.folder)
        b = QtWidgets.QPushButton("…")
        b.setFixedWidth(30)
        b.clicked.connect(self._browse)
        h.addWidget(b)
        f.addRow(tr("フォルダ"), h)
        self.prefix = QtWidgets.QLineEdit(self.s["prefix"])
        f.addRow(tr("接頭辞"), self.prefix)
        self.start_num = QtWidgets.QSpinBox()
        self.start_num.setRange(0, 99999999)
        self.start_num.setValue(self.s["start_num"])
        f.addRow(tr("開始番号"), self.start_num)
        self.nframes = QtWidgets.QSpinBox()
        self.nframes.setRange(0, 100_000_000)
        self.nframes.setSpecialValueText(tr("停止まで"))
        self.nframes.setValue(self.s["nframes"])
        f.addRow(tr("枚数"), self.nframes)
        self.pattern = QtWidgets.QLineEdit(self._patterns[self._pattern_kind_shown])
        self.pattern.setToolTip(NAME_PATTERN_HELP + tr("\n命名規則は TIFF・IMG・HIS で別々に覚えます（RAM は TIFF と同じ）。"
                                                       "IMG・HIS では拡張子がそれぞれ .img・.his になります"))
        self.pattern.textChanged.connect(lambda t: self._patterns.__setitem__(self._pattern_kind_shown, t))
        h = QtWidgets.QHBoxLayout()
        h.addWidget(self.pattern)
        b = QtWidgets.QPushButton(tr("既定"))
        b.setToolTip(tr("この記録先の既定の命名規則に戻す（TIFF: {prefix}{num:04d}.tif、IMG: {prefix}{num:04d}.img、HIS: {prefix}.his）"))
        b.clicked.connect(lambda: self.pattern.setText(PATTERN_DEFAULTS[self._pattern_kind_shown]))
        h.addWidget(b)
        f.addRow(tr("命名規則"), h)
        self.name_preview = QtWidgets.QLabel()
        self.name_preview.setStyleSheet("color: gray")
        self.name_preview.setWordWrap(True)
        f.addRow("", self.name_preview)
        for x in (self.prefix, self.pattern, self.folder):
            x.textChanged.connect(self._update_preview)
        for x in (self.start_num, self.nframes):
            x.valueChanged.connect(self._update_preview)
        self._update_preview()
        h = QtWidgets.QHBoxLayout()
        self.btn_rec = QtWidgets.QPushButton(tr("連続撮影"))
        self.btn_rec.clicked.connect(self._record_clicked)
        h.addWidget(self.btn_rec)
        b = QtWidgets.QPushButton(tr("現在の画像を保存…"))
        b.setToolTip(tr("表示中のフレームを TIFF または HiPic IMG で保存"))
        b.clicked.connect(self._save_current_dialog)
        h.addWidget(b)
        f.addRow(h)
        self.stop_after = QtWidgets.QCheckBox(tr("撮影が終わったらライブを止める（最終フレームを表示）"))
        self.stop_after.setChecked(self.s["stop_live_after_record"])
        f.addRow(self.stop_after)
        self.roi_only = QtWidgets.QCheckBox(tr("選択中のROIの範囲だけ保存"))
        self.roi_only.setToolTip(tr("矩形・楕円ROI（楕円は外接矩形）の範囲を切り出して保存。"
                                    "連続撮影・RAMからの保存・現在の画像の保存・積算結果に適用"))
        self.roi_only.setChecked(self.s["save_roi_only"])
        f.addRow(self.roi_only)
        self.rec_progress = QtWidgets.QProgressBar()
        self.rec_progress.setTextVisible(True)
        f.addRow(self.rec_progress)

        g = QtWidgets.QGroupBox(tr("書き出しバッファ（メインメモリ）"))
        g.setToolTip(tr("TIFF連番・HIS の連続撮影で、ディスクへの書き込みが一時的に遅れても、"
                        "その間のフレームをメモリにためて取りこぼしを防ぎます"))
        gf = QtWidgets.QFormLayout(g)
        self.buf_pct = QtWidgets.QSpinBox()
        self.buf_pct.setRange(5, 90)
        self.buf_pct.setSingleStep(5)
        self.buf_pct.setSuffix(" %")
        self.buf_pct.setValue(int(self.s["write_buffer_percent"]))
        self.buf_pct.setToolTip(tr("撮影開始時の空きメモリのうち、この割合まで使います（2 GB は常に残します）"))
        self.buf_pct.valueChanged.connect(lambda *_: self._update_buffer_info())
        gf.addRow(tr("空きメモリの"), self.buf_pct)
        self.buf_prefill = QtWidgets.QCheckBox(tr("先回りして確保する（推奨）"))
        self.buf_prefill.setToolTip(tr("数秒分のメモリを先に用意しておき、待ちが増えるのに合わせて少しずつ足します。"
                                       "オフにすると、必要になったその場で確保します（高速カメラでは取りこぼしの原因になることがあります）"))
        self.buf_prefill.setChecked(bool(self.s["write_buffer_prefill"]))
        gf.addRow(self.buf_prefill)
        self.lbl_buf = QtWidgets.QLabel()
        self.lbl_buf.setWordWrap(True)
        gf.addRow(self.lbl_buf)
        f.addRow(g)
        self._buf_info_t = 0.0

        g = QtWidgets.QGroupBox(tr("RAM の画像"))
        gl = QtWidgets.QGridLayout(g)
        self.lbl_ram = QtWidgets.QLabel(tr("なし"))
        gl.addWidget(self.lbl_ram, 0, 0, 1, 3)
        self.ram_slider = QtWidgets.QSlider(QtCore.Qt.Orientation.Horizontal)
        self.ram_slider.valueChanged.connect(self._ram_show)
        gl.addWidget(self.ram_slider, 1, 0, 1, 2)
        self.ram_index = QtWidgets.QSpinBox()
        self.ram_index.valueChanged.connect(self.ram_slider.setValue)
        self.ram_slider.valueChanged.connect(self.ram_index.setValue)
        gl.addWidget(self.ram_index, 1, 2)
        self.btn_ram_tif = QtWidgets.QPushButton(tr("TIFF連番で保存"))
        self.btn_ram_tif.clicked.connect(lambda: self._ram_save_clicked("TIFF"))
        gl.addWidget(self.btn_ram_tif, 2, 0)
        self.btn_ram_img = QtWidgets.QPushButton(tr("IMG連番で保存"))
        self.btn_ram_img.clicked.connect(lambda: self._ram_save_clicked("IMG"))
        gl.addWidget(self.btn_ram_img, 2, 1)
        self.btn_ram_his = QtWidgets.QPushButton(tr("HISで保存"))
        self.btn_ram_his.clicked.connect(lambda: self._ram_save_clicked("HIS"))
        gl.addWidget(self.btn_ram_his, 2, 2)
        self.btn_ram_del = QtWidgets.QPushButton(tr("破棄"))
        self.btn_ram_del.clicked.connect(lambda: self.api_ram_discard(ask=True))
        gl.addWidget(self.btn_ram_del, 3, 2)
        note = QtWidgets.QLabel(tr("保存先と名前は上のフォルダ・接頭辞・開始番号と、各形式の命名規則を使います"))
        note.setWordWrap(True)
        note.setStyleSheet("color: gray")
        gl.addWidget(note, 3, 0, 1, 2)
        f.addRow(g)
        self._update_ram_ui()
        return w

    def _build_remote_tab(self):
        w = QtWidgets.QWidget()
        v = QtWidgets.QVBoxLayout(w)
        f = QtWidgets.QFormLayout()
        self.remote_on = QtWidgets.QCheckBox(tr("RemoteEx互換サーバを有効にする"))
        self.remote_on.toggled.connect(self._remote_toggle)
        f.addRow(self.remote_on)
        self.cmd_port = QtWidgets.QSpinBox()
        self.cmd_port.setRange(1, 65535)
        self.cmd_port.setValue(int(self.s["remote_cmd_port"]))
        f.addRow(tr("コマンドポート"), self.cmd_port)
        self.data_port = QtWidgets.QSpinBox()
        self.data_port.setRange(1, 65535)
        self.data_port.setValue(int(self.s["remote_data_port"]))
        f.addRow(tr("データポート"), self.data_port)
        self.remote_scope = QtWidgets.QComboBox()
        self.remote_scope.addItem(tr("このPCのみ"), "local")
        self.remote_scope.addItem(tr("ネットワーク全体"), "network")
        self.remote_scope.setCurrentIndex(max(0, self.remote_scope.findData(self.s["remote_scope"])))
        f.addRow(tr("受付範囲"), self.remote_scope)
        self.remote_allowed = QtWidgets.QLineEdit(self.s["remote_allowed"])
        self.remote_allowed.setPlaceholderText(tr("例: 192.168.1.10, 10.0.0.*（空欄 = 制限なし）"))
        self.remote_allowed.setToolTip(tr("「ネットワーク全体」のとき接続を許可するIPアドレス。カンマ区切り、* 使用可"))
        f.addRow(tr("許可IP"), self.remote_allowed)
        self.remote_scope.currentIndexChanged.connect(
            lambda *_: self.remote_allowed.setEnabled(self.remote_scope.currentData() == "network"))
        self.remote_allowed.setEnabled(self.remote_scope.currentData() == "network")
        self.lbl_clients = QtWidgets.QLabel(tr("停止中"))
        f.addRow(tr("接続"), self.lbl_clients)
        note = QtWidgets.QLabel(tr("通信には認証がありません。信頼できるネットワークでのみ使ってください。"))
        note.setWordWrap(True)
        note.setStyleSheet("color: gray")
        f.addRow(note)
        self.comm_log = CommLog()
        self.remote_log_cb = QtWidgets.QCheckBox(tr("通信ログをファイルに保存する（日ごと）"))
        self.remote_log_cb.setToolTip(os.path.join(self.comm_log.folder, "remote_YYYYMMDD.log"))
        f.addRow(self.remote_log_cb)
        v.addLayout(f)
        v.addWidget(QtWidgets.QLabel(tr("通信ログ")))
        self.remote_log = QtWidgets.QPlainTextEdit()
        self.remote_log.setReadOnly(True)
        self.remote_log.setMaximumBlockCount(500)
        v.addWidget(self.remote_log, stretch=1)
        if self.s["remote_log_file"]:
            err = self.comm_log.start("log on (DCView started)")
            if err:
                self._remote_logged(tr('通信ログのファイルに書けません: {0}').format(err))
            self.remote_log_cb.setChecked(err is None)
        self.remote_log_cb.toggled.connect(self._remote_log_toggled)
        return w

    # ================================================================== camera settings
    def _collect_settings(self):
        self.s.update(
            exposure_ms=self.exp.value(), binning=self.binning.currentData(),
            subarray_on=self.sub_on.isChecked(), subarray=[sb.value() for sb in self.sub],
            trigger=self.trigger.currentData(), trigger_positive=self.trig_pol.currentData(),
            gain=self.gain.value(), defect_correct=self.defect.isChecked(),
            format=self.fmt.currentData(), ram_wrap=self.ram_wrap.isChecked(),
            stop_live_after_record=self.stop_after.isChecked(),
            soft_bin_h=self.sbin_h.currentData(), soft_bin_v=self.sbin_v.currentData(),
            save_roi_only=self.roi_only.isChecked(),
            profile_auto_y=self.prof_auto.isChecked(),
            profile_y_range=[self.prof_lo.value(), self.prof_hi.value()],
            write_buffer_percent=self.buf_pct.value(), write_buffer_prefill=self.buf_prefill.isChecked(),
            ai_n=self.ai_n.value(), ai_32bit=self.ai_32.isChecked(),
            ai_clear=self.ai_clear.isChecked(), ai_mean=self.ai_mean.isChecked(), folder=self.folder.text(), prefix=self.prefix.text(),
            start_num=self.start_num.value(), nframes=self.nframes.value(),
            pattern_tiff=self._patterns["TIFF"], pattern_his=self._patterns["HIS"],
            pattern_img=self._patterns["IMG"], auto_levels=self.auto_levels.isChecked(),
            rotation=self.rotation, flip_h=self.flip_h, flip_v=self.flip_v,
            remote_enabled=self.remote_on.isChecked(), remote_cmd_port=self.cmd_port.value(),
            remote_data_port=self.data_port.value(),
            remote_scope=self.remote_scope.currentData(),
            remote_allowed=self.remote_allowed.text(),
            remote_log_file=self.remote_log_cb.isChecked(),
            bg_on=self.bg_on.isChecked(), bg_file=self.bg.path if self.bg is not None else "",
            bg_offset=self.bg_offset.value(),
            show_crosshair=self.cb_cross.isChecked(),
            crosshair_pos=list(self._cross_pos) if self._cross_pos else None,
            pixel_size_um=self.px_size.value(), show_scalebar=self.cb_scalebar.isChecked(),
            profile_cursors=self.prof_cur_cb.isChecked(),
            last_camera_serial=self.cam.serial,
            language=self.s.get("language", "ja"),
            zone_colors=self.s.get("zone_colors", dict(theme.DEFAULT)),
        )
        return self.s

    def _apply_camera_settings(self, initial=False):
        """Returns error text or None."""
        if self.is_recording():
            self._msg(tr("撮影中は変更できません"))
            return "sequence running"
        was_live = self.is_live()
        if was_live:
            self._stop_live()
        cam = self.cam
        err = None
        try:
            cam.set_trigger(self.trigger.currentData(), self.trig_pol.currentData())
            cam.set_binning(self.binning.currentData())
            if self.sub_on.isChecked():
                x, y, w, h = cam.set_subarray(*[sb.value() for sb in self.sub])
                for sb, val in zip(self.sub, (x, y, w, h)):
                    sb.blockSignals(True)
                    sb.setValue(val)
                    sb.blockSignals(False)
            else:
                cam.clear_subarray()
            if initial:
                if cam.set_gain(self.gain.value()) is None:
                    self.gain.setEnabled(False)
                cam.set_defect_correct(self.defect.isChecked())
            self._set_exp_display(cam.set_exposure(self.exp.value() / 1000.0))
            hh, ww = cam.image_shape()
            self.lbl_shape.setText(f"{ww} × {hh}")
            self._levels_set = False
            self._applied_cam = (self.binning.currentIndex(), self.trigger.currentIndex(),
                                 self.trig_pol.currentIndex())
            self._sub_pending = False
            self._msg(tr("カメラ設定を適用しました"))
        except Exception as e:  # noqa: BLE001
            err = str(e)
            self._msg(tr('設定エラー: {0}').format(e), error=True)
        self.btn_soft.setEnabled(self.trigger.currentData() == "software")
        self._update_apply_button()
        if was_live:
            self._start_live()
        return err

    def _cam_combo_changed(self, what, combo):
        """Binning / trigger / polarity: applied as soon as the user picks a value."""
        err = self._apply_camera_settings()
        if err:
            prev = getattr(self, "_applied_cam", None)
            if prev is not None:
                for cb, idx in zip((self.binning, self.trigger, self.trig_pol), prev):
                    cb.blockSignals(True)
                    cb.setCurrentIndex(idx)
                    cb.blockSignals(False)
                self.btn_soft.setEnabled(self.trigger.currentData() == "software")
            reason = tr("撮影中は変更できません") if err == "sequence running" else err
            self._msg(tr("{0}を変更できません: {1}").format(what, reason), error=True)
        else:
            self._msg(tr("{0}: {1}").format(what, combo.currentText()))

    def _mark_sub_pending(self):
        self._sub_pending = True
        self._update_apply_button()

    def _update_apply_button(self):
        """The button is only useful with the subarray on; it is highlighted while edits are not yet sent."""
        if not hasattr(self, "btn_apply"):
            return
        on = self.sub_on.isChecked()
        self.btn_apply.setEnabled(on)
        pending = on and getattr(self, "_sub_pending", False)
        self.btn_apply.setText(tr("サブアレイの値を適用（未適用の変更あり）") if pending else tr("サブアレイの値を適用"))
        self.btn_apply.setStyleSheet(
            f"QPushButton {{ background-color: {theme.ACCENT}; color: white; font-weight: bold; }}" if pending else "")

    def _apply_subarray_values(self):
        if self._apply_camera_settings() is None:
            self._msg(tr("サブアレイの値を適用しました"))

    def _set_exp_display(self, sec):
        self.exp.blockSignals(True)
        self.exp.setValue(sec * 1000.0)
        self.exp.blockSignals(False)

    def _exposure_changed(self, ms):
        self.api_set_exposure(ms / 1000.0)

    def _gain_changed(self, v):
        if self.cam.set_gain(v) is None:
            self._msg(tr("ゲインを設定できませんでした"), error=True)

    def _subarray_from_roi(self):
        r = self.roiman.rois.get(self.roiman.selected)
        if r is None or r.kind not in ("rect", "ellipse"):
            self._msg(tr("矩形ROIを選択してください"))
            return
        if self.rotation or self.flip_h or self.flip_v:
            self._msg(tr("回転・反転なしの表示で使ってください"))
            return
        x, y, dx, dy = r.rect()
        bx = self.binning.currentData() * self.sbin_h.currentData()
        by = self.binning.currentData() * self.sbin_v.currentData()
        ox, oy = (self.sub[0].value(), self.sub[1].value()) if self.sub_on.isChecked() else (0, 0)
        W, H = self.cam.sensor_size()
        x = max(0, int(ox + x * bx)); y = max(0, int(oy + y * by))
        w = min(W - x, int(dx * bx)); h = min(H - y, int(dy * by))
        for sb, val in zip(self.sub, (x // 2 * 2, y // 2 * 2, w // 2 * 2, h // 2 * 2)):
            sb.setValue(val)
        self.sub_on.blockSignals(True)          # values first; applied with "Apply"
        self.sub_on.setChecked(True)
        self.sub_on.blockSignals(False)
        self._sub_pending = True
        self._update_apply_button()
        self._msg(tr("サブアレイの値を設定しました。「サブアレイの値を適用」で反映します"))

    # ================================================================== live
    def is_live(self):
        return self.acq is not None and self.acq.isRunning()

    def is_recording(self):
        return self.writer is not None

    def _toggle_live(self, on):
        if on:
            self._start_live()
        else:
            if self.is_recording():
                self.api_seq_stop()
            self._stop_live()

    def _start_live(self, single=False):
        if self.acq is not None:
            if self.acq.isRunning():
                return
            self.acq = None
        acq = AcquisitionThread(self.cam, nbuf=self._ring_frames(), single=single)
        acq.display_proc = self._processor()
        acq.sat_level = self.sat_level
        acq.newFrame.connect(self._on_frame)
        acq.stats.connect(self._on_stats)
        acq.recordDone.connect(self._on_rec_done)
        acq.recordProgress.connect(self._on_rec_progress)
        acq.error.connect(lambda m: self._msg(m, error=True))
        acq.finished.connect(lambda t=acq: self._acq_finished(t))
        self.acq = acq
        acq.start()
        self._set_live_button(True, single)

    def _ring_frames(self):
        """Camera ring buffer: about ring_buffer_s seconds of frames, limited in memory, so
        short stalls of the PC (disk, other programs) do not lose frames at high rates."""
        hh, ww = self.cam.image_shape()
        frame_bytes = max(hh * ww * 2, 1)
        fps = self.cam.get_framerate() or 100.0
        want = int(np.ceil(fps * float(self.s["ring_buffer_s"])))
        cap = int(float(self.s["ring_buffer_max_gb"]) * 1024**3 // frame_bytes)
        return max(8, min(max(int(self.s["nbuf"]), want), max(cap, 8)))

    def _stop_live(self):
        if self.acq is None:
            return
        self.acq.stop()
        self.acq = None
        self._set_live_button(False)
        self.lbl_fps.setText("-")

    def _acq_finished(self, t):
        if t is self.acq:
            self.acq = None
            self._set_live_button(False)

    def _set_live_button(self, on, single=False):
        self.btn_live.blockSignals(True)
        self.btn_live.setChecked(on and not single)
        self.btn_live.setText(tr("ライブ停止") if on and not single else tr("ライブ開始"))
        self.btn_live.blockSignals(False)

    def _fire(self):
        try:
            self.cam.fire_trigger()
        except Exception as e:  # noqa: BLE001
            self._msg(tr('トリガー失敗: {0}').format(e), error=True)

    # ================================================================== display
    def _processor(self):
        """Snapshot of software binning + orientation (no crop)."""
        return FrameProcessor(self.sbin_h.currentData(), self.sbin_v.currentData(),
                              self.rotation, self.flip_h, self.flip_v)

    def _process_raw(self, raw):
        p = self._processor()
        return p(raw), p.mask(raw >= self.sat_level)

    def _refresh_processing(self):
        """Settings that change the processed image (binning, orientation) were changed."""
        if self.acq is not None:
            self.acq.display_proc = self._processor()
        if getattr(self, "_viewing_ram", False):
            self._msg(tr("RAM の画像は取り込んだときの向きのままです（新しい向きは次の撮影から）"))
        elif getattr(self, "_viewing_ai", False):
            self._msg(tr("積算結果は積算したときの設定のままです（新しい設定は次の積算から）"))
        elif self.raw_img is not None:
            img, sat = self._process_raw(self.raw_img)
            self._show(img, keep_levels=True, sat_mask=sat)

    def _soft_binning_changed(self):
        if self.is_recording():
            self._msg(tr("撮影中の記録は開始時のビニングのままです"))
        self._levels_set = False
        self._refresh_processing()

    def _on_frame(self, fr, ts, fs):
        try:
            self.raw_img = fr.raw
            self._viewing_ram = False
            self._viewing_ai = False
            self._show(fr.img, sat_mask=fr.sat)
        finally:
            if self.acq is not None:
                self.acq.frame_shown()

    def _show(self, img, keep_levels=False, sat_mask=None, bg_count=1):
        """Draw a frame. Kept light: heavy statistics run in _poll() a few times a second.
        sat_mask: saturation mask for images that are not single frames (integration).
        bg_count: number of frames summed in img (the background is subtracted that often)."""
        self._src_img, self._src_sat, self._src_count = img, sat_mask, bg_count
        if sat_mask is not None and img.dtype == np.uint16:
            # A sum clipped at 65535 (software binning, 16-bit integration) is saturated too,
            # even if none of the camera pixels in it reached the camera's own limit.
            clip = img == 65535
            if clip.any():
                sat_mask = sat_mask | clip
        sub = self._bg_subtract(img, bg_count)
        if sub is not None:
            if sat_mask is None and bg_count == 1:
                sat_mask = img >= self.sat_level     # saturation is judged before the subtraction
            img = sub
        first = (self.disp_img is None or self.disp_img.shape != img.shape
                 or self.disp_img.dtype != img.dtype)
        self.disp_img = img
        self._disp_sat = sat_mask
        self._stats_dirty = True
        if (self.auto_levels.isChecked() or not self._levels_set) and not keep_levels:
            lo, hi = np.percentile(img[::8, ::8], (0.5, 99.5))
            levels = (float(lo), float(max(hi, lo + 1)))
            self._levels_set = True
            self._in_show = True
            try:
                self._set_levels_quiet(levels)
            finally:
                self._in_show = False
        else:
            levels = tuple(self.img_item.levels) if self.img_item.levels is not None else (0, self.sat_level)
        self.img_item.setImage(img, autoLevels=False, levels=levels)
        if first:
            self.vb.autoRange(padding=0)
            self.hist.setHistogramRange(0, self._value_top(img) + 1)
            self.lbl_shape.setText(f"{img.shape[1]} × {img.shape[0]}")
            self._update_histogram()
        self._draw_overlays()
        if first:
            self._crosshair_place()
        self._update_scalebar()
        self._update_cursor()
        now = time.perf_counter()
        if first or now - getattr(self, "_last_prof", 0) > 0.1:     # profile ≤ 10 Hz
            self._last_prof = now
            self._update_profile()

    # ------------------------------------------------------------ background subtraction
    def _bg_subtract(self, img, count=1):
        """Background-subtracted copy of img; None when the subtraction is off or cannot be used."""
        out = None
        if not self.bg_on.isChecked():
            state = "off"
        elif self.bg is None:
            state = "nofile"
        elif self.bg.shape != img.shape:
            state = "mismatch"
        else:
            out = self.bg.subtract(img, self.bg_offset.value(), count)
            state = "on"
        if state != self._bg_state:
            self._bg_state = state
            self._bg_update_status()
        return out

    def _bg_update_status(self):
        """Texts of the display tab and of the mark below the image."""
        bg, state = self.bg, self._bg_state
        warn = []
        if bg is None:
            text = tr("背景画像が選ばれていません")
        else:
            h, w = bg.shape
            text = tr("{0} × {1}、{2} ビット、最小 {3} / 平均 {4} / 最大 {5}").format(
                w, h, bg.img.dtype.itemsize * 8, bg.min, f"{bg.mean:.1f}", bg.max)
            if state == "mismatch" and self._src_img is not None:
                ih, iw = self._src_img.shape
                warn.append(tr("大きさが違うため減算していません（表示画像は {0} × {1}）").format(iw, ih))
            if bg.exposure_s is not None:
                try:
                    exp = self.cam.get_exposure()
                except Exception:  # noqa: BLE001
                    exp = None
                if exp and abs(bg.exposure_s - exp) > 0.01 * exp:
                    warn.append(tr("背景の露光時間（{0} ms）が今の設定（{1} ms）と違います").format(
                        f"{bg.exposure_s * 1000:g}", f"{exp * 1000:g}"))
            if bg.max > self._value_top(None) * self.sbin_h.currentData() * self.sbin_v.currentData():
                warn.append(tr("背景の値が 1 フレームの上限より大きい（積算の合計では？ 平均で作った背景を使ってください）"))
        if warn:
            text += "<br><span style='color:#C00000'>" + "<br>".join(warn) + "</span>"
        self.bg_status.setText(text)
        mark = {"on": tr("背景減算中"), "mismatch": tr("背景減算: 大きさ不一致"),
                "nofile": tr("背景減算: 画像なし")}.get(state, "")
        self.lbl_bg.setText(mark)
        self.lbl_bg.setStyleSheet(
            "QLabel { color: white; font-weight: bold; padding: 1px 6px; border-radius: 3px; "
            f"background-color: {theme.ACCENT if state == 'on' else '#C00000'}; }}")
        self.lbl_bg.setVisible(bool(mark))

    def _bg_changed(self):
        """Switch, offset or file changed: draw the current image again."""
        self._bg_state = None
        if self._src_img is not None:
            self._show(self._src_img, sat_mask=self._src_sat, bg_count=self._src_count)
        else:
            self._bg_state = ("off" if not self.bg_on.isChecked() else
                              "nofile" if self.bg is None else "ready")
            self._bg_update_status()

    def _bg_load(self, path):
        """Returns error text or None."""
        try:
            self.bg = background.load(path)
        except (OSError, ValueError) as e:
            return tr("背景画像を読めません: {0}").format(e)
        self.bg_file.setText(path)
        self.bg_file.setToolTip(path)
        return None

    def _bg_browse(self):
        start = os.path.dirname(self.bg.path) if self.bg is not None else self.folder.text()
        path, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, tr("背景画像を選ぶ"), start, tr("画像") + " (*.tif *.tiff *.img);;All files (*)")
        if not path:
            return
        err = self._bg_load(path)
        if err:
            self._msg(err, error=True)
            return
        if self.bg_on.isChecked():
            self._bg_changed()
        else:
            self.bg_on.setChecked(True)          # choosing a file switches the subtraction on
        self._msg(tr("背景画像: {0}").format(path))

    def _bg_restore(self):
        """Background file of the last session (start-up)."""
        path = self.s.get("bg_file") or ""
        if path:
            err = self._bg_load(path)
            if err:
                self._msg(err, error=True)
        self._bg_changed()

    def background_info(self):
        """For _info.json / the camera parameter file."""
        return dict(file=self.bg.path if self.bg is not None else None,
                    subtract_on_display=self.bg_on.isChecked(), offset=self.bg_offset.value())

    # ------------------------------------------------------------ camera parameters
    def _cam_param_data(self):
        m = self._meta(props=False)
        for k in ("camera", "serial", "orientation_note"):
            m.pop(k, None)
        bgi = m.pop("background", {})
        m.update(background_file=bgi.get("file"), background_subtract=bgi.get("subtract_on_display"),
                 background_offset=bgi.get("offset"))
        return camparams.collect(self.cam, m)

    def _show_cam_params(self):
        dlg = getattr(self, "_cam_dlg", None)
        if dlg is None:
            dlg = self._cam_dlg = camparams.CameraParamsDialog(self._cam_param_data,
                                                              self.folder.text(), self)
        else:
            dlg.refresh()
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()

    def _draw_overlays(self):
        """Coloured overlays on the displayed image, each a 1-byte mask drawn through a
        2-entry LUT and only when needed: yellow = above the upper display limit (as in
        HiPic), red on top of it = saturated."""
        img = getattr(self, "disp_img", None)
        if img is None or not hasattr(self, "show_over"):
            return
        f = self._overlay_f = self._overlay_factor()
        m = self._above_display_limit(img) if self.show_over.isChecked() else None
        self._set_overlay(self.over_item, m, self._over_lut, f)
        m = None
        if self.show_sat.isChecked():
            m = getattr(self, "_disp_sat", None)
            if m is None:
                m = img >= self.sat_level
        self._set_overlay(self.sat_item, m, self._sat_lut, f)

    # ---------------------------------------------------------------- cross-hair / scale bar
    def _crosshair_toggled(self):
        on = self.cb_cross.isChecked()
        for ln in (self.cross_v, self.cross_h):
            ln.setVisible(on)
        if on:
            self._crosshair_place()

    def _crosshair_place(self, reset=False):
        """Put the lines at the stored position; at the image centre if there is none, if it is
        outside the image, or on request."""
        img = getattr(self, "disp_img", None)
        if img is None:
            return
        h, w = img.shape
        pos = None if reset else self._cross_pos
        if not pos or not (0 <= pos[0] <= w and 0 <= pos[1] <= h):
            pos = (w / 2.0, h / 2.0)
        self._cross_pos = (float(pos[0]), float(pos[1]))
        for ln, v in ((self.cross_v, pos[0]), (self.cross_h, pos[1])):
            # no blockSignals here: the label follows sigPositionChanged
            # (sigPositionChangeFinished, which calls _crosshair_moved, is only sent after a drag)
            ln.setValue(v)
            # the label skips its update while the line is hidden, and setValue sends
            # nothing when the value is unchanged: refresh the text explicitly
            if ln.isVisible() and getattr(ln, "label", None) is not None:
                ln.label.valueChanged()

    def _crosshair_moved(self):
        self._cross_pos = (float(round(self.cross_v.value())), float(round(self.cross_h.value())))
        self._crosshair_place()

    def _pixel_um(self):
        """(horizontal, vertical) size of one displayed pixel in um, or None if not set."""
        p = self.px_size.value() if hasattr(self, "px_size") else 0
        if p <= 0:
            return None
        b = self.binning.currentData() or 1
        ux, uy = p * b * self.sbin_h.currentData(), p * b * self.sbin_v.currentData()
        return (uy, ux) if self.rotation in (90, 270) else (ux, uy)

    @staticmethod
    def _fmt_um(v):
        if v >= 1000:
            return f"{v / 1000:g} mm"
        if v >= 1:
            return f"{v:g} µm"
        return f"{v * 1000:g} nm"

    def _pixel_size_changed(self):
        self._update_scalebar()
        self._update_profile()

    def _update_scalebar(self):
        """Scale bar at the bottom right: a round length of about a fifth of the visible width
        (horizontal pixel size)."""
        if not hasattr(self, "cb_scalebar"):
            return
        um = self._pixel_um()
        (x0, x1), _ = self.vb.viewRange()
        show = self.cb_scalebar.isChecked() and um is not None and x1 > x0
        if show:
            target = (x1 - x0) * um[0] * 0.2
            e = 10.0 ** np.floor(np.log10(target))
            nice = max(m * e for m in (1, 2, 5) if m * e <= target * (1 + 1e-9))
            key = (nice, um[0])
            if key != self._scalebar_key:
                self._scalebar_key = key
                self.scalebar.size = nice / um[0]
                self.scalebar.text.setText(self._fmt_um(nice))
            self.scalebar.updateBar()
        self.scalebar.setVisible(show)

    # ---------------------------------------------------------------- profile peak / FWHM
    @staticmethod
    def _peak_fwhm(xs, ys):
        """Peak of a profile: dict(x, y, half, left, right, fwhm) or None.
        The half level is midway between the smallest and the largest value; left / right are
        the positions (linear interpolation) where the profile crosses it on each side of the
        peak. fwhm is None when one side does not come down to the half level."""
        xs = np.asarray(xs, dtype=np.float64)
        ys = np.asarray(ys, dtype=np.float64)
        ok = np.isfinite(ys)
        if ok.sum() < 3:
            return None
        base = float(ys[ok].min())
        i = int(np.nanargmax(ys))
        top = float(ys[i])
        if top <= base:
            return None
        half = (top + base) / 2.0
        below = ~(ys >= half)                   # also True at NaN
        res = dict(x=float(xs[i]), y=top, half=half, left=None, right=None, fwhm=None)
        lo = np.flatnonzero(below[:i])
        hi = np.flatnonzero(below[i + 1:])
        if lo.size:
            a = int(lo[-1])
            if np.isfinite(ys[a]):
                res["left"] = float(xs[a] + (half - ys[a]) / (ys[a + 1] - ys[a]) * (xs[a + 1] - xs[a]))
        if hi.size:
            b = i + 1 + int(hi[0])
            if np.isfinite(ys[b]):
                res["right"] = float(xs[b] - (half - ys[b]) / (ys[b - 1] - ys[b]) * (xs[b] - xs[b - 1]))
        if res["left"] is not None and res["right"] is not None:
            res["fwhm"] = res["right"] - res["left"]
        return res

    def _prof_cursor_reset(self):
        self._prof_cur_reset = True
        self._prof_cursor_moved()

    def _prof_cursor_moved(self):
        if self._prof_cur_busy:
            return
        p = getattr(self, "_prof", None)
        if p:
            self._update_peak(*p)
        else:
            self._update_peak()

    def _prof_cursor_range(self, xs):
        """Show / place the two cursors for a profile with the positions xs (None: no profile).
        Returns (low, high), or None when the cursors are off."""
        on = self.prof_cur_cb.isChecked() and xs is not None and len(xs) >= 2
        self._prof_cur_busy = True
        try:
            for ln in self.prof_cursors:
                ln.setVisible(on)
            if not on:
                return None
            x0, x1 = float(xs[0]), float(xs[-1])
            a, b = self.prof_cursors
            va, vb = a.value(), b.value()
            away = max(va, vb) < x0 or min(va, vb) > x1     # the profile moved away from both
            a.setBounds([x0, x1])                  # also brings a cursor outside back in
            b.setBounds([x0, x1])
            if self._prof_cur_reset or away:
                self._prof_cur_reset = False
                a.setValue(x0 + 0.1 * (x1 - x0))
                b.setValue(x0 + 0.9 * (x1 - x0))
            for ln in self.prof_cursors:           # the label is not refreshed while hidden
                ln.label.valueChanged()
            return tuple(sorted((a.value(), b.value())))
        finally:
            self._prof_cur_busy = False

    def _update_peak(self, xs=None, ys=None, sel=None):
        if xs is not None:
            # another ROI or another direction has other positions: start from 10 % / 90 % again
            r = self.roiman.rois.get(sel)
            key = (sel, r.kind if r is not None else None,
                   None if r is None or r.kind == "line" else self.prof_mode.currentData())
            if key != getattr(self, "_prof_cur_key", None):
                self._prof_cur_key = key
                self._prof_cur_reset = True
        rng = self._prof_cursor_range(xs)
        cur = ""
        if rng is not None:
            cur = tr("  ｜ カーソル {0:.1f} ～ {1:.1f}（間隔 {2:.1f}）").format(rng[0], rng[1], rng[1] - rng[0])
            m = (np.asarray(xs) >= rng[0]) & (np.asarray(xs) <= rng[1])
            xs, ys = np.asarray(xs)[m], np.asarray(ys)[m]
        pk = self._peak_fwhm(xs, ys) if xs is not None else None
        if pk is None:
            self.prof_peak.setText(tr("ピーク: -") + cur)
            self.prof_fwhm.setData([], [])
            return
        t = tr("ピーク: 位置 {0:.1f}  値 {1:.1f}").format(pk["x"], pk["y"])
        if pk["fwhm"] is None:
            t += (tr("  半値幅 -（カーソルの間で半値に下がらない）") if rng is not None
                  else tr("  半値幅 -（端まで半値に下がらない）"))
            self.prof_fwhm.setData([], [])
        else:
            t += tr("  半値幅 {0:.2f} 画素").format(pk["fwhm"])
            um = self._pixel_um()
            r = self.roiman.rois.get(sel)
            if um is not None and r is not None:
                if r.kind == "line":
                    _, _, dx, dy = r.rect()
                    length = float(np.hypot(dx, dy))
                    k = float(np.hypot(dx * um[0], dy * um[1])) / length if length > 0 else um[0]
                else:
                    k = um[1] if self.prof_mode.currentData() == "vertical" else um[0]
                t += " = " + self._fmt_um(float("%.4g" % (pk["fwhm"] * k)))
            self.prof_fwhm.setData([pk["left"], pk["right"]], [pk["half"], pk["half"]])
        self.prof_peak.setText(t + cur)

    def _roi_line_width_changed(self, w):
        sel = self.roiman.selected
        self.roiman.set_line_width(sel if sel is not None else -1, w)

    def _overlay_factor(self):
        """Image pixels per screen pixel, rounded up (1 at 100 % and above)."""
        try:
            scale = self._screen_scale()
        except Exception:  # noqa: BLE001
            return 1
        if not np.isfinite(scale) or scale <= 0:
            return 1
        return int(min(max(np.ceil(1.0 / scale - 1e-6), 1), 64))

    def _overlay_zoom_changed(self):
        """Zoom or window size changed: draw the masks again if their reduction changes."""
        if getattr(self, "disp_img", None) is not None and self._overlay_factor() != self._overlay_f:
            self._draw_overlays()

    @staticmethod
    def _reduce_mask(mask, f):
        """f x f blocks of a mask joined with OR. The rows / columns left over at the far
        edges go into the last block, so the result covers (h // f * f) x (w // f * f)."""
        h, w = mask.shape
        h2, w2 = h // f, w // f
        m = mask[:h2 * f].reshape(h2, f, w).any(axis=1)
        if h2 * f < h:
            m[-1] |= mask[h2 * f:].any(axis=0)
        out = m[:, :w2 * f].reshape(h2, w2, f).any(axis=2)
        if w2 * f < w:
            out[:, -1] |= m[:, w2 * f:].any(axis=1)
        return out

    @classmethod
    def _set_overlay(cls, item, mask, lut, f=1):
        if mask is None or not mask.any():
            item.setVisible(False)
            return
        f = max(1, min(f, mask.shape[0], mask.shape[1]))
        if f > 1:
            mask = cls._reduce_mask(mask, f)
        item.setImage(mask.view(np.uint8), autoLevels=False, levels=(0, 1), lut=lut)
        item.setRect(QtCore.QRectF(0, 0, mask.shape[1] * f, mask.shape[0] * f))
        item.setVisible(True)

    def _above_display_limit(self, img):
        """Mask of the pixels larger than the upper display level (None: there are none)."""
        hi = max(self.hist.getLevels())
        if not np.issubdtype(img.dtype, np.integer):
            return img > hi
        info = np.iinfo(img.dtype)
        if hi >= info.max:
            return None
        if hi < info.min:
            return np.ones(img.shape, dtype=bool)
        return img > img.dtype.type(int(np.floor(hi)))     # integer comparison: no float copy

    # ------------------------------------------------------------ zoom / scroll
    def _screen_scale(self):
        """Device pixels per view unit (image pixel). 1.0 = 100 %."""
        (x0, x1), _ = self.vb.viewRange()
        dpr = self.gview.devicePixelRatioF() if hasattr(self.gview, "devicePixelRatioF") else 1.0
        return (self.vb.width() * dpr) / max(x1 - x0, 1e-9)

    def _update_zoom_label(self):
        if not hasattr(self, "zoom_box") or self.zoom_box.lineEdit().hasFocus():
            return
        z = self._screen_scale() * 100
        txt = f"{z:.0f}%" if z >= 10 else f"{z:.1f}%"
        self.zoom_box.blockSignals(True)
        self.zoom_box.setEditText(txt)
        self.zoom_box.blockSignals(False)

    def _zoom_entered(self):
        t = self.zoom_box.currentText().strip().rstrip("%").strip()
        try:
            z = float(t)
        except ValueError:
            self._update_zoom_label()
            return
        self.gview.setFocus()
        self._set_zoom(z)

    def _set_zoom(self, percent):
        """Zoom to `percent` (100 = 1 image pixel per screen dot) around the view centre."""
        if self.disp_img is None or not percent or percent <= 0:
            return
        percent = min(max(float(percent), 1.0), 6400.0)
        (x0, x1), (y0, y1) = self.vb.viewRange()
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        dpr = self.gview.devicePixelRatioF() if hasattr(self.gview, "devicePixelRatioF") else 1.0
        sx = self.vb.width() * dpr / (percent / 100.0)
        sy = self.vb.height() * dpr / (percent / 100.0)
        self._set_view(cx - sx / 2, cy - sy / 2, sx, sy)

    def _update_scrollbars(self):
        self._update_zoom_label()
        img = self.disp_img
        if img is None:
            return
        h, w = img.shape
        (x0, x1), (y0, y1) = self.vb.viewRange()
        for bar, start, span, size in ((self.hscroll, x0, x1 - x0, w), (self.vscroll, y0, y1 - y0, h)):
            bar.blockSignals(True)
            if span < size - 0.5:          # zoomed in: part of the image is outside the view
                bar.setEnabled(True)
                bar.setRange(0, int(np.ceil(size - span)))
                bar.setPageStep(max(1, int(span)))
                bar.setSingleStep(max(1, int(span / 20)))
                bar.setValue(int(round(min(max(start, 0), size - span))))
            else:
                bar.setEnabled(False)
                bar.setRange(0, 0)
            bar.blockSignals(False)

    def _set_view(self, x0, y0, sx, sy):
        """Show [x0, x0+sx] x [y0, y0+sy]; when zoomed in, keep the view inside the image."""
        if self.disp_img is not None:
            h, w = self.disp_img.shape
            if sx < w:
                x0 = min(max(x0, 0), w - sx)
            if sy < h:
                y0 = min(max(y0, 0), h - sy)
        self.vb.setRange(xRange=(x0, x0 + sx), yRange=(y0, y0 + sy), padding=0)

    def _hscrolled(self, v):
        (x0, x1), (y0, y1) = self.vb.viewRange()
        self._set_view(v, y0, x1 - x0, y1 - y0)

    def _vscrolled(self, v):
        (x0, x1), (y0, y1) = self.vb.viewRange()
        self._set_view(x0, v, x1 - x0, y1 - y0)

    def _zoom_fit(self):
        self.vb.autoRange(padding=0)

    def _zoom_1to1(self):
        self._set_zoom(100)

    def _value_top(self, img):
        """Largest meaningful value of the displayed image (for histogram range / 'Full')."""
        if img is None:
            return self.sat_level
        if img.dtype == np.uint16:
            f = self.sbin_h.currentData() * self.sbin_v.currentData()
            return min(65535, self.sat_level * f)
        return max(float(img.max()), 1.0)

    def _set_levels_quiet(self, levels):
        """Move the LUT handles without triggering a histogram recomputation."""
        self.hist.blockSignals(True)
        self.hist.setLevels(*levels)
        self.hist.blockSignals(False)
        self._hist_levels_changed()

    def _update_histogram(self):
        if self.img_item.image is not None:
            self.hist.imageChanged(autoLevel=False)

    def _update_stats(self):
        img = self.disp_img
        if img is None or not getattr(self, "_stats_dirty", False):
            return
        self._stats_dirty = False
        m = getattr(self, "_disp_sat", None)
        nsat = int(np.count_nonzero(m if m is not None else img >= self.sat_level))
        self.lbl_stats.setText(f"{img.min()} / {img.mean():.1f} / {img.max()}"
                               + (tr('  飽和 {0}').format(nsat) if nsat else ""))
        self._update_histogram()

    def api_set_display(self, rotation=None, flip_h=None, flip_v=None):
        if rotation is not None:
            self.rotation = int(rotation)
            self.rot_combo.blockSignals(True)
            self.rot_combo.setCurrentIndex(self.rot_combo.findData(self.rotation))
            self.rot_combo.blockSignals(False)
        if flip_h is not None:
            self.flip_h = bool(flip_h)
            self.cb_fh.blockSignals(True)
            self.cb_fh.setChecked(self.flip_h)
            self.cb_fh.blockSignals(False)
        if flip_v is not None:
            self.flip_v = bool(flip_v)
            self.cb_fv.blockSignals(True)
            self.cb_fv.setChecked(self.flip_v)
            self.cb_fv.blockSignals(False)
        self._refresh_processing()

    def api_get_display(self):
        return self.rotation, self.flip_h, self.flip_v

    def api_auto_lut(self):
        if self.disp_img is not None:
            lo, hi = np.percentile(self.disp_img[::4, ::4], (0.5, 99.5))
            self._set_levels(lo, hi)

    def current_image(self):
        return self.disp_img

    def _on_stats(self, fps, count):
        self._fps = fps
        self.lbl_fps.setText(f"{fps:.1f} fps  (#{count})")

    def _mouse_moved(self, pos):
        self._cursor_pos = pos
        self._update_cursor()

    def _update_cursor(self):
        pos = getattr(self, "_cursor_pos", None)
        img = self.disp_img
        if img is None or pos is None:
            return
        p = self.img_item.mapFromScene(pos)
        x, y = int(np.floor(p.x())), int(np.floor(p.y()))
        h, w = img.shape
        if 0 <= x < w and 0 <= y < h:
            t = tr('X={0:5d}  Y={1:5d}  強度={2:6d}').format(x, y, int(img[y, x]))
            self.lbl_info_cursor.setText(tr("カーソル: ") + t)
            self.lbl_cursor.setText(f"({x}, {y}) = {img[y, x]}")
        else:
            self.lbl_info_cursor.setText(tr("カーソル: 画像の外"))

    # ================================================================== ROI / profile
    def _roi_draw_mode(self, kind, on):
        if on:
            for k, b in self.roi_btns.items():
                if k != kind:
                    b.blockSignals(True)
                    b.setChecked(False)
                    b.blockSignals(False)
            self.vb.draw_kind = kind
            if kind == "point":
                self._msg(tr("画像上をクリックしてポイント ROI を置いてください"))
            else:
                self._msg(tr('画像上をドラッグして{0}ROIを描いてください').format(TYPE_LABEL[kind]))
        elif self.vb.draw_kind == kind:
            self.vb.draw_kind = None

    def _roi_drawn(self, kind, x, y, dx, dy):
        for b in self.roi_btns.values():
            b.blockSignals(True)
            b.setChecked(False)
            b.blockSignals(False)
        if self.roiman.add(kind, x, y, dx, dy) is None:
            self._msg(tr("ROIは10個までです"))
        elif not self.cb_show_roi.isChecked():
            self.cb_show_roi.setChecked(True)      # a ROI drawn by hand should be seen

    def api_show_rois(self, on=None):
        if on is not None:
            self.cb_show_roi.setChecked(bool(on))
        return self.cb_show_roi.isChecked()

    # ---------------------------------------------------------------- profile intensity axis
    def _prof_y_auto(self, on, keep_current=True):
        """Intensity axis of the profile: follow the data (on) or keep the range (off).
        Switching off keeps the range shown at that moment (keep_current); at start-up the
        stored limits are used instead."""
        vb = self.prof_plot.getViewBox()
        for sb in (self.prof_lo, self.prof_hi):
            sb.setEnabled(not on)
        if on:
            vb.enableAutoRange(axis=pg.ViewBox.YAxis, enable=True)
            return
        vb.enableAutoRange(axis=pg.ViewBox.YAxis, enable=False)
        if keep_current and self.prof_curve.yData is not None and len(self.prof_curve.yData):
            lo, hi = vb.viewRange()[1]
            for sb, v in ((self.prof_lo, lo), (self.prof_hi, hi)):
                sb.blockSignals(True)
                sb.setValue(round(v, 1))
                sb.blockSignals(False)
        self._prof_y_fixed()

    def _prof_y_fixed(self):
        if self.prof_auto.isChecked():
            return
        lo, hi = self.prof_lo.value(), self.prof_hi.value()
        if hi <= lo:
            hi = lo + 1
        self.prof_plot.getViewBox().setYRange(lo, hi, padding=0)

    def _prof_y_from_plot(self, manual=False):
        """Keep the check box and the limits in step with the plot: zooming or panning the
        intensity axis with the mouse fixes it; the plot's "A" button makes it automatic."""
        vb = self.prof_plot.getViewBox()
        auto_y = bool(vb.autoRangeEnabled()[1])
        if manual:
            auto_y = False
        if auto_y != self.prof_auto.isChecked():
            self.prof_auto.blockSignals(True)
            self.prof_auto.setChecked(auto_y)
            self.prof_auto.blockSignals(False)
            for sb in (self.prof_lo, self.prof_hi):
                sb.setEnabled(not auto_y)
            if not auto_y:
                vb.enableAutoRange(axis=pg.ViewBox.YAxis, enable=False)
        if not auto_y:
            lo, hi = vb.viewRange()[1]
            for sb, v in ((self.prof_lo, lo), (self.prof_hi, hi)):
                sb.blockSignals(True)
                sb.setValue(round(v, 1))
                sb.blockSignals(False)

    def _roi_delete_selected(self):
        if self.roiman.selected is not None:
            self.roiman.remove(self.roiman.selected)

    def _roi_table_clicked(self, row, col):
        item = self.roi_table.item(row, 0)
        if item is not None:
            self.roiman.select(int(item.text()))

    def _roi_changed(self):
        self._roi_table_dirty = True
        self._update_profile()
        self._update_roi_info()

    @staticmethod
    def _roi_coords(r):
        """Texts of X1, Y1, X2, Y2, width, height of an ROI.
        Rectangle / ellipse: X2, Y2 are the last pixels inside (X2 = X1 + width - 1).
        Line: start and end point; width / height are X2 - X1 and Y2 - Y1."""
        x, y, dx, dy = r.rect()
        if r.kind == "line":
            v = (x, y, x + dx, y + dy, dx, dy)
            return dict(zip(("x1", "y1", "x2", "y2", "w", "h"), (f"{a:.1f}" for a in v)))
        v = (x, y, x + dx - 1, y + dy - 1, dx, dy)
        return dict(zip(("x1", "y1", "x2", "y2", "w", "h"), (f"{round(a):d}" for a in v)))

    def _update_roi_edits(self, r, force=False):
        edits = getattr(self, "roi_edits", None)
        if not edits:
            return
        sel = self.roiman.selected
        self.roi_sel_label.setText(tr("選択中のROI: -") if r is None
                                   else tr("選択中のROI: {0}（{1}）").format(sel, TYPE_LABEL[r.kind]))
        if r is not None and r.kind == "line" and self.roi_line_w.value() != r.width:
            self.roi_line_w.blockSignals(True)
            self.roi_line_w.setValue(r.width)
            self.roi_line_w.blockSignals(False)
            self.roiman.line_width = r.width
        c = self._roi_coords(r) if r is not None else {}
        for key, le in edits.items():
            le.setEnabled(r is not None and not (r.kind == "point" and key in ("w", "h")))
            if not force and le.hasFocus() and le.isModified():
                continue                      # being typed: do not overwrite
            t = c.get(key, "")
            if le.text() != t:
                le.setText(t)

    def _roi_edit_entered(self, key):
        """Enter in one of the coordinate boxes: move / resize the selected ROI."""
        sel = self.roiman.selected
        r = self.roiman.rois.get(sel) if sel is not None else None
        if r is None:
            return
        try:
            v = float(self.roi_edits[key].text().strip())
            if not np.isfinite(v):
                raise ValueError
        except ValueError:
            self._msg(tr("数値を入力してください"))
            self._update_roi_edits(r, force=True)
            return
        x, y, dx, dy = r.rect()
        if r.kind == "line":
            x2, y2 = x + dx, y + dy
            if key == "x1":
                x = v
            elif key == "y1":
                y = v
            elif key == "x2":
                x2 = v
            elif key == "y2":
                y2 = v
            elif key == "w":
                x2 = x + v
            else:
                y2 = y + v
            self.roiman.set_geometry(sel, x, y, x2 - x, y2 - y)
        else:
            v = int(round(v))
            x, y, dx, dy = (int(round(a)) for a in (x, y, dx, dy))
            mn = 2 if r.kind == "ellipse" else 1
            x2, y2 = x + dx - 1, y + dy - 1
            if r.kind == "point":
                if key in ("x1", "x2"):
                    x = x2 = v
                elif key in ("y1", "y2"):
                    y = y2 = v
            elif key == "x1":
                x = v
            elif key == "y1":
                y = v
            elif key == "x2":
                x2 = v
            elif key == "y2":
                y2 = v
            elif key == "w":
                x2 = x + max(v, mn) - 1
            else:
                y2 = y + max(v, mn) - 1
            x, x2 = min(x, x2), max(x, x2)
            y, y2 = min(y, y2), max(y, y2)
            self.roiman.set_geometry(sel, x, y, max(x2 - x + 1, mn), max(y2 - y + 1, mn))
        self._update_roi_edits(self.roiman.rois.get(sel), force=True)
        self.roi_edits[key].selectAll()

    def _update_roi_info(self):
        sel = self.roiman.selected
        r = self.roiman.rois.get(sel) if sel is not None else None
        self._update_roi_edits(r)
        if r is None:
            self.lbl_info_roi.setText("ROI: -")
            return
        x, y, dx, dy = r.rect()
        c = self._roi_coords(r)
        if r.kind == "point":
            t = tr('ROI {0} ポイント  X={1}  Y={2}').format(sel, c["x1"], c["y1"])
            st = self.roiman.stats(self.disp_img, sel) if self.disp_img is not None else None
            self.lbl_info_roi.setText(t + (tr('  値={0:.0f}').format(st['mean']) if st else tr('  値=-（画像の外）')))
            return
        if r.kind == "line":
            length = float(np.hypot(dx, dy))
            ang = float(np.degrees(np.arctan2(-dy, dx)))
            t = (tr('ROI {0} ライン  X1={1}  Y1={2}  X2={3}  Y2={4}  幅={5}  高さ={6}  長さ={7:.1f}  角度={8:.1f}°').format(sel, c["x1"], c["y1"], c["x2"], c["y2"], c["w"], c["h"], length, ang))
        else:
            t = (tr('ROI {0} {1}  X1={2}  Y1={3}  X2={4}  Y2={5}  幅={6}  高さ={7}').format(sel, TYPE_LABEL[r.kind], c["x1"], c["y1"], c["x2"], c["y2"], c["w"], c["h"]))
        if self.disp_img is not None:
            st = self.roiman.stats(self.disp_img, sel)
            if st:
                t += tr('  平均={0:.1f}').format(st['mean'])
        self.lbl_info_roi.setText(t)

    def _update_roi_table(self):
        img = self.disp_img
        rois = sorted(self.roiman.rois.items())
        self.roi_table.setRowCount(len(rois))
        for row, (i, r) in enumerate(rois):
            st = self.roiman.stats(img, i) if img is not None else None
            c = self._roi_coords(r)
            vals = [str(i), TYPE_LABEL[r.kind]] + [c[k] for k in ("x1", "y1", "x2", "y2", "w", "h")]
            if st:
                vals += [f"{st['mean']:.2f}", f"{st['sd']:.2f}", f"{st['min']:.0f}",
                         f"{st['max']:.0f}", f"{st['sum']:.0f}", str(st["n"])]
            else:
                vals += ["-"] * 6
            for col, t in enumerate(vals):
                it = self.roi_table.item(row, col)
                if it is None:
                    it = QtWidgets.QTableWidgetItem()
                    self.roi_table.setItem(row, col, it)
                it.setText(t)
                if col == 0:
                    it.setForeground(QtGui.QColor(COLORS[i % len(COLORS)]))
            if i == self.roiman.selected:
                self.roi_table.selectRow(row)

    def _update_profile(self):
        sel = self.roiman.selected
        if self.disp_img is None or sel is None or sel not in self.roiman.rois:
            self.prof_curve.setData([], [])
            self._prof = None
            self._update_peak()
            return
        res = self.roiman.profile(self.disp_img, sel, self.prof_mode.currentData())
        if res is None:
            self.prof_curve.setData([], [])
            self._prof = None
            self._update_peak()
            if self.roiman.rois[sel].kind == "point":
                self.prof_plot.setTitle(tr("ROI {0}: ポイント（プロファイルなし）").format(sel),
                                        color=getattr(self, "_plot_ink", "#C8C8C8"))
            return
        xs, ys, label = res
        self._prof = (xs, ys, sel)
        self.prof_curve.setData(xs, np.nan_to_num(ys))
        self._update_peak(xs, ys, sel)
        col = QtGui.QColor(COLORS[sel % len(COLORS)])
        if getattr(self, "_prof_light", False):
            col = col.darker(170)            # ROI colours are bright; darken them on pale backgrounds
        self.prof_curve.setPen(pg.mkPen(col, width=1.5))
        self.prof_plot.setTitle(f"ROI {sel}: {label}", color=getattr(self, "_plot_ink", "#C8C8C8"))
        self.prof_plot.setLabel("bottom", tr("距離 [pixel]") if self.roiman.rois[sel].kind == "line"
                                else tr("座標 [pixel]"))

    def _save_profile(self):
        if not getattr(self, "_prof", None):
            self._msg(tr("プロファイルがありません（ROIを選択してください）"))
            return
        path, _ = QtWidgets.QFileDialog.getSaveFileName(
            self, tr("プロファイル保存"), self.folder.text(),
            "HiPic profile (*.prf);;CSV (*.csv)")
        if not path:
            return
        xs, ys, sel = self._prof
        r = self.roiman.rois.get(sel)
        if path.lower().endswith(".csv"):
            np.savetxt(path, np.column_stack([xs, ys]), delimiter=",", header="x,value",
                       comments="")
        else:
            ptype = 1 if r.kind == "line" else (2 if self.prof_mode.currentData() == "horizontal" else 3)
            write_hipic_profile(path, xs, ys, r.rect(), ptype)
        self._msg(tr('プロファイルを保存しました: {0}').format(path))

    # ================================================================== saving
    def _browse(self):
        d = QtWidgets.QFileDialog.getExistingDirectory(self, tr("保存フォルダ"), self.folder.text())
        if d:
            self.folder.setText(d)

    def api_get_format(self):
        return self.fmt.currentData()

    def api_set_format(self, f):
        self.fmt.setCurrentIndex(self.fmt.findData(f))

    def _his_write_options(self):
        return write_options(self.folder.text(), self.s.get("his_write_mode", "auto"),
                             self.s.get("his_io_threads", 16), float(self.s.get("his_block_mb", 32)))

    def _format_changed(self):
        """Each storage target keeps its own name pattern (RAM uses the TIFF one)."""
        kind = pattern_kind(self.fmt.currentData())
        if kind != self._pattern_kind_shown:
            self._patterns[self._pattern_kind_shown] = self.pattern.text()
            self._pattern_kind_shown = kind
            self.pattern.blockSignals(True)
            self.pattern.setText(self._patterns[kind])
            self.pattern.blockSignals(False)
        self._update_preview()

    def _pattern_for(self, kind):
        return self.pattern.text() if kind == self._pattern_kind_shown else self._patterns[kind]

    def _tiff_name(self, num):
        return make_filename(self._pattern_for("TIFF"), self.prefix.text(), num)

    def _img_name(self, num):
        return with_ext(make_filename(self._pattern_for("IMG"), self.prefix.text(), num), ".img")

    def _seq_name(self, kind, num):
        """File name of frame `num` for a file-per-frame target (TIFF or IMG)."""
        return self._img_name(num) if kind == "IMG" else self._tiff_name(num)

    def _his_name(self, num=None):
        base = make_filename(self._pattern_for("HIS"), self.prefix.text(),
                             self.start_num.value() if num is None else num)
        return with_ext(base, ".his")

    def _name_problem(self):
        """Text explaining why the current names cannot be used, or None."""
        fmt = self.fmt.currentData()
        kind = pattern_kind(fmt)
        try:
            name = self._his_name() if kind == "HIS" else self._seq_name(kind, self.start_num.value())
        except (KeyError, ValueError, IndexError) as e:
            return tr('命名規則エラー: {0}').format(e)
        if fmt in ("TIFF", "IMG") and "{num" not in self.pattern.text():
            return tr("命名規則に {num} がありません（全部同じ名前になります）。「既定」で戻せます")
        if os.path.splitext(name)[0] == "" or name.lower() in IMAGE_EXTS:
            return tr("ファイル名が拡張子だけになります。接頭辞か命名規則を入れてください")
        return None

    def api_first_filename(self):
        if self.api_get_format() == "HIS":
            name = self._his_name()
        else:
            name = self._seq_name(pattern_kind(self.api_get_format()), self.start_num.value())
        return os.path.join(self.folder.text(), name)

    def api_set_first_filename(self, path):
        """Set folder / prefix / start number / digits from a file name like C:\\d\\test001.tif."""
        folder, name = os.path.split(path)
        stem, ext = os.path.splitext(name)
        m = re.match(r"^(.*?)(\d+)$", stem)
        if m:
            prefix, digits = m.group(1), m.group(2)
            start, nd = int(digits), len(digits)
        else:
            prefix, start, nd = stem, self.start_num.value(), 3
        ext = ext.lower() or SEQ_EXT[pattern_kind(self.api_get_format())]
        if ext == ".his":
            self.api_set_format("HIS")
        elif ext == ".img":
            self.api_set_format("IMG")
        elif ext in (".tif", ".tiff"):
            self.api_set_format("TIFF")
        if folder:
            self.folder.setText(folder)
        self.prefix.setText(prefix)
        self.start_num.setValue(start)
        if ext == ".his":
            # the HIS file gets exactly the given name
            self.pattern.setText("{prefix}" + (f"{{num:0{nd}d}}" if m else "") + ".his")
        else:
            self.pattern.setText(f"{{prefix}}{{num:0{nd}d}}" + ext)

    def _update_preview(self):
        problem = self._name_problem() if self.fmt.currentData() != "RAM" else None
        self.name_preview.setStyleSheet("color: #C62828" if problem else "color: gray")
        if problem:
            self.name_preview.setText(problem)
            return
        try:
            if self.fmt.currentData() == "RAM":
                n = self.nframes.value()
                hh, ww = self.cam.image_shape()
                gb = RamSequence.bytes_needed(max(n, 1), (hh, ww)) / 1024**3
                avail = available_memory_bytes()
                txt = (tr('最新 {0} 枚を保持（停止まで）').format(n) if self.ram_wrap.isChecked() else tr('{0} 枚').format(n)) + \
                    f" ≈ {gb:.2f} GB"
                if avail:
                    txt += tr('（空きメモリ {0:.1f} GB）').format(avail / 1024**3)
                if n == 0:
                    txt = tr("RAM では枚数を 1 以上にしてください")
                self.name_preview.setText(txt)
            elif self.fmt.currentData() == "HIS":
                n = self.nframes.value()
                self.name_preview.setText(tr('{0}（{1} 枚を1ファイルに）').format(self._his_name(), n if n else tr('停止まで')))
            else:
                kind = pattern_kind(self.fmt.currentData())
                a = self._seq_name(kind, self.start_num.value())
                if self.nframes.value():
                    b = self._seq_name(kind, self.start_num.value() + self.nframes.value() - 1)
                    self.name_preview.setText(f"{a} … {b}")
                else:
                    self.name_preview.setText(tr('{0} …（停止まで）').format(a))
        except (KeyError, ValueError, IndexError) as e:
            self.name_preview.setText(tr('命名規則エラー: {0}').format(e))

    def _record_clicked(self):
        if self.is_recording():
            self.api_seq_stop()
            return
        err = self._record(self.nframes.value(), interactive=True)
        if err:
            self._msg(err, error=True)

    def api_seq_start(self):
        return self._record(self.nframes.value(), interactive=False)

    def api_seq_stop(self):
        if self.writer is not None and self.acq is not None:
            self.acq.cancel_recording()

    def api_seq_activity(self):
        w = self.writer
        if w is None:
            return ""
        if w.kind == "AI":
            return "Analog Integration"
        if getattr(w, "saving_ram", False):
            return "Save Sequence"
        if w.kind == "RAM":
            return "Sequence Acquisition"
        return "Live Streaming"

    def api_async_status(self):
        """(pending, preparing, active, command) as HiPic's AsyncCommandStatus reports them.
        preparing: the command was accepted but the camera capture has not started yet, so an
        external trigger sent now would be missed."""
        w = self.writer
        saving = w is not None and getattr(w, "saving_ram", False)
        if saving:
            command = "SeqSave"
        elif w is not None:
            command = "AcqStart" if w.kind == "AI" else "SeqStart"
        elif self.is_live():
            command = "AcqStart"
        else:
            return False, False, False, ""
        preparing = not saving and self.is_live() and not self.acq.started
        return True, preparing, not preparing, command

    def api_seq_count(self):
        return self.writer.written if self.writer is not None else self._last_seq_count

    def _roi_crop(self, shape):
        """Crop rectangle (x, y, w, h) of the selected rectangle / ellipse ROI inside an image of
        `shape`, or raises ValueError."""
        r = self.roiman.rois.get(self.roiman.selected)
        if r is None or r.kind in ("line", "point"):
            raise ValueError(tr("「ROIの範囲だけ保存」には矩形か楕円のROIを選択してください"))
        x, y, dx, dy = r.rect()
        h, w = shape
        x0, y0 = max(0, int(np.floor(min(x, x + dx)))), max(0, int(np.floor(min(y, y + dy))))
        x1, y1 = min(w, int(np.ceil(max(x, x + dx)))), min(h, int(np.ceil(max(y, y + dy))))
        if x1 <= x0 or y1 <= y0:
            raise ValueError(tr("ROIが画像の外にあります"))
        return x0, y0, x1 - x0, y1 - y0

    def _save_processor(self, proc, raw_shape):
        """proc with the ROI crop added when 'save ROI only' is on."""
        if self.roi_only.isChecked():
            return proc.with_crop(self._roi_crop(proc.out_shape(raw_shape)))
        return proc

    def _meta(self, proc=None, props=True):
        """Conditions of an image / recording. props: add the camera's full property list."""
        hh, ww = self.cam.image_shape()
        proc = proc or self._processor()
        oh, ow = proc.out_shape((hh, ww))
        m = dict(camera=self.cam.model, serial=self.cam.serial,
                    exposure_s=self.cam.get_exposure(), binning=self.cam.get_binning(),
                    subarray=list(self.cam.get_subarray()) if self.sub_on.isChecked() else None,
                    trigger=self.trigger.currentData(),
                    trigger_positive=self.trig_pol.currentData(),
                    gain=self.cam.get_gain(), width=ow, height=oh,
                    orientation_note="saved as displayed: software binning (sum), rotated "
                                     "clockwise, flipped, then cropped to the ROI if roi_crop is set")
        m.update(proc.meta())
        # sequences are stored as raw data; only "Save current image" stores the subtracted image
        m["background"] = dict(self.background_info(), applied_to_saved_data=False)
        if props:
            try:
                m["camera_properties"] = camparams.compact(self.cam.list_properties())
            except Exception:  # noqa: BLE001  (never stop a recording because of this list)
                pass
        return m

    def _record(self, n, interactive=True):
        """Start a sequence. Returns error text or None."""
        if self.writer is not None:
            return tr("前回の書き出しが終わっていません")
        if self.fmt.currentData() != "RAM":
            problem = self._name_problem()
            if problem and not (n == 1 and "{num" in problem):
                return problem
        hh, ww = self.cam.image_shape()
        proc = self._processor()
        if self.fmt.currentData() == "RAM":
            return self._record_ram(n, (hh, ww), self._meta(proc), interactive, proc)
        try:
            proc = self._save_processor(proc, (hh, ww))
        except ValueError as e:
            return str(e)
        budget = buffer_budget_bytes(self.buf_pct.value())
        if budget is None:
            budget = 2 * 1024**3
        kw = dict(meta=self._meta(proc), mem_budget_bytes=budget,
                  frame_bytes=hh * ww * 2, processor=proc)
        if self.fmt.currentData() == "HIS":
            w = HisSequenceWriter(self.folder.text(), self._his_name(), n,
                                  bits=self.cam.bits_per_channel(),
                                  workers=int(self.s["writer_threads"]),     # binning etc. in parallel
                                  **self._his_write_options(), **kw)
        else:
            if n == 0:
                n_names = 1
            else:
                n_names = n
            if self.fmt.currentData() == "IMG":
                w = ImgSequenceWriter(self.folder.text(), self.prefix.text(), self.start_num.value(),
                                      self.pattern.text(), n_names, bits=self.cam.bits_per_channel(),
                                      workers=int(self.s["writer_threads"]), **kw)
            else:
                w = TiffSequenceWriter(self.folder.text(), self.prefix.text(), self.start_num.value(),
                                       self.pattern.text(), n_names,
                                       workers=int(self.s["writer_threads"]), **kw)
            w.nframes = n
        exist = w.existing_files()
        if exist:
            if not interactive:
                return f"file exists: {exist[0]}"
            r = QtWidgets.QMessageBox.question(
                self, tr("上書き確認"),
                tr('{0} 個のファイルが既にあります（{1} など）。上書きしますか？').format(len(exist), exist[0]))
            if r != QtWidgets.QMessageBox.StandardButton.Yes:
                return None
        try:
            fps = getattr(self, "_fps", 0.0) or 30.0
            w.start(shape=(hh, ww), prefill=self.buf_prefill.isChecked(), ahead=int(fps * 2))   # ~2 s ahead
        except OSError as e:
            return tr('保存先を開けません: {0}').format(e)
        if not self.is_live():
            self._start_live()
        self.writer = w
        self._rec_lost = 0
        self._acq_done_flag = False
        self._progress(0, n, tr("取得"))
        self.btn_rec.setText(tr("中止"))
        self.acq.stop_after_record = self.stop_after.isChecked()
        self.acq.start_recording(w, n)
        self._msg(tr('撮影開始: {0} 枚 → {1}').format(n if n else tr('停止まで'), w.first_file))
        return None

    # ------------------------------------------------------------ RAM sequence
    def _record_ram(self, n, shape, meta, interactive, processor=None):
        """RAM keeps raw frames (one copy, straight from the camera buffer); the processor
        (binning, orientation) is applied when frames are shown or saved."""
        if n <= 0:
            return tr("RAM では枚数を 1 以上にしてください")
        if self.ram_seq is not None and not self.ram_saved:
            if not interactive:
                return "unsaved RAM sequence exists (SeqSave or SeqDelete first)"
            r = QtWidgets.QMessageBox.question(
                self, tr("RAM の画像"), tr("保存していない RAM の画像があります。破棄して撮影しますか？"))
            if r != QtWidgets.QMessageBox.StandardButton.Yes:
                return None
        self.api_ram_discard()
        need = RamSequence.bytes_needed(n, shape)
        avail = available_memory_bytes()
        if avail is not None and need + 1024**3 > avail:
            return (tr('メモリが足りません: 必要 {0:.2f} GB、空き {1:.2f} GB（1 GB は残します）').format(need / 1024**3, avail / 1024**3))
        try:
            seq = RamSequence(n, shape, meta=meta, wrap=self.ram_wrap.isChecked(),
                              processor=processor)
        except MemoryError:
            return tr('メモリを確保できません（{0:.2f} GB）').format(need / 1024**3)
        if not self.is_live():
            self._start_live()
        self.writer = seq
        self._rec_lost = 0
        self._acq_done_flag = False
        self._progress(0, 0 if seq.wrap else n, tr("取得"))
        self.btn_rec.setText(tr("中止") if not seq.wrap else tr("停止"))
        self.acq.stop_after_record = self.stop_after.isChecked()
        self.acq.start_recording(seq, seq.nframes)
        self._update_ram_ui()
        self._msg(tr('RAM へ取り込み開始: {0}').format(tr('最新 ') + str(n) + tr(' 枚を保持') if seq.wrap else str(n) + tr(' 枚')))
        return None

    def _update_ram_ui(self):
        seq = self.ram_seq
        has = seq is not None and len(seq) > 0
        for b in (self.btn_ram_tif, self.btn_ram_img, self.btn_ram_his, self.btn_ram_del, self.ram_slider,
                  self.ram_index):
            b.setEnabled(has and self.writer is None)
        if has:
            n = len(seq)
            self.ram_slider.setRange(0, n - 1)
            self.ram_index.setRange(0, n - 1)
            gb = seq.frames.nbytes / 1024**3
            self.lbl_ram.setText(tr('{0} 枚（{1:.2f} GB）').format(n, gb) + ("" if self.ram_saved else tr("　未保存")))
        else:
            self.ram_slider.setRange(0, 0)
            self.ram_index.setRange(0, 0)
            self.lbl_ram.setText(tr("なし"))

    def _ram_show(self, i):
        seq = self.ram_seq
        if seq is None or not 0 <= i < len(seq) or self.writer is not None and self.writer is seq:
            return
        if self.is_live() and not self.is_recording():
            self._stop_live()
        self._viewing_ram = True
        self._viewing_ai = False
        raw = seq.frames[i]
        p = seq.processor
        if p is not None:
            self._show(p(raw), keep_levels=True, sat_mask=p.mask(raw >= self.sat_level))
        else:
            self._show(raw, keep_levels=True)
        self.lbl_fps.setText(f"RAM #{i}  t={seq.ts[i] - seq.ts[0]:.4f} s")

    def api_ram_count(self):
        return len(self.ram_seq) if self.ram_seq is not None else 0

    def api_ram_show(self, i):
        self.ram_slider.setValue(int(i))

    def api_ram_discard(self, ask=False):
        if self.ram_seq is None:
            return
        if ask and not self.ram_saved:
            r = QtWidgets.QMessageBox.question(self, tr("RAM の画像"), tr("保存していません。破棄しますか？"))
            if r != QtWidgets.QMessageBox.StandardButton.Yes:
                return
        self.ram_seq = None
        self.ram_saved = True
        self._update_ram_ui()

    def _ram_save_clicked(self, fmt):
        err = self.api_ram_save(fmt, None, overwrite=False, interactive=True)
        if err:
            self._msg(err, error=True)

    def api_ram_save(self, fmt, path=None, overwrite=False, interactive=False):
        """Save the RAM sequence as TIFF sequence, IMG sequence or HIS. path: first file name (optional,
        e.g. C:\\data\\run001.tif) — otherwise the save-tab settings are used."""
        seq = self.ram_seq
        if seq is None or len(seq) == 0:
            return tr("RAM に画像がありません")
        if self.writer is not None:
            return tr("撮影中・保存中です")
        cur_fmt = self.fmt.currentData()
        if path:
            self.api_set_first_filename(path)
        self.api_set_format(cur_fmt)            # keep RAM selected as recording target
        proc = seq.processor or FrameProcessor()
        try:
            proc = self._save_processor(proc, seq.frames.shape[1:])
        except ValueError as e:
            return str(e)
        meta = dict(seq.meta, source="RAM", ram_wrap=seq.wrap)
        meta.update(proc.meta())
        oh, ow = proc.out_shape(seq.frames.shape[1:])
        meta.update(width=ow, height=oh)
        kw = dict(meta=meta, mem_budget_bytes=1 << 40, frame_bytes=1, processor=proc)
        try:
            first = self._his_name() if fmt == "HIS" else self._seq_name(fmt, self.start_num.value())
        except (KeyError, ValueError, IndexError) as e:
            return tr('命名規則エラー: {0}').format(e)
        if first.lower() in IMAGE_EXTS:
            return tr("ファイル名が拡張子だけになります。接頭辞か命名規則を入れてください")
        if fmt == "HIS":
            w = HisSequenceWriter(self.folder.text(), self._his_name(), len(seq),
                                  bits=self.cam.bits_per_channel(),
                                  workers=int(self.s["writer_threads"]),     # binning etc. in parallel
                                  **self._his_write_options(), **kw)
        elif fmt == "IMG":
            w = ImgSequenceWriter(self.folder.text(), self.prefix.text(), self.start_num.value(),
                                  self._pattern_for("IMG"), len(seq), bits=self.cam.bits_per_channel(),
                                  workers=int(self.s["writer_threads"]), **kw)
        else:
            w = TiffSequenceWriter(self.folder.text(), self.prefix.text(), self.start_num.value(),
                                   self._pattern_for("TIFF"), len(seq),
                                   workers=int(self.s["writer_threads"]), **kw)
        exist = w.existing_files()
        if exist:
            if not interactive and not overwrite:
                return f"file exists: {exist[0]}"
            if interactive:
                r = QtWidgets.QMessageBox.question(
                    self, tr("上書き確認"),
                    tr('{0} 個のファイルが既にあります（{1} など）。上書きしますか？').format(len(exist), exist[0]))
                if r != QtWidgets.QMessageBox.StandardButton.Yes:
                    return None
        try:
            w.start()
        except OSError as e:
            return tr('保存先を開けません: {0}').format(e)
        w.saving_ram = True
        self.writer = w
        self._rec_lost = 0
        self._progress(0, len(seq), tr("保存中"))
        self.btn_rec.setEnabled(False)
        self._update_ram_ui()
        self._feeder = threading.Thread(target=seq.save_to, args=(w,), daemon=True)
        self._feeder.start()
        self._msg(tr('RAM の {0} 枚を保存中 → {1}').format(len(seq), w.first_file or self._his_name()))
        return None

    def _progress(self, done, total, label):
        """Progress bar as a frame count: '<label> done / total' (no percentage)."""
        bar = self.rec_progress
        if total and total > 0:
            bar.setRange(0, total)
            bar.setValue(min(done, total))
            bar.setFormat(f"{label} {done} / {total}")
        else:
            bar.setRange(0, 1)
            bar.setValue(0)
            bar.setFormat(f"{label} {done}")

    # ------------------------------------------------------------ analog integration
    def _ai_clicked(self):
        w = self.writer
        if w is not None and w.kind == "AI":
            self.api_ai_stop()
            return
        err = self.api_integrate()
        if err:
            self._msg(err, error=True)

    def api_integrate(self):
        """Start an analog integration (HiPic AcqStart(AI)). Returns error text or None."""
        if self.writer is not None:
            return tr("撮影中・保存中です")
        hh, ww = self.cam.image_shape()
        shape = (hh, ww)
        base = None
        prev = getattr(self, "_ai_state", None)
        if not self.ai_clear.isChecked() and prev is not None and prev[0].shape == shape:
            base = prev
        sink = IntegratorSink(self.ai_n.value(), shape, processor=self._processor(),
                              bits32=self.ai_32.isChecked(), mean=self.ai_mean.isChecked(),
                              base=base, sat_level=self.sat_level)
        if not self.is_live():
            self._start_live()
        self.writer = sink
        self._rec_lost = 0
        self.acq.stop_after_record = True
        self.acq.start_recording(sink, sink.nframes)
        self.btn_ai.setText(tr("積算中 {0} / {1}").format(0, sink.nframes))
        self._msg(tr("積算開始: {0} 枚").format(sink.nframes))
        return None

    def api_ai_stop(self):
        if self.writer is not None and self.writer.kind == "AI" and self.acq is not None:
            self.acq.cancel_recording()

    def _ai_finished(self, sink):
        self.writer = None
        self._ai_state = sink.state()
        img = sink.result()               # binning / orientation applied to the sum
        self.raw_img = None
        self._viewing_ram = False
        self._viewing_ai = True
        self._levels_set = False
        # background: once for an average, once per frame for a sum (clipped at 0 on the sum)
        self._show(img, sat_mask=sink.sat_result(), bg_count=1 if sink.mean else sink.total_count)
        self.btn_ai.setText(tr("積算"))
        n = sink.total_count
        kind = tr("平均") if sink.mean else (tr("32ビット") if sink.bits32 else tr("16ビット"))
        self._msg(tr("積算完了: {0} 枚（{1}）").format(n, kind)
                  + (tr("（取りこぼし {0}）").format(self._rec_lost) if self._rec_lost else ""))

    def _on_rec_progress(self, queued, lost):
        w = self.writer
        if w is not None and w.kind == "AI":
            self.btn_ai.setText(tr("積算中 {0} / {1}").format(queued, w.nframes))
            return
        if w is None or getattr(w, "saving_ram", False):
            return
        self._rec_queued = queued
        total = w.capacity if w.kind == "RAM" and not w.wrap else w.nframes
        txt = tr("取得")
        if lost:
            txt = tr("取得（取りこぼし {0}）").format(lost)
        self._progress(queued, total, txt)

    def _on_rec_done(self, queued, lost):
        self._rec_lost = lost
        self._rec_queued = queued
        self._acq_done_flag = True
        self._msg(tr('取り込み完了: {0} 枚').format(queued) + (tr('（取りこぼし {0}）').format(lost) if lost else "")
                  + tr(" — 書き出し中…"))

    def _save_current_dialog(self):
        if self.disp_img is None:
            self._msg(tr("画像がありません"))
            return
        path, _ = QtWidgets.QFileDialog.getSaveFileName(
            self, tr("現在の画像を保存"), self.folder.text(),
            "TIFF (*.tif);;HiPic ITEX image (*.img)")
        if path:
            err = self.api_save_image(path, "img" if path.lower().endswith(".img") else "tif", True)
            self._msg(err or tr('保存しました: {0}').format(path), error=bool(err))

    def api_save_image(self, path, kind, overwrite):
        """Save the image as displayed (rotation / flip applied). kind: tif/tiff/data2tiff/img."""
        img = self.disp_img
        if img is None:
            return "no image"
        meta = self._meta()
        if self._bg_state == "on":          # the displayed image is background subtracted
            meta["backsub"] = True
            meta["background"]["applied_to_saved_data"] = True
        if self.roi_only.isChecked():
            try:
                x, y, w, h = self._roi_crop(img.shape)
            except ValueError as e:
                return str(e)
            img = np.ascontiguousarray(img[y:y + h, x:x + w])
            meta.update(roi_crop=[x, y, w, h], width=w, height=h)
        if os.path.exists(path) and not overwrite:
            return f"file exists: {path}"
        try:
            if kind in ("img",):
                write_img(path, img, meta, self.cam.bits_per_channel())
            elif kind in ("tif", "tiff", "data2tiff", "data2tif"):
                tifffile.imwrite(path, img, photometric="minisblack")
            else:
                return f"image type {kind} not supported"
        except OSError as e:
            return str(e)
        return None

    # ================================================================== remote API
    def api_live_start(self):
        self._start_live()

    def api_live_stop(self):
        self._stop_live()

    def api_acquire_single(self):
        if self.is_recording():
            return
        self._stop_live()
        self._start_live(single=True)

    def api_set_exposure(self, sec):
        try:
            self._set_exp_display(self.cam.set_exposure(sec))
        except Exception:  # noqa: BLE001
            if self.is_live() and not self.is_recording():
                self._stop_live()
                self._set_exp_display(self.cam.set_exposure(sec))
                self._start_live()
            else:
                raise

    def api_set_soft_binning(self, bh, bv):
        self.sbin_h.setCurrentIndex(self.sbin_h.findData(bh))
        self.sbin_v.setCurrentIndex(self.sbin_v.findData(bv))

    def api_set_gain(self, g):
        self.gain.setValue(g)

    def api_get_trigger(self):
        return self.trigger.currentData(), self.trig_pol.currentData()

    def api_set_trigger(self, mode=None, positive=None):
        if mode is not None:
            self.trigger.setCurrentIndex(self.trigger.findData(mode))
        if positive is not None:
            self.trig_pol.setCurrentIndex(0 if positive else 1)
        err = self._apply_camera_settings()
        if err:
            raise RuntimeError(err)

    def api_set_dcam_prop(self, pid, value):
        """Write a DCAM property by id (remote). Many properties cannot be written while the
        camera captures: if the camera refuses during live, live is stopped for the write."""
        if self.is_recording():
            raise RuntimeError("sequence running")
        try:
            return self.cam.setprop(pid, value)
        except Exception:  # noqa: BLE001
            if not self.is_live():
                raise
        self._stop_live()
        try:
            return self.cam.setprop(pid, value)
        finally:
            self._start_live()

    def api_set_binning(self, b):
        self.binning.setCurrentIndex(self.binning.findData(b))
        err = self._apply_camera_settings()
        if err:
            raise RuntimeError(err)

    def _sub_toggled(self, on):
        """Subarray on / off takes effect at once (live restarts if running)."""
        err = self._apply_camera_settings()
        if err:
            self.sub_on.blockSignals(True)
            self.sub_on.setChecked(not on)
            self.sub_on.blockSignals(False)
            self._update_apply_button()
            reason = tr("撮影中は変更できません") if err == "sequence running" else err
            self._msg(tr("サブアレイを切り替えられません: {0}").format(reason), error=True)
        else:
            self._msg(tr("サブアレイ: オン") if on else tr("サブアレイ: オフ"))

    def api_get_subarray(self):
        return self.sub_on.isChecked(), [sb.value() for sb in self.sub]

    def api_set_subarray(self, on, sub):
        self.sub_on.blockSignals(True)
        self.sub_on.setChecked(on)
        self.sub_on.blockSignals(False)
        for sb, v in zip(self.sub, sub):
            sb.setValue(int(v))
        err = self._apply_camera_settings()
        if err:
            raise RuntimeError(err)

    def _remote_toggle(self, on):
        if on:
            try:
                net = self.remote_scope.currentData() == "network"
                allowed = self.remote_allowed.text().split(",") if net else []
                self.remote = RemoteServer(self.cmd_port.value(), self.data_port.value(),
                                           host="0.0.0.0" if net else "127.0.0.1",
                                           allowed=allowed)
                self.remote.request.connect(self._remote_request)
                self.remote.clientsChanged.connect(
                    lambda a, b: self.lbl_clients.setText(tr('待受中  コマンド {0} / データ {1}').format(a, b)))
                self.remote.logged.connect(self._remote_logged)
                self.remote.comm_log = self.comm_log
                self.remote.logFailed.connect(self._remote_log_failed)
                self.remote.start()
                self.lbl_clients.setText(tr("待受中  コマンド 0 / データ 0"))
                for x in (self.cmd_port, self.data_port, self.remote_scope, self.remote_allowed):
                    x.setEnabled(False)
            except OSError as e:
                self.remote = None
                self._msg(tr('通信サーバを開始できません: {0}').format(e), error=True)
                self.remote_on.blockSignals(True)
                self.remote_on.setChecked(False)
                self.remote_on.blockSignals(False)
        else:
            if self.remote is not None:
                self.remote.stop()
                self.remote = None
            self.lbl_clients.setText(tr("停止中"))
            for x in (self.cmd_port, self.data_port, self.remote_scope):
                x.setEnabled(True)
            self.remote_allowed.setEnabled(self.remote_scope.currentData() == "network")

    def _remote_request(self, req):
        try:
            req.result = self.remote_cmds.execute(req.text)
        finally:
            req.event.set()

    def _remote_logged(self, text):
        self.remote_log.appendPlainText(time.strftime("%H:%M:%S ") + text)

    def _remote_log_failed(self, err):
        """Writing the communication log file failed; the log has switched itself off."""
        self._remote_log_sync()
        self._msg(tr('通信ログのファイルに書けません: {0}').format(err), error=True)

    def _remote_log_sync(self):
        self.remote_log_cb.blockSignals(True)
        self.remote_log_cb.setChecked(self.comm_log.enabled)
        self.remote_log_cb.blockSignals(False)

    def _remote_log_toggled(self, on):
        err = self.api_set_remote_log(on, "GUI")
        if err:
            self._msg(tr('通信ログのファイルに書けません: {0}').format(err), error=True)

    def api_set_remote_log(self, on, source=""):
        """Communication log file on / off.  Returns None or the error text."""
        log = self.comm_log
        note = f" ({source})" if source else ""
        err = None
        if on and not log.enabled:
            err = log.start("log on" + note)
            if not err:
                self._remote_logged(f"log file: {log.path()}")
        elif not on and log.enabled:
            log.stop("log off" + note)
            self._remote_logged("log file: off")
        self._remote_log_sync()
        return err

    # ================================================================== timer
    def _update_buffer_info(self):
        """Buffer line in the Save tab: estimate when idle, usage while writing."""
        if not hasattr(self, "lbl_buf"):
            return
        hh, ww = self.cam.image_shape()
        fb = hh * ww * 2
        w = self.writer
        if w is not None and hasattr(w, "buffer_frames") and not getattr(w, "saving_ram", False) and w.kind in ("TIFF", "IMG", "HIS"):
            waiting, cap, ready = w.buffer_frames
            cap = max(cap, 1)
            frac = waiting / cap
            txt = tr("待ち {0} / {1} 枚（{2:.1f} / {3:.1f} GB）  最大 {4} 枚").format(
                waiting, cap, waiting * fb / 1024**3, cap * fb / 1024**3, w.peak)
            txt += tr("  確保済み {0:.1f} GB").format(ready * fb / 1024**3)
            color = "#C62828" if frac > 0.9 else ("#E65100" if frac > 0.5 else "")
            self.lbl_buf.setStyleSheet(f"color: {color}; font-weight: bold;" if color else "")
            self.lbl_buf.setText(txt)
            return
        self.lbl_buf.setStyleSheet("")
        avail = available_memory_bytes()
        budget = buffer_budget_bytes(self.buf_pct.value(), avail)
        if budget is None:
            self.lbl_buf.setText(tr("空きメモリを調べられません（2 GB を使います）"))
            return
        n = int(budget // fb)
        fps = getattr(self, "_fps", 0.0) or 0.0
        txt = tr("空き {0:.1f} GB → {1:.1f} GB（{2} 枚）").format(avail / 1024**3, budget / 1024**3, n)
        if fps > 0:
            txt += tr("、書き込みが止まっても約 {0:.1f} 秒もちます").format(n / fps)
        self.lbl_buf.setText(txt)

    def _poll(self):
        if getattr(self, "_closing", False):
            return
        self._update_stats()
        now = time.time()
        if now - self._buf_info_t > (0.25 if self.writer is not None else 2.0):
            self._buf_info_t = now
            self._update_buffer_info()
        w = self.writer
        if w is not None:
            if getattr(w, "saving_ram", False):
                self._progress(w.written, w.nframes, tr("保存中"))
            elif w.kind != "RAM" and getattr(self, "_acq_done_flag", False):
                # acquisition finished, files still being written
                self._progress(w.written, getattr(self, "_rec_queued", w.written), tr("書き出し"))
            if w.done and w.kind == "AI":
                self._ai_finished(w)
                w = None
            if w is not None and w.done and w.kind == "RAM":
                self.writer = None
                self.ram_seq = w
                self.ram_saved = False
                self._last_seq_count = len(w)
                self.btn_rec.setText(tr("連続撮影"))
                self._progress(len(w), len(w), tr("取得"))
                self._update_ram_ui()
                self._msg(tr('RAM に {0} 枚取り込みました（取りこぼし {1}）。「保存」タブから保存できます').format(len(w), self._rec_lost))
                if self.remote is not None:
                    self.remote.message(f"Sequence finished,{len(w)},{self._rec_lost}")
                w = None
            if w is not None and w.done:
                saving_ram = getattr(w, "saving_ram", False)
                # the acquisition thread counts every lost frame (camera buffer overrun or
                # refused by the writer); when saving from RAM nothing is lost on the camera side
                lost = w.dropped if saving_ram else self._rec_lost
                if w.error:
                    self._msg(tr('書き出しエラー: {0}').format(w.error), error=True)
                else:
                    self._msg(tr('保存完了: {0} 枚 {1}').format(w.written, w.first_file)
                              + (f" … {w.last_file}" if w.kind in ("TIFF", "IMG") else "")
                              + (tr('  取りこぼし {0}').format(lost) if lost else ""))
                self._last_seq_count = w.written
                self.writer = None
                self._progress(w.written, w.written, tr("保存完了") if not w.error else tr("書き出しエラー"))
                self.btn_rec.setText(tr("連続撮影"))
                self.btn_rec.setEnabled(True)
                if saving_ram and not w.error:
                    self.ram_saved = True
                self._update_ram_ui()
                if self.remote is not None:
                    self.remote.message(("Save finished" if saving_ram else "Sequence finished")
                                        + f",{w.written},{lost}")
        if getattr(self, "_roi_table_dirty", True) or self.is_live():
            self._update_roi_table()
            self._update_roi_info()
            self._roi_table_dirty = False
        if self.is_live():
            t = self.cam.get_temperature()
            if t is not None:
                self.lbl_temp.setText(f"{t:.1f} °C")

    # ================================================================== misc
    def _msg(self, text, error=False):
        self.statusBar().showMessage(text)
        if error:
            errorlog.write("ERROR: " + text)

    def closeEvent(self, ev):
        if self.ram_seq is not None and not self.ram_saved and not getattr(self, "_force_close", False):
            r = QtWidgets.QMessageBox.question(
                self, "DCView", tr("RAM の画像を保存していません。終了しますか？"))
            if r != QtWidgets.QMessageBox.StandardButton.Yes:
                ev.ignore()
                return
        # nothing may touch the camera once it is being closed: stop the poll timer first
        self._closing = True
        self.timer.stop()
        if self.is_recording():
            self.api_seq_stop()
        self._stop_live()
        if self.writer is not None:
            self.writer.join(30)
        if self.remote is not None:
            self.remote.stop()
        save_settings(self._collect_settings())
        self.comm_log.stop("log off (DCView closed)")
        try:
            self.cam.close()
        except Exception:  # noqa: BLE001
            pass
        super().closeEvent(ev)
