"""
Camera parameters: the window that lists every DCAM property of the camera, and saving
the list as CSV or JSON. The list is read only; nothing is written to the camera.
"""
import csv
import io
import json
import time

from pyqtgraph.Qt import QtCore, QtGui, QtWidgets

from .i18n import tr

CSV_COLUMNS = ["section", "name", "value", "text", "unit", "min", "max", "step", "default",
               "access", "type", "id"]


def num(v):
    """Number as short text: whole numbers without '.0'; None -> ''."""
    if v is None:
        return ""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (list, tuple, dict)):
        return json.dumps(v, ensure_ascii=False)
    if isinstance(v, float):
        if v.is_integer() and abs(v) < 1e15:
            return str(int(v))
        return f"{v:.10g}"
    return str(v)


def access(p):
    return ("R" if p.get("readable") else "") + ("W" if p.get("writable") else "") or "-"


def prop_id(p):
    return f"0x{p['id'] & 0xFFFFFFFF:08X}"


def compact(props):
    """Short form of the property list for a recording's _info.json."""
    out = []
    for p in props:
        d = dict(id=prop_id(p), name=p["name"], value=p["value"])
        if p.get("text"):
            d["text"] = p["text"]
        if p.get("unit"):
            d["unit"] = p["unit"]
        out.append(d)
    return out


def collect(cam, settings=None):
    """Everything that is shown and saved: identification, DCView's own settings
    (`settings`, a flat dict) and the camera's property list."""
    from . import __version__
    return dict(saved=time.strftime("%Y-%m-%d %H:%M:%S"),
                dcview_version=__version__,
                camera=dict(model=cam.model, serial=cam.serial,
                            info=[list(x) for x in cam.info_strings()]),
                dcview_settings=dict(settings or {}),
                properties=cam.list_properties())


def to_json(data):
    d = dict(data)
    d["properties"] = [dict(p, id=prop_id(p), access=access(p)) for p in data["properties"]]
    for p in d["properties"]:
        p.pop("readable", None)
        p.pop("writable", None)
    return json.dumps(d, indent=2, ensure_ascii=False)


def to_rows(data):
    """One table for CSV / clipboard: a 'section' column tells info, dcview and property rows apart."""
    rows = [CSV_COLUMNS,
            ["info", "Saved", data["saved"]],
            ["info", "DCView version", data["dcview_version"]]]
    rows += [["info", label, text] for label, text in data["camera"]["info"]]
    rows += [["dcview", k, num(v)] for k, v in data["dcview_settings"].items()]
    for p in data["properties"]:
        rows.append(["property", p["name"], num(p["value"]), p.get("text", ""), p.get("unit", ""),
                     num(p.get("min")), num(p.get("max")), num(p.get("step")),
                     num(p.get("default")), access(p), p.get("type", ""), prop_id(p)])
    return rows


def to_csv(data, delimiter=","):
    buf = io.StringIO()
    csv.writer(buf, delimiter=delimiter, lineterminator="\r\n").writerows(to_rows(data))
    return buf.getvalue()


def save(path, data):
    """CSV (UTF-8 with BOM, opens in Excel) unless the name ends in .json."""
    if path.lower().endswith(".json"):
        with open(path, "w", encoding="utf-8") as f:
            f.write(to_json(data))
    else:
        with open(path, "w", encoding="utf-8-sig", newline="") as f:
            f.write(to_csv(data))


