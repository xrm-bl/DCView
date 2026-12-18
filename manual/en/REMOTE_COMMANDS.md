# DCView Remote Commands

DCView can be controlled over TCP with the same protocol as HiPic RemoteEx.
Most existing RemoteEx clients work unchanged (differences in chapter 9).

---

## 1. Preparation

1. In DCView's Remote tab, tick “Enable RemoteEx-compatible server”.
2. To connect from another PC, set “Accept from” to “All networks” and, if needed, enter “Allowed IPs”
   (e.g. `192.168.1.10, 192.168.1.*`). Allow incoming connections on ports 1001 and 1002 in Windows Firewall.

**There is no authentication. Use only on a trusted network.** The default scope is “This PC only”.

## 2. Connection and message format

| Port | Use | Sent on connect |
|---|---|---|
| 1001 (command) | Commands and responses | `RemoteEx Ready` + CR |
| 1002 (data) | Image data for `ImgDataGet` | `RemoteEx Data Ready` + CR |

- Send commands as `CommandName(arg1,arg2,…)` terminated by CR (`\r`; LF is accepted too).
- Command and parameter names are case-insensitive.
- Each command gets one response: `ErrorCode,CommandName[,values…]` + CR.
- Commands are processed one at a time; wait for the response before sending the next command.

### Error codes

| Code | Meaning | Example |
|---|---|---|
| 0 | Success | `0,AcqStart` |
| 1 | Invalid syntax | `1,AcqStart(,Invalid syntax` |
| 2 | Unknown command / parameter | `2,Foo,Unknown command` |
| 3 | Not possible now | `3,CamParamSet,sequence running` |
| 4 | Unsolicited message from DCView (chapter 3) | `4,Sequence finished,100,0` |
| 6 | Missing parameter | `6,CamParamSet,Missing parameter` |
| 7 | Cannot execute | `7,ImgSave,file exists: C:\data\one.tif` |
| 8 | Error during execution | `8,…,<reason>` |
| 9 | Cannot send data (data port not connected) | `9,ImgDataGet,data port not connected` |
| 10 | Value out of range | `10,CamParamSet,gain 0-240` |

## 3. Messages from DCView

Sent to all command connections, independently of commands:

| Message | When |
|---|---|
| `4,Sequence finished,frames,lost` | A recording (TIFF / HIS / RAM) has finished |
| `4,Save finished,frames,0` | Saving a RAM sequence (`SeqSave`) has finished |

When reading responses, skip (or handle separately) lines starting with `4,`.

## 4. Command reference

### 4.1 General

| Command | Example response | Meaning |
|---|---|---|
| `Appinfo(type)` | `0,Appinfo,DCView` | Application name (configurable with setting `remote_appinfo`) |
| `Appinfo(version)` | `0,Appinfo,DCView 1.2.3` | Version |
| `Appinfo(directory)` | `0,Appinfo,C:\tools\DCView` | DCView folder |
| `AppStart()` `AppEnd()` `AppShowEntry()` `Shutdown()` | `0,AppStart` | Accepted for compatibility (no action) |
| `Status()` | `0,Status,idle` / `0,Status,busy,Live` | Overall state |
| `Stop()` | `0,Stop` | Stops a recording |
| `AsyncCommandStatus()` | `0,AsyncCommandStatus,1,0,1,SeqStart` | Progress of an asynchronous command (`AcqStart`, `SeqStart`, `SeqSave`); see below |
| `RemoteLogSet(1)` / `RemoteLogSet(0)` | `0,RemoteLogSet` | Start / stop saving the communication log to files (DCView extension; section 8.1). Code 7 if the file cannot be written |
| `RemoteLogGet()` | `0,RemoteLogGet,1,C:\tools\DCView\log\remote_20261218.log` | `1` while saving, `0` otherwise; then the name of today's log file |

The response of `AsyncCommandStatus()` is `iPending,iPreparing,iActive,sCommand` (as in HiPic).

| State | Response |
|---|---|
| Nothing is running | `0,0,0,` |
| The start was acknowledged, but the camera capture has not started yet | `1,1,0,SeqStart` |
| The camera runs (with an external trigger: waiting for triggers or acquiring) | `1,0,1,SeqStart` |

