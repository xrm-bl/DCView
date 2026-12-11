"""DCView — Hamamatsu DCAM camera viewer / recorder.

    python main.py            # choose a camera if several are connected
    python main.py --index 1  # open camera #1 directly
    python main.py --dummy    # simulated camera (no hardware)
    python main.py --lang en  # English user interface (ja / en)
    python main.py --bench-write D:\temp [--gb 6] [--size 4096x2304]
                              # write-speed test without camera (result also in dcview_write_test.txt)
"""
import argparse
import json
import sys

from dcview import errorlog

errorlog.install()                          # before anything else can fail

from pyqtgraph.Qt import QtWidgets          # noqa: E402

from dcview.i18n import SETTINGS_FILE, set_language, tr  # noqa: E402


def last_camera_serial():
    try:
        with open(SETTINGS_FILE, encoding="utf-8") as f:
            return json.load(f).get("last_camera_serial", "")
    except (OSError, ValueError):
        return ""


class CameraDialog(QtWidgets.QDialog):
    """Shown when more than one camera is connected."""

    def __init__(self, cams, preferred_serial=""):
        super().__init__()
        self.setWindowTitle(tr("DCView — カメラの選択"))
        self.resize(460, 260)
        v = QtWidgets.QVBoxLayout(self)
        v.addWidget(QtWidgets.QLabel(tr('{0} 台のカメラが接続されています。使うカメラを選んでください。').format(len(cams))))
        self.list = QtWidgets.QListWidget()
        sel = 0
        for row, (i, model, serial, bus) in enumerate(cams):
            text = f"#{i}  {model or tr('(型名不明)')}   {serial}" + (f"   [{bus}]" if bus else "")
            item = QtWidgets.QListWidgetItem(text)
            item.setData(256, i)          # Qt.UserRole
            self.list.addItem(item)
            if preferred_serial and serial == preferred_serial:
                sel = row
        self.list.setCurrentRow(sel)
        self.list.itemDoubleClicked.connect(lambda *_: self.accept())
        v.addWidget(self.list)
        bb = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Ok |
                                        QtWidgets.QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)

    def index(self):
        return self.list.currentItem().data(256)


def choose_camera(cams):
    """Returns the DCAM index to open, or None if cancelled."""
    if len(cams) == 1:
        return cams[0][0]
    dlg = CameraDialog(cams, last_camera_serial())
    if dlg.exec() != QtWidgets.QDialog.DialogCode.Accepted:
        return None
    return dlg.index()


def bench_write(args):
    """Write-speed test with a small window showing the progress; the result is also saved
    next to DCView as dcview_write_test.txt."""
    import os
    from dcview import bench
    from dcview.i18n import app_dir
    w, h = (int(v) for v in args.size.lower().split("x"))
    app = QtWidgets.QApplication(sys.argv)
    win = QtWidgets.QLabel()
    win.setWindowTitle("DCView write test")
    win.setFont(__import__("pyqtgraph.Qt", fromlist=["QtGui"]).QtGui.QFont("Consolas", 10))
    win.setMinimumWidth(720)
    win.setMargin(12)
    lines = []

    def log(line):
        lines.append(line)
        print(line)
        win.setText("\n".join(lines + ["", "..."]))
        app.processEvents()

    win.show()
    app.processEvents()
    try:
        text = bench.run(args.bench_write, args.gb, (h, w), log)
    except Exception as e:  # noqa: BLE001
        text = "\n".join(lines + ["", f"error: {e}"])
    path = os.path.join(app_dir(), "dcview_write_test.txt")
    try:
        with open(path, "a", encoding="utf-8") as f:
            f.write(text + "\n\n")
    except OSError:
        pass
    win.close()
    QtWidgets.QMessageBox.information(None, "DCView write test", text + f"\n\n({path})")
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--index", type=int, default=None, help="DCAM device index (skip the selection)")
    ap.add_argument("--dummy", action="store_true", help="use simulated camera")
    ap.add_argument("--lang", choices=["ja", "en"], help="user interface language")
    ap.add_argument("--bench-write", metavar="FOLDER", help="write-speed test in FOLDER (no camera needed)")
    ap.add_argument("--gb", type=float, default=6.0, help="data per write test [GB]")
    ap.add_argument("--size", default="4096x2304", help="frame size WxH for the write test")
    args = ap.parse_args()
    if args.bench_write:
        return bench_write(args)
    if args.lang:
        set_language(args.lang)
    from dcview.gui import MainWindow       # imported after the language is fixed

    app = QtWidgets.QApplication(sys.argv)
    try:
        if args.dummy:
            from dcview.dummy import DummyCamera
            cam = DummyCamera()
        else:
            from dcview.dcam import list_cameras, open_camera
            index = args.index
            if index is None:
                cams = list_cameras()
                if not cams:
                    QtWidgets.QMessageBox.critical(
                        None, "DCView", tr("カメラが見つかりません。\n接続と電源、DCAM-API のインストールを確認してください。"))
                    return 1
                index = choose_camera(cams)
                if index is None:
                    return 0
            cam = open_camera(index)
    except Exception as e:  # noqa: BLE001
        errorlog.write("Cannot open camera:\n" + __import__("traceback").format_exc())
        QtWidgets.QMessageBox.critical(None, "DCView", tr('カメラを開けません:\n{0}').format(e))
        return 1
    w = MainWindow(cam)
    w.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
