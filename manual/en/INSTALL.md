# DCView Installation

## 1. Requirements

| Item | Requirement |
|---|---|
| OS | Windows 10 / 11 (64-bit) |
| Python | 3.10 or later (not needed for the exe version) |
| Camera | Hamamatsu camera supported by DCAM-API |
| Driver | DCAM-API (Hamamatsu Photonics) |
| Memory | 8 GB or more recommended (for RAM recording: frames × frame size + margin) |

**Tested combination**: Windows, DCAM-API 25.10.7045, ORCA-spark C11440-36U (USB 3.0).
Other models are expected to work through DCAM-API but have not been tested.

DCAM-SDK is not needed to run DCView (it uses `dcamapi.dll` installed with the DCAM-API driver).

## 2. Install DCAM-API (camera driver)

1. Obtain the DCAM-API installer from Hamamatsu Photonics and run it.
   Choose the driver for your camera interface (USB 3, CoaXPress, Camera Link, …).
2. Connect the camera and switch it on.
3. Check that the camera is recognised with the tools supplied with DCAM-API (or with DCView's `test_dcam.py`).

> DCAM-API, DCAM-SDK and Hamamatsu documents are not included with DCView. Obtain them from Hamamatsu Photonics.

## 3. Install DCView

### Option A: exe version (no Python needed)

1. Copy the distributed `DCView` folder to any location (e.g. `C:\tools\DCView`).
2. Double-click `DCView.exe`.

`DCView.exe` runs from the `_internal` folder next to it. If you copy only the exe to another place it will not start
(“Failed to load Python DLL … The specified module could not be found”). To start it from the desktop, create a
shortcut instead of a copy (end of section 4).

### Option B: Python version

1. **Install Python**
   Download the Windows installer (64-bit) from python.org. On the first page tick
   **“Add python.exe to PATH”**, then click “Install Now”.
   With winget: `winget install Python.Python.3.12`.
   Open a new command prompt afterwards.
2. **Get DCView**
   Clone the repository or download and extract the ZIP, e.g. to `C:\tools\DCView`.
3. **Install the libraries**
   ```
   cd C:\tools\DCView
   py -m pip install -r requirements.txt
   ```
4. **Check the camera** (acquires images without the GUI)
   ```
   py test_dcam.py
   ```
   A successful run looks like:
   ```
   camera #0: C11440-36U  S/N: 000123  [USB3]
   model   : C11440-36U
   ...
   frames 200 in 3.11s = 64.2 fps, framestamp gaps 0
   ```
5. **Start**
   Double-click `DCView.bat`, or run `py main.py`.

> If typing `python` only prints “Python”, that is the Windows placeholder. Use `py` instead.

### Desktop shortcut (optional)

Right-click `DCView.bat` (or `DCView.exe`) → “Show more options” → “Send to” → “Desktop (create shortcut)”.

## 4. Start options

| Command | Effect |
|---|---|
| `py main.py` | Normal start (a selection dialog appears if several cameras are connected) |
| `py main.py --index 1` | Open camera #1 directly |
| `py main.py --lang en` | English user interface (`ja` / `en`) |
| `py main.py --dummy` | Simulated camera (for practice and checks) |

The exe version accepts the same options, e.g. `DCView.exe --index 1`.

## 5. Remote control

- Nothing to configure for use on the same PC (default “This PC only”).
- To control DCView from another PC, set “Accept from” to “All networks” in the Remote tab and allow
  incoming connections on ports 1001 and 1002 (or for python / DCView.exe) in Windows Firewall.
  See [Remote commands](REMOTE_COMMANDS.md).

## 6. Troubleshooting

- **“Failed to load Python DLL”**: you started a `DCView.exe` that has no `_internal` folder next to it.
  Start `dist\DCView\DCView.exe` (the exe inside the distribution folder). Older versions of `build_exe.bat` also left
  a half-built `DCView.exe` in `build\DCView\`; that one cannot run.
- **Unexpected errors** are written with the time to `dcview_error.log` in the DCView folder
  (or `%LOCALAPPDATA%\DCView\` if that folder is not writable). A notice is shown for the first error only.
  Above 5 MB the file is renamed to `dcview_error.old.log`. Please attach this file to bug reports.
- **Measuring the write speed**: without a camera, `DCView.exe --bench-write D:\temp` (Python: `py main.py --bench-write D:\temp`)
  measures each of DCView's write modes on that folder. `--gb 6` (data per test) and `--size 4096x2304` (frame size) can be changed.
  Each test is timed until the data has reached the drive, with a 10 s pause between tests; the first mode is repeated at the end
  (if it is much slower then, the drive itself slowed down, e.g. an SSD's fast area was used up).
  The result is shown and appended to `dcview_write_test.txt` in the DCView folder; the test files are deleted.
- **Saving cannot keep up (lost frames)**: Windows Defender may be scanning every saved file. Add the save folder to
  the antivirus exclusions.

## 7. Update / uninstall

- **Update**: overwrite with the files of the new version. Settings remain in `dcview_settings.json`.
- **Uninstall**: delete the DCView folder. To remove the Python libraries:
  `py -m pip uninstall numpy pyqtgraph PyQt6 tifffile`.

## 8. Building the exe version (developers)

Run `build_exe.bat` in the Python environment. The folder `dist\DCView\` is created; distribute the whole folder.
Intermediate files are made in `%TEMP%\dcview_build` and removed afterwards.
`dist\DCView-<version>-win64.zip` holds the same folder as one file: copying and unpacking it on another PC is quicker and safer
(the folder has about 200 small files).