- With an external trigger, send triggers only after `iPreparing` has become 0 following the response of `SeqStart()`.
  Earlier triggers are missed.
- `sCommand` is `SeqStart` during a sequence, `AcqStart` during an integration or live, `SeqSave` while a RAM sequence is saved.
- If live continues after a sequence (setting), the response is `1,0,1,AcqStart` after the sequence has ended.
  Use `SeqStatus()` to wait for the end of a sequence.
- `SeqStatus()`, `AcqStatus()` and `Status()` report `busy` during the preparation too (HiPic reports `idle` there).

### 4.2 Acquisition

| Command | Meaning |
|---|---|
| `AcqStart(Live)` | Start live |
| `AcqStart(Acquire)` / `AcqStart(SingleLive)` | Acquire one frame and stop |
| `AcqStart(AI)` | Start analog integration (count: `CamParamSet(AI,NrExposures,n)`) |
| `AcqStop()` / `AcqStop(5000)` | Stop live, abort integration (argument accepted for compatibility) |
| `AcqStatus()` | `0,AcqStatus,idle` / `busy,Live` / `busy,AI` |
| `AcqParamSet(32BitInAI,1)` / `AcqParamGet(32BitInAI)` | 32-bit integration result (0 = 16-bit) |
| `AcqParamSet(MeanInAI,1)` / `AcqParamGet(MeanInAI)` | Average instead of sum (DCView extension) |
| `AcqParamsList()` | `0,AcqParamsList,2,32BitInAI,MeanInAI` |

### 4.3 Camera settings

Syntax: `CamParamSet(location,parameter,value)` / `CamParamGet(location,parameter)`.
The location (`Live`, `Acquire`, `AI`, `Setup`, …) is accepted for compatibility; DCView does not distinguish them.

| Parameter | Values | Meaning |
|---|---|---|
| `Exposure` | `10ms` `200us` `0.5s` (no unit = ms) | Exposure time; Get returns e.g. `10 ms` |
| `Gain` / `ContrastGain` | `0`–`240` | Gain |
| `DefectCorrection` | `1` / `0` | Defect pixel correction |
| `TimingMode` | `Internal timing` / `External timing` | Internal / external trigger |
| `TriggerMode` | `Edge trigger` / `Level trigger` / `Synchronous readout` / `Software trigger` | Trigger type |
| `TriggerPolarity` | `pos.` / `neg.` | Polarity |
| `Binning` | `1 x 1` / `2 x 2` (or `2`) | Binning |
| `ScanMode` | `Normal` / `Subarray` | Subarray on / off |
| `HOffs` `HWidth` `VOffs` `VWidth` | pixels | Subarray position and size |
| `SoftBinning` | `4 x 2` (H x V; `2` means `2 x 2`) | Software binning, powers of two: H 1–64, V 1–16 (DCView extension) |
| `NrExposures` | `1` or more | Integration count (`CamParamSet(AI,NrExposures,100)`) |
| `ClearOnStart` | `1` / `0` | Clear on start of integration (0 = add to previous) |
| `CameraName` / `CameraInfo` | (Get only) | Model / model and serial number |

| `Dcam2SetupProp_name` | number or name of the value | Reads / writes a DCAM property by its name; see below |

`CamParamsList()` returns the list (the parameters above, followed by the DCAM properties of the camera as `Dcam2SetupProp_…`).

**Reading and writing DCAM properties** (written as in HiPic)

Every property in the list of the menu “Camera” → “Camera parameters…” can be read by its name.

```
CamParamGet(Setup,Dcam2SetupProp_InternalFrameInterval)  → 0,CamParamGet,0.0333
CamParamGet(Setup,Dcam2SetupProp_TriggerSource)          → 0,CamParamGet,INTERNAL
CamParamGet(Setup,Dcam2SetupProp_TimingReadoutTime)      → 0,CamParamGet,0.0332
```

- The name is the one in the “Name” column of that list. Upper / lower case, blanks and underscores are ignored
  (`INTERNAL FRAME INTERVAL` may be written `InternalFrameInterval` or `internal_frame_interval`).