class CameraParamsDialog(QtWidgets.QDialog):
    """Non-modal list of the camera's properties. get_data() returns collect(...)."""

    def __init__(self, get_data, folder="", parent=None):
        super().__init__(parent)
        self._get_data = get_data
        self._folder = folder
        self.data = None
        self.setWindowTitle(tr("カメラパラメータ"))
        self.resize(980, 680)
        v = QtWidgets.QVBoxLayout(self)

        self.lbl_info = QtWidgets.QLabel()
        self.lbl_info.setTextInteractionFlags(QtCore.Qt.TextInteractionFlag.TextSelectableByMouse)
        self.lbl_info.setWordWrap(True)
        v.addWidget(self.lbl_info)

        h = QtWidgets.QHBoxLayout()
        h.addWidget(QtWidgets.QLabel(tr("絞り込み")))
        self.filter = QtWidgets.QLineEdit()
        self.filter.setPlaceholderText(tr("名前の一部（例: TRIGGER）"))
        self.filter.setClearButtonEnabled(True)
        self.filter.textChanged.connect(self._apply_filter)
        h.addWidget(self.filter, stretch=1)
        self.lbl_count = QtWidgets.QLabel()
        h.addWidget(self.lbl_count)
        v.addLayout(h)

        heads = [tr("名前"), tr("値"), tr("値の意味"), tr("単位"), tr("最小"), tr("最大"), tr("刻み"),
                 tr("既定値"), tr("読み書き"), tr("種類"), "ID"]
        self.table = QtWidgets.QTableWidget(0, len(heads))
        self.table.setHorizontalHeaderLabels(heads)
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(22)
        v.addWidget(self.table, stretch=1)

        note = QtWidgets.QLabel(tr("表示だけで、ここからカメラの値は変えられません。"
                                   "「更新」で今の値を読み直します。"))
        note.setStyleSheet("color: gray")
        v.addWidget(note)

        h = QtWidgets.QHBoxLayout()
        for text, slot in ((tr("更新"), self.refresh), (tr("保存…"), self._save),
                           (tr("クリップボードにコピー"), self._copy)):
            b = QtWidgets.QPushButton(text)
            b.setAutoDefault(False)
            b.clicked.connect(slot)
            h.addWidget(b)
        h.addStretch(1)
        self.lbl_msg = QtWidgets.QLabel()
        h.addWidget(self.lbl_msg)
        b = QtWidgets.QPushButton(tr("閉じる"))
        b.setAutoDefault(False)
        b.clicked.connect(self.close)
        h.addWidget(b)
        v.addLayout(h)
        self.refresh()

    def refresh(self):
        try:
            self.data = self._get_data()
        except Exception as e:  # noqa: BLE001
            self.lbl_msg.setText(tr("読み出せません: {0}").format(e))
            return
        d = self.data
        self.lbl_info.setText("　".join(f"<b>{label}</b>: {text}" for label, text in d["camera"]["info"]))
        props = d["properties"]
        right = QtCore.Qt.AlignmentFlag.AlignRight | QtCore.Qt.AlignmentFlag.AlignVCenter
        self.table.setRowCount(len(props))
        for r, p in enumerate(props):
            cells = [p["name"] + (" [ ]" if p.get("array") else ""), num(p["value"]), p.get("text", ""),
                     p.get("unit", ""), num(p.get("min")), num(p.get("max")), num(p.get("step")),
                     num(p.get("default")), access(p), p.get("type", ""), prop_id(p)]
            for c, text in enumerate(cells):
                it = QtWidgets.QTableWidgetItem(text)
                if c in (1, 4, 5, 6, 7):
                    it.setTextAlignment(right)
                self.table.setItem(r, c, it)
        self.table.resizeColumnsToContents()
        self.table.setColumnWidth(0, max(self.table.columnWidth(0), 260))
        self._apply_filter()
        self.lbl_msg.setText(tr("{0} に読み出し").format(d["saved"]))

    def _apply_filter(self, *_):
        key = self.filter.text().strip().lower()
        shown = 0
        for r in range(self.table.rowCount()):
            hide = bool(key) and key not in self.table.item(r, 0).text().lower()
            self.table.setRowHidden(r, hide)
            shown += not hide
        self.lbl_count.setText(tr("{0} / {1} 件").format(shown, self.table.rowCount()))

    def _save(self):
        if self.data is None:
            return
        cam = self.data["camera"]
        serial = "".join(ch for ch in cam["serial"] if ch.isalnum())
        name = f"camera_parameters_{serial}_{time.strftime('%Y%m%d_%H%M%S')}.csv"
        import os
        path, _ = QtWidgets.QFileDialog.getSaveFileName(
            self, tr("カメラパラメータを保存"), os.path.join(self._folder, name),
            "CSV (*.csv);;JSON (*.json)")
        if not path:
            return
        try:
            save(path, self.data)
        except OSError as e:
            self.lbl_msg.setText(tr("保存できません: {0}").format(e))
            return
        self._folder = os.path.dirname(path)
        self.lbl_msg.setText(tr("保存しました: {0}").format(path))

    def _copy(self):
        if self.data is not None:
            QtGui.QGuiApplication.clipboard().setText(to_csv(self.data, delimiter="\t"))
            self.lbl_msg.setText(tr("クリップボードにコピーしました（表計算ソフトに貼り付けできます）"))
