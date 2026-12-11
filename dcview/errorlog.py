"""Records unexpected errors in dcview_error.log.

DCView.exe has no console window, so without this an unexpected error would
leave no trace.  install() is called first thing in main.py and catches:

* uncaught exceptions in the GUI thread and in worker threads,
* hard crashes inside DLLs (camera driver, Qt, numpy) via faulthandler,
* anything written to stdout / stderr when the exe has no console.

The log is kept next to DCView.exe (or the source folder); if that folder is
not writable it goes to %LOCALAPPDATA%\\DCView.  It is renamed to
dcview_error.old.log once it grows beyond 5 MB.
"""
import datetime
import faulthandler
import os
import platform
import sys
import threading
import traceback

LOG_NAME = "dcview_error.log"
MAX_BYTES = 5 * 1024 * 1024

_file = None
_path = None
_lock = threading.Lock()
_header_written = False
_dialog_shown = False
_dialog = None


def log_path():
    return _path


def _candidate_dirs():
    from dcview.i18n import app_dir
    yield app_dir()
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    yield os.path.join(base, "DCView")


def _open():
    for d in _candidate_dirs():
        try:
            os.makedirs(d, exist_ok=True)
            p = os.path.join(d, LOG_NAME)
            if os.path.exists(p) and os.path.getsize(p) > MAX_BYTES:
                old = os.path.join(d, "dcview_error.old.log")
                if os.path.exists(old):
                    os.remove(old)
                os.replace(p, old)
            f = open(p, "a", encoding="utf-8", buffering=1)
            return f, p
        except OSError:
            continue
    return None, None


def _header():
    global _header_written
    if _header_written:
        return
    _header_written = True
    try:
        from dcview import __version__
    except Exception:  # noqa: BLE001
        __version__ = "?"
    _file.write("\n" + "=" * 70 + "\n")
    _file.write(f"DCView {__version__}  started {_started:%Y-%m-%d %H:%M:%S}  "
                f"{'exe' if getattr(sys, 'frozen', False) else 'script'}  "
                f"Python {platform.python_version()}  {platform.platform()}\n")


def write(text):
    """Append a time-stamped entry (thread-safe)."""
    if _file is None:
        return
    with _lock:
        try:
            _header()
            _file.write(f"[{datetime.datetime.now():%Y-%m-%d %H:%M:%S.%f}"[:-3] + f"] {text.rstrip()}\n")
            _file.flush()
        except Exception:  # noqa: BLE001
            pass


class _Stream:
    """Stand-in for sys.stdout / sys.stderr when the exe has no console."""

    def __init__(self, name):
        self.name = name
        self._buf = ""

    def write(self, s):
        self._buf += s
        while "\n" in self._buf:
            line, self._buf = self._buf.split("\n", 1)
            if line.strip():
                write(f"{self.name}: {line}")
        return len(s)

    def flush(self):
        pass

    def isatty(self):
        return False


def _show_dialog(where):
    """Tell the user once per session; later errors are only logged."""
    global _dialog_shown, _dialog
    if _dialog_shown:
        return
    try:
        from pyqtgraph.Qt import QtCore, QtWidgets
        from dcview.i18n import tr
        app = QtWidgets.QApplication.instance()
        msg = tr("予期しないエラーが発生しました（{0}）。\n内容を次のファイルに記録しました:\n{1}\n\n"
                 "操作は続けられますが、動作がおかしい場合は DCView を再起動してください。").format(where, _path)
        if app is not None and threading.current_thread() is threading.main_thread():
            _dialog_shown = True
            _dialog = QtWidgets.QMessageBox(QtWidgets.QMessageBox.Icon.Warning, "DCView", msg)
            _dialog.setModal(False)
            # the notice must never keep DCView running after the main window is closed
            _dialog.setAttribute(QtCore.Qt.WidgetAttribute.WA_QuitOnClose, False)
            _dialog.show()
        elif app is None and getattr(sys, "frozen", False) and os.name == "nt":
            _dialog_shown = True
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, msg, "DCView", 0x30)
    except Exception:  # noqa: BLE001
        pass


def _excepthook(etype, value, tb):
    if issubclass(etype, KeyboardInterrupt):
        sys.__excepthook__(etype, value, tb)
        return
    write("Uncaught exception:\n" + "".join(traceback.format_exception(etype, value, tb)))
    if sys.__stderr__ is not None:
        try:
            traceback.print_exception(etype, value, tb, file=sys.__stderr__)
        except Exception:  # noqa: BLE001
            pass
    _show_dialog(etype.__name__)


def _thread_hook(args):
    if args.exc_type is SystemExit:
        return
    name = args.thread.name if args.thread is not None else "?"
    write(f"Uncaught exception in thread {name}:\n"
          + "".join(traceback.format_exception(args.exc_type, args.exc_value, args.exc_traceback)))
    if sys.__stderr__ is not None:
        try:
            traceback.print_exception(args.exc_type, args.exc_value, args.exc_traceback, file=sys.__stderr__)
        except Exception:  # noqa: BLE001
            pass


def install():
    """Call once, as early as possible."""
    global _file, _path, _started
    if _file is not None:
        return _path
    _started = datetime.datetime.now()
    _file, _path = _open()
    if _file is None:
        return None
    try:
        faulthandler.enable(_file, all_threads=True)
    except Exception:  # noqa: BLE001
        pass
    sys.excepthook = _excepthook          # with PyQt6 this also stops an error in a slot from aborting
    threading.excepthook = _thread_hook
    if sys.stdout is None:
        sys.stdout = _Stream("stdout")
    if sys.stderr is None:
        sys.stderr = _Stream("stderr")
    return _path


_started = datetime.datetime.now()