- Properties whose values have names (modes) return that name, the others the number. Units are those of the “Unit” column (times in seconds).
- `DCam3SetupProp_…` and `DCam3AcqProp_…` work in the same way.
- A property the camera does not have gives code 2. The available names depend on the camera model.
- Reading is possible while recording.

Writing uses `CamParamSet`.

```
CamParamSet(Setup,Dcam2SetupProp_ReadoutSpeed,1)       → 0,CamParamSet
CamParamSet(Setup,Dcam2SetupProp_ReadoutSpeed,FAST)    → 0,CamParamSet
```

- The value is a number or the name of a value (mode properties; column “Meaning” of the list).
- The camera may round the value: read it back with `CamParamGet`.
- A value outside the range and an unknown value name give code 10.
- A property that cannot be written (not writable in the list) gives code 7.
- **Properties that DCView sets from its own controls cannot be written in this way** (code 7): exposure time, gain,
  binning, subarray, trigger (source, kind, polarity) and defect correction. Use `Exposure`, `Binning` … of the table
  above (a direct write would disagree with the window and be overwritten the next time the settings are applied).
- Not possible while a sequence is recorded (code 7). If the camera refuses the write during live, live is stopped
  for the write and started again.
- If a property changes the image size or the bit depth, DCView’s display (e.g. the saturation level) does not follow.
- Written values are not stored in the DCView settings file; what happens after a power cycle depends on the camera.

Changing trigger, binning or subarray stops and restarts live automatically. Not possible while recording (code 3).

### 4.4 Recording (sequence)

| Command | Meaning |
|---|---|
| `SeqParamSet(StoreTo,HD <individual files, all modes>)` | One file per frame; TIFF or IMG follows the extension of `FirstImgToStore` (`.tif` / `.img`). `TIF` and `IMG` are also accepted |
| `SeqParamSet(StoreTo,HD <streaming, LIVE only>)` | Record to HIS (`HIS` also accepted) |
| `SeqParamSet(StoreTo,RAM)` | Record into RAM |
| `SeqParamSet(FirstImgToStore,C:\data\run001.his)` | Folder, prefix, start number and digits (extension `.his` / `.tif` also selects the target; a HIS file gets exactly this name) |
| `SeqParamSet(NoOfLoops,100)` | Number of frames (0 = until stop; RAM needs 1 or more) |
| `SeqParamSet(DoAcquireWrap,1)` | RAM wrap-around |
| `SeqParamSet(SaveRoiOnly,1)` | Save only the selected ROI area (DCView extension; also applies to `ImgSave`) |
| `SeqStart()` | Start recording (`0,SeqStart` is returned at once; recording continues in the background) |
| `SeqStatus()` | `0,SeqStatus,idle` / `busy,Live Streaming` / `busy,Sequence Acquisition` / `busy,Save Sequence` / `busy,Analog Integration` |
| `SeqStop()` | Stop recording |
| `SeqParamGet(NumberOfSamples)` | Frames recorded (for RAM: frames in RAM) |
| `SeqSave(HIS,C:\data\ram001.his,0)` / `SeqSave(TIF,C:\data\ram001.tif,1)` / `SeqSave(IMG,C:\data\ram001.img,0)` | Save the RAM sequence (last argument: overwrite; returns at once, saving continues in the background) |
| `SeqDelete()` | Discard the RAM sequence |
| `SeqImgExist()` | `1` if a RAM sequence exists |
| `SeqParamSet(CurrentSample,i)` / `SeqParamGet(CurrentSample)` | Show RAM frame i |
| `SeqParamGet(StoreTo)` / `(FirstImgToStore)` / `(NoOfLoops)` | Current settings |
| `SeqParamsList()` | Parameter list |

- If files with the same names exist, `SeqStart` returns `7,SeqStart,file exists: …` (nothing is overwritten).
- `SeqStart` to RAM returns `7` while an unsaved RAM sequence exists; use `SeqSave` or `SeqDelete` first.
- When a recording ends (and “Stop live when recording ends” is on), live stops and `4,Sequence finished,…` is sent.

