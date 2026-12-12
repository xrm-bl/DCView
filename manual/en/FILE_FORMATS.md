# DCView File Formats

## 1. Orientation and values

- Images are saved as displayed (software binning → rotation → flips → ROI crop).
  These settings are recorded in `_info.json`.
- Normal frames are 16-bit unsigned integers (ORCA-spark: 12-bit values, 0–4095).
- Analog integration results are 32-bit unsigned integers (16-bit if selected).
- Everything is little endian and uncompressed.

## 2. TIFF sequence

- One file per frame, grayscale, uncompressed. Opens in ImageJ / Fiji, HiPic, Python (tifffile), etc.
- Names follow the name pattern. The default matches HiPic's TIFF sequence: `prefix + 3-digit number + .tif`
  (`image001.tif, image002.tif …`; from the 1000th frame the number gets longer: `image1000.tif`).
- Pattern syntax: `{prefix}` is the prefix, `{num}` the number; `{num:04d}` gives 4 digits with zero padding.

## 3. HIS (HiPic sequence)

Format of the HiPic manual appendix “HIS image sequence file”: all frames in one file, each frame consisting of
a 64-byte header, a comment and the image data.

| Bytes | Type | Contents |
|---|---|---|
| 0–1 | char[2] | `IM` |
| 2–3 | uint16 | Comment length (first frame only; 0 afterwards) |
| 4–5 | uint16 | Width |
| 6–7 | uint16 | Height |
| 8–9 | uint16 | X offset (subarray; 0 with software binning, rotation, flips or ROI crop) |
| 10–11 | uint16 | Y offset |
| 12–13 | uint16 | File type (1 = 8-bit, 2 = 16-bit, 3 = 32-bit) |
| 14–17 | int32 | Number of images (first header only; written when recording ends; 0 afterwards) |
| 18–21 | — | 0 |
| 22–29 | double | Time stamp (camera time, seconds) |
| 30–33 | int32 | Marker (0) |
| 34–63 | — | Reserved (0) |
| 64– | char[] | Comment (HiPic status string, UTF-8) |
| then | uint16 / uint32 | Image data (width × height, top row first) |

The comment has the HiPic sections `[Application]` `[Camera]` `[Acquisition]` `[DisplayLUT]` `[Scaling]` `[Comment]`
with date and time, exposure, binning, subarray, trigger, camera model, etc.

Reading in Python:

```python
from dcview.hisfile import read_his
frames, timestamps, comment = read_his("image001.his")   # frames: (n, height, width)
```

## 4. ITEX IMG (single image, IMG sequence)

HiPic's single-image format (“Save current image”, `ImgSave(current,IMG,…)`, target “IMG sequence”, RAM “Save as IMG seq.”;
an IMG sequence writes one such file per frame):
a 64-byte header (`IM`, comment length, width, height, offsets, type 2 = 16-bit / 3 = 32-bit),
the comment (status string) and the image data. The subarray offsets are 0 when the image is rotated, flipped, cropped or software-binned (as in HIS).

## 5. `_log.csv` (per recording)

TIFF / IMG sequence: `<first file name>_log.csv` (e.g. `image001_log.csv`); HIS: `<file name>_log.csv`.

```
file,frame,time_ms,framestamp          ← TIFF sequence (no file column for HIS)
image001.tif,0,0.000,0
image002.tif,1,15.408,1
```

| Column | Contents |
|---|---|
| file | File name (TIFF and IMG sequences only) |
| frame | Running number, 0 for the first frame |
| time_ms | Time since the first frame [ms] (camera time stamp, 3 decimals) |
| framestamp | Camera frame counter relative to the first frame; a jump larger than 1 means lost frames |

## 6. `_info.json` (per recording)

| Key | Contents |
|---|---|
| camera, serial | Model and serial number |
| exposure_s, gain, binning, subarray | Exposure [s], gain, binning, subarray (x, y, width, height; null if off) |
| trigger, trigger_positive | Trigger type, polarity (true = positive) |
| width, height | Width and height of the saved images (after orientation) |
| soft_binning | Software binning [H, V] |
| rotation, flip_h, flip_v | Orientation (clockwise rotation, horizontal flip, vertical flip) |
| roi_crop | Crop area when saving only the ROI [x, y, width, height] (coordinates after binning / orientation); null for full images |
| background | Background subtraction settings: `file` (background image), `subtract_on_display` (was it subtracted on screen), `offset`, `applied_to_saved_data` (always false for sequences = raw data) |
| camera_properties | Every property of the camera at the start of the recording; each entry has `id` (hex), `name`, `value` and, if any, `text` (meaning of the value) and `unit` |
| format | `TIFF` / `HIS` |
| first_file, last_file | First and last file names |
| frames_written | Frames written |
| his_write_mode | How the HIS file was written (`unbuffered` past the file cache / `parallel` / `simple` one by one) |
| frames_dropped_queue | Frames discarded because writing could not keep up (normally 0) |
| buffer_frames | Size of the write buffer (frames) |
| buffer_peak_frames / buffer_peak_gb | Largest number (and size) of frames waiting to be written |
| framestamp_gaps | Number of jumps in framestamp (indicator of lost frames) |
| started | Start of recording (PC clock) |
| first_frame_timestamp_s, first_framestamp | Camera time stamp [s] and framestamp of the first frame (reference of `_log.csv`) |
| source, ram_wrap | Only when saved from RAM (`RAM`, wrap-around on / off) |

## 7. Profiles (.prf / .csv)

“Save profile…” writes HiPic profile format (.prf) or CSV.

- .prf: 5 header lines starting with `;` (format name, software, ROI coordinates x1,y1,x2,y2,
  number of points and type [1 = line, 2 = integrated horizontally, 3 = integrated vertically], units),
  followed by `position,value` lines.
- .csv: first line `x,value`, then `position,value`.

## 8. Settings file (dcview_settings.json)

JSON file in the DCView folder (exe version: next to DCView.exe).
See [User manual chapter 11](MANUAL.md#11-settings-file).
