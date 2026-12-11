"""
Zone colours of the main window (pale backgrounds per area), and the dialog to choose them.

Zones:
  top       histogram / LUT and the information line above the image
  image     background of the image canvas
  bottom    profile / ROI statistics tabs
  controls  buttons and setting tabs on the right
  status    status box at the lower right

A colour "" means "not coloured" (the normal window colour; plots stay dark).
"""
import pyqtgraph as pg
from pyqtgraph.Qt import QtCore, QtGui, QtWidgets

from .i18n import tr

ZONES = [("top", "ヒストグラム（LUT）"), ("image", "画像の背景"), ("view", "画像の下の情報行（カーソル・倍率）"),
         ("bottom", "プロファイル・ROI統計"),
         ("controls", "操作パネル"), ("status", "状態欄")]

PRESETS = {
    "pastel": {"top": "#E8F1FB", "image": "#000000", "view": "#FCEEF1", "bottom": "#EAF6EC",
               "controls": "#FFF5E1", "status": "#F1ECF8"},
    "gray": {"top": "#EEF1F4", "image": "#1E1E1E", "view": "#E4E6EA", "bottom": "#F2F2EC",
             "controls": "#F5F3EE", "status": "#ECEFF3"},
    "none": {"top": "", "image": "#000000", "view": "", "bottom": "", "controls": "", "status": ""},
}
PRESET_NAMES = [("pastel", "淡色（標準）"), ("gray", "淡色（グレー系）"), ("none", "色なし（元の表示）")]
DEFAULT = PRESETS["pastel"]


def is_light(color):
    if not color:
        return False
    c = QtGui.QColor(color)
    return (0.299 * c.red() + 0.587 * c.green() + 0.114 * c.blue()) > 140


def ink(color):
    """Text / axis colour readable on `color` (plots)."""
    return "#202020" if is_light(color) else "#C8C8C8"


import os


# Icons are kept here as text (no separate files to ship) and written once to a
# temporary folder, because Qt style sheets need a file name.
ICONS = {
    "check.svg": ('<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" viewBox="0 0 16 16">'
                  '<path d="M3.2 8.4 L6.6 11.6 L12.8 4.6" fill="none" stroke="#ffffff" stroke-width="2.4" '
                  'stroke-linecap="round" stroke-linejoin="round"/></svg>'),
}


def _icon(name):
    svg = ICONS.get(name)
    if svg is None:
        return ""
    try:
        import tempfile
        d = os.path.join(tempfile.gettempdir(), "dcview_icons")
        os.makedirs(d, exist_ok=True)
        p = os.path.join(d, name)
        if not os.path.exists(p) or open(p, encoding="utf-8").read() != svg:
            with open(p, "w", encoding="utf-8") as f:
                f.write(svg)
        return p.replace("\\", "/")
    except OSError:
        return ""


ACCENT = "#1F6FEB"


def checkbox_css():
    """Clearly visible check boxes: white box with a grey frame, filled blue with a white tick
    when checked (independent of the zone colours and of the Windows style)."""
    tick = _icon("check.svg")
    img = f"image: url({tick});" if tick else ""
    return "\n".join([
        "QCheckBox { spacing: 6px; }",
        "QCheckBox::indicator { width: 15px; height: 15px; border: 1px solid #7A828C; "
        "border-radius: 3px; background-color: #FFFFFF; }",
        "QCheckBox::indicator:hover { border-color: " + ACCENT + "; }",
        "QCheckBox::indicator:checked { background-color: " + ACCENT + "; border-color: " + ACCENT + "; " + img + " }",
        "QCheckBox::indicator:disabled { background-color: #E6E6E6; border-color: #B4B4B4; }",
        "QCheckBox::indicator:checked:disabled { background-color: #9DB7DC; border-color: #9DB7DC; }",
        "QCheckBox:disabled { color: #8A8A8A; }",
    ])