### 4.5 Images, ROIs and analysis

All coordinates are those of the displayed (= saved) image, after rotation / flips.

| Command | Meaning |
|---|---|
| `ImgSave(current,TIF,C:\data\one.tif,1)` | Save the displayed image. Types `TIF` / `TIFF` / `data2tiff` / `IMG`. Last argument: overwrite |
| `ImgDataGet(current,data)` | Sends the displayed image on the data port and returns `0,ImgDataGet,width,height,bytes_per_pixel,0` (normally 2, 4 for 32-bit integration results; little endian, top row first) |
| `ImgDataPointIntensityGet(current,x,y)` | Value at one point |
| `ImgRoiSet(current,index,type,x,y,dx,dy)` | Create / change an ROI. Index 0–9. Type: `0` delete, `1` point, `3` line (start and offset to end), `4` rectangle, `5` full-width rectangle, `6` full-height rectangle, `7` ellipse (DCView extension). Names (`Point`, `Line`, `Rect`, `Ellipse`, …) also accepted. A point needs no dx, dy: `ImgRoiSet(current,2,Point,512,384)`. Deleting needs no coordinates: `ImgRoiSet(current,2,0)`. Delete all: `ImgRoiSet(current,all,0)` (the short forms and `all` are DCView extensions) |
| `ImgRoiGet(current,index)` | `0,ImgRoiGet,4,100,100,200,150` (type,x,y,dx,dy) |
| `ImgRoiSelectedRoiSet(current,index)` / `ImgRoiSelectedRoiGet(current)` | Selected ROI |
| `ImgRoiListGet(current)` | Number of ROIs and their indices: `0,ImgRoiListGet,3,0,1,4` (3 ROIs: 0, 1, 4); `0,ImgRoiListGet,0` when there is none (DCView extension) |
| `ImgRoiAnalyze(current,index,type)` | Statistics of an existing ROI (the values of the ROI statistics tab; DCView extension). Type: `mean` `sd` `count` (sum) `min` `max` → `value,pixels`; `maxpos` → `max,pixels,x,y` (not for a line); `all` → `mean,sd,min,max,sum,pixels`. A point gives the value of its pixel (1 pixel), a line the area of its line width. Index may be `selected`. Code 10 if the ROI does not exist or lies outside the image |
| `ImgAnalyze(current,type,shape,x,y,dx,dy)` | Analysis in an area. Type: `mean` `sd` `count` (sum) `min` `max` → `value,pixels`; `maxpos` → `max,pixels,x,y`. Shape: `0` rectangle, `1` ellipse |
| `ImgCentroidGet(current)` / `ImgCentroidGet(current,threshold)` | Centre of gravity of the whole displayed image (intensity-weighted centre; DCView extension): `0,ImgCentroidGet,x,y,sum of weights,pixels used`. x, y are pixel indices with 3 decimals (the centre of a pixel is a whole number, as for `ImgDataPointIntensityGet` and `maxpos`). With a threshold (default 0) the weight of a pixel is “value − threshold” and pixels at or below it are not used. **A background pulls the centre towards the middle of the image**: give a threshold a little above the background. Code 9 if no pixel has a weight. For an area use `ImgAnalyze(current,centroid,shape,x,y,dx,dy[,threshold])`, for an existing ROI `ImgRoiAnalyze(current,index,centroid[,threshold])` (rectangle, ellipse, point; not a line) |
| `LutSetAuto()` | Auto contrast (once) |
| `DispParamSet(Rotation,90)` / `DispParamSet(FlipH,1)` / `DispParamSet(FlipV,0)` / `DispParamGet(…)` | Image orientation (DCView extension; also applied to saving) |
| `DispParamSet(ShowRoi,0)` / `DispParamSet(ShowRoi,1)` / `DispParamGet(ShowRoi)` | Hide / show the ROIs on the image (DCView extension). Hidden ROIs can still be created, read and analysed. Creating an ROI by remote does not change this setting |

## 5. Examples

### 5.1 Change exposure and record 100 TIFF frames

