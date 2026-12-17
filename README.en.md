# DCView

Viewer and recorder for Hamamatsu DCAM-API cameras.
Operation, file formats and remote control follow HiPic. [日本語](README.md)

- Live view, single acquisition, analog integration
- TIFF sequence, HiPic IMG sequence, HIS streaming, RAM recording with later saving (name pattern per format)
- Write buffer in main memory (no lost frames while the disk or network is briefly slow)
- Horizontal histogram / LUT, rotation and flips, zoom with scroll bars, saturation overlay
- ROIs (rectangle, ellipse, line) with statistics and profiles; saving only the ROI area
- Software binning (H and V separately, sum)
- Parallel processing for fast (CoaXPress) cameras; HIS write method chosen for the destination (local / network)
- Write-speed test without a camera (`--bench-write`), log of unexpected errors (`dcview_error.log`)
- HiPic RemoteEx-compatible TCP control
- Japanese / English user interface

Tested with: Windows, DCAM-API 25.10.7045, ORCA-spark C11440-36U

## Quick start

```
git clone https://github.com/<account>/DCView.git
cd DCView
py -m pip install -r requirements.txt
py test_dcam.py        (checks that images can be acquired)
DCView.bat             (start; add --lang en for English)
py main.py --dummy     (try without a camera)
```

## Documentation

| Document | Contents |
|---|---|
| [Installation](manual/en/INSTALL.md) | Requirements; installing DCAM-API, Python and DCView; start options |
| [User manual](manual/en/MANUAL.md) | Screen and operation, saving, settings file, troubleshooting, known limitations |
| [Remote commands](manual/en/REMOTE_COMMANDS.md) | Protocol, command reference, examples, differences from HiPic |
| [File formats](manual/en/FILE_FORMATS.md) | TIFF, HIS, IMG, log CSV, info JSON |
| [Changelog](CHANGELOG.md) | Changes per version |

## Files

| File | Contents |
|---|---|
| `main.py` / `DCView.bat` | Start |
| `test_dcam.py` | Camera check without GUI |
| `remote_client.py` | Interactive client for trying remote commands |
| `remote_his_series.py` | Remote-command example: records several HIS files in a row |
| `build_exe.bat` | Build the exe version (PyInstaller) |
| `dcview/dcam.py` | ctypes wrapper for DCAM-API |
| `dcview/acquisition.py` | Acquisition thread |
| `dcview/recorder.py` | TIFF / HIS / RAM recording, analog integration |
| `dcview/hisfile.py` | HIS and IMG formats |
| `dcview/processing.py` | Software binning, rotation, flips, ROI crop |
| `dcview/roi.py` | ROIs and profiles |
| `dcview/remote.py` | RemoteEx-compatible server |
| `dcview/gui.py` | User interface |
| `dcview/i18n.py` | Japanese / English texts |
| `dcview/dummy.py` | Simulated camera |
| `dcview/directio.py` | Writing past the file cache (network drives) |
| `dcview/theme.py` | Zone colours, check-box look |
| `dcview/errorlog.py` | Error log |
| `dcview/bench.py` | Write-speed test |

DCAM-API, DCAM-SDK and Hamamatsu documents are not included; obtain them from Hamamatsu Photonics.

## License

GNU General Public License v3.0 ([LICENSE](LICENSE)).

DCAM-API, HiPic and ORCA are products / trademarks of Hamamatsu Photonics K.K.
DCView is not a Hamamatsu product and is not affiliated with Hamamatsu Photonics.