def stylesheet(colors):
    """Qt style sheet colouring the zone containers (widgets named zone_<name>)."""
    css = [checkbox_css()]
    for zone in ("top", "view", "bottom", "controls", "status"):
        c = colors.get(zone, "")
        if not c:
            continue
        z = f"#zone_{zone}"
        css.append(f"{z} {{ background-color: {c}; }}")
        css.append(f"{z} QTabWidget::pane, {z}::pane {{ background-color: {c}; border: 1px solid #C8CDD3; }}")
        css.append(f"{z} QStackedWidget > QWidget {{ background-color: {c}; }}")
        css.append(f"{z} QLabel, {z} QCheckBox, {z} QGroupBox {{ background-color: transparent; }}")
    c = colors.get("status", "")
    if c:
        css.append("QGroupBox#zone_status { border: 1px solid #C8CDD3; border-radius: 4px; "
                   "margin-top: 1.1em; padding-top: 2px; }")
        css.append("QGroupBox#zone_status::title { subcontrol-origin: margin; left: 8px; padding: 0 3px; }")
    return "\n".join(css)


class ZoneColorDialog(QtWidgets.QDialog):
    """Choose a colour for each zone. Changes are previewed at once; Cancel restores."""

    def __init__(self, colors, apply_fn, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("ゾーンの色"))
        self.colors = dict(DEFAULT)
        self.colors.update(colors)
        self.original = dict(self.colors)
        self.apply_fn = apply_fn
        v = QtWidgets.QVBoxLayout(self)

        h = QtWidgets.QHBoxLayout()
        h.addWidget(QtWidgets.QLabel(tr("配色")))
        self.preset = QtWidgets.QComboBox()
        self.preset.addItem(tr("（選んでください）"), "")
        for key, name in PRESET_NAMES:
            self.preset.addItem(tr(name), key)
        self.preset.activated.connect(self._preset)
        h.addWidget(self.preset, stretch=1)
        v.addLayout(h)

        grid = QtWidgets.QGridLayout()
        self.swatches = {}
        for row, (zone, label) in enumerate(ZONES):
            grid.addWidget(QtWidgets.QLabel(tr(label)), row, 0)
            b = QtWidgets.QPushButton()
            b.setFixedSize(110, 24)
            b.clicked.connect(lambda _=False, z=zone: self._pick(z))
            grid.addWidget(b, row, 1)
            self.swatches[zone] = b
            if zone != "image":
                n = QtWidgets.QPushButton(tr("色なし"))
                n.clicked.connect(lambda _=False, z=zone: self._set(z, ""))
                grid.addWidget(n, row, 2)
        v.addLayout(grid)
        note = QtWidgets.QLabel(tr("色をクリックして選びます。変更はすぐ画面に反映されます。"))
        note.setStyleSheet("color: gray")
        v.addWidget(note)
        bb = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Ok |
                                        QtWidgets.QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)
        self._refresh()

    def _refresh(self):
        for zone, b in self.swatches.items():
            c = self.colors.get(zone, "")
            if c:
                b.setText(c.upper())
                b.setStyleSheet(f"background-color: {c}; color: {ink(c) if zone == 'image' else '#202020'};"
                                " border: 1px solid #999;")
            else:
                b.setText(tr("色なし"))
                b.setStyleSheet("")

    def _set(self, zone, color):
        self.colors[zone] = color
        self._refresh()
        self.apply_fn(self.colors)

    def _pick(self, zone):
        cur = QtGui.QColor(self.colors.get(zone) or "#FFFFFF")
        c = QtWidgets.QColorDialog.getColor(cur, self, tr("色を選ぶ"))
        if c.isValid():
            self._set(zone, c.name())

    def _preset(self, i):
        key = self.preset.itemData(i)
        if key:
            self.colors = dict(PRESETS[key])
            self._refresh()
            self.apply_fn(self.colors)

    def reject(self):
        self.apply_fn(self.original)
        super().reject()