```
CamParamSet(Live,Exposure,20ms)          → 0,CamParamSet
SeqParamSet(StoreTo,HD <individual files, all modes>)
SeqParamSet(FirstImgToStore,D:\data\sample001.tif)
SeqParamSet(NoOfLoops,100)
SeqStart()                                → 0,SeqStart
                                          ← 4,Sequence finished,100,0
SeqStatus()                               → 0,SeqStatus,idle
```

### 5.2 External trigger, record to HIS

```
CamParamSet(Setup,TimingMode,External timing)
CamParamSet(Setup,TriggerMode,Edge trigger)
CamParamSet(Setup,TriggerPolarity,pos.)
SeqParamSet(FirstImgToStore,D:\data\scan001.his)
SeqParamSet(NoOfLoops,1800)
SeqStart()
poll AsyncCommandStatus() until 1,0,1,SeqStart   (the camera now waits for triggers)
  … send triggers …
poll SeqStatus() until idle
CamParamSet(Setup,TimingMode,Internal timing)
```

### 5.3 Record into RAM, then save

```
SeqParamSet(StoreTo,RAM)
SeqParamSet(NoOfLoops,500)
SeqStart()             ← 4,Sequence finished,500,0
SeqSave(HIS,D:\data\ram001.his,0)
poll SeqStatus() until idle   ← 4,Save finished,500,0
SeqDelete()
```

### 5.4 Integrate and receive the image

```
CamParamSet(AI,NrExposures,50)
AcqStart(AI)
poll AcqStatus() until idle
ImgDataGet(current,data)   → 0,ImgDataGet,1920,1200,4,0   (1920×1200×4 bytes on the data port)
```

## 6. Trying commands (remote_client.py)

An interactive client is included:

```
cd C:\tools\DCView
py remote_client.py                 (exe version: remote_client.exe)
py remote_client.py 192.168.1.20    (connect to DCView on another PC)
```

Type a command after `>` and press Enter. `help` lists examples, `quit` exits.
Images received with `ImgDataGet(current,data)` are saved as `remote_image.tif`.

## 7. Python example

```python
import socket

class DCView:
    def __init__(self, host="127.0.0.1", port=1001):
        self.s = socket.create_connection((host, port))
        self.f = self.s.makefile("rb")
        self._line()                                  # "RemoteEx Ready"

    def _line(self):
        b = b""
        while (c := self.f.read(1)) not in (b"\r", b""):
            b += c
        return b.decode()

    def cmd(self, text):
        self.s.sendall((text + "\r").encode())
        while True:
            r = self._line()
            if not r.startswith("4,"):                # skip unsolicited messages
                code, *rest = r.split(",")
                if code != "0":
                    raise RuntimeError(r)
                return rest[1:]                       # values after the command name

cam = DCView()
cam.cmd("CamParamSet(Live,Exposure,20ms)")
cam.cmd(r"SeqParamSet(FirstImgToStore,D:\data\test001.tif)")
cam.cmd("SeqParamSet(NoOfLoops,100)")
cam.cmd("SeqStart()")
import time
while cam.cmd("SeqStatus()")[0] != "idle":
    time.sleep(0.2)
```

### 7.1 Script for recording several HIS files in a row (remote_his_series.py)

The bundled `remote_his_series.py` repeats the following for each file (Python standard library only; exe version: `remote_his_series.exe`).

1. Set the storage to HIS and set the file name
2. Switch to the internal trigger and wait (default 10 s)
3. Switch to the external trigger and wait (default 10 s)
4. Start recording (`SeqStart`; waits until the camera is waiting for triggers)
5. End of recording (when `--frames` frames are reached, or stopped after `--duration` seconds)

```
py remote_his_series.py D:\data\scan --count 5 --frames 1800
      -> D:\data\scan001.his ... scan005.his (1800 frames each)
py remote_his_series.py D:\data\scan --count 3 --start 10 --duration 30
      -> scan010.his ... scan012.his (stopped 30 s after the start)
py remote_his_series.py --files D:\data\a.his D:\data\b.his --frames 100
      -> file names given one by one
```

| Option | Meaning |
|---|---|
| `--count` `--start` `--digits` | Number of files, first number, digits of the number (default 1, 1, 3) |
| `--files` | File names one by one (`.his` may be omitted) |
| `--frames` | Frames per file; the recording ends by itself |
| `--duration` | Stop this many seconds after the start (with `--frames`, whichever comes first) |
| `--wait-internal` `--wait-external` | Wait after switching to the internal / external trigger [s] |
| `--timeout` | With `--frames` only: stop and exit with an error if not finished in this many seconds (0 = wait forever) |
| `--keep-external` | Do not switch back to the internal trigger at the end |
| `--host` `--port` | Where to connect (default 127.0.0.1, 1001) |

If a file of the same name already exists, `SeqStart` returns code 7 and the script ends there. Ctrl+C stops the recording and exits.

## 8. Notes

- A response is sent after the command has been processed. Camera setting changes can take a few hundred ms.
- `SeqStart` and `SeqSave` return as soon as they have started. Check completion with `SeqStatus()` or the `4,…` messages.
- `ImgDataGet` returns code 9 when the data port is not connected. Read all data before sending the next command.
- Images are in the displayed orientation (after rotation / flips).

### 8.1 Communication log files

The communication can be recorded in files. Tick “Save the communication log to files (one per day)” in the Remote tab
or send `RemoteLogSet(1)` (off: the same check box or `RemoteLogSet(0)`). The state of the check box is saved in the
settings and used again at the next start.

- The files are in the folder `log` next to DCView.exe (created if missing), one file per day: `remote_YYYYMMDD.log`
  (e.g. `log\remote_20261218.log`). When the date changes, the next line goes to a new file. Lines of the same day are appended.
- One entry per line: date and time (with milliseconds), then the address and port of the client. `>` is a received
  command, `<` a response.

```
2026-12-18 14:05:26.100 log on (remote command)
2026-12-18 14:05:26.101 127.0.0.1:53591 < 0,RemoteLogSet
2026-12-18 14:05:26.917 127.0.0.1:53591 > SeqStart()
2026-12-18 14:05:26.942 127.0.0.1:53591 < 0,SeqStart
2026-12-18 14:05:26.991 all (1) < 4,Sequence finished,3,0
2026-12-18 14:05:27.311 127.0.0.1:53591 > ImgDataGet(current,data)
2026-12-18 14:05:27.330 data port: 4608000 bytes to 1 client(s)
2026-12-18 14:05:27.330 127.0.0.1:53591 < 0,ImgDataGet,1920,1200,2,0
2026-12-18 14:05:27.640 127.0.0.1:53591 > RemoteLogSet(0)
2026-12-18 14:05:27.657 log off (remote command)
```

- Recorded: commands and responses, messages from DCView (`all (number of clients) < 4,…`), the number of bytes sent to
  the data port (not the image itself), connections, disconnections and refused connections, start and stop of the
  server, log on / off (by `GUI` or `remote command`).
- The command line of `RemoteLogSet(1)` itself is not recorded (the log starts with its response); for `RemoteLogSet(0)`
  the line `log off` takes the place of the response.
- Polling the status at short intervals makes the log large (2 lines, about 130 bytes per query). Old files are not deleted automatically.
- If the folder cannot be written, the log switches off and an error is shown (`RemoteLogSet(1)` returns code 7).

## 9. Differences from HiPic RemoteEx

| Item | DCView |
|---|---|
| `Appinfo(type)` | Returns `DCView`. Set `remote_appinfo` to `HiPic` for old clients that require it |
| RAM sequences | `SeqSave` saves DCView's RAM recording; there is no sequence window |
| Storage | `RAM`, `HD <streaming…>` (HIS), `HD <individual files…>` (TIFF or IMG sequence). No DCIMG |
| Acquisition modes | `Live`, `Acquire`, `SingleLive`, `AI`. No photon counting (`PC`) |
| Extensions | `DispParamSet/Get`, `AcqParamSet(MeanInAI)`, `CamParamSet(…,SoftBinning,…)`, `SeqParamSet(SaveRoiOnly,…)`, ROI type 7 (ellipse) |
| Not supported | Corrections (background, shading), detailed LUT settings, macros, other commands (code 2 is returned) |
