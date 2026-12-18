# DCView User Manual

DCView is a viewer and recorder for Hamamatsu DCAM-API cameras.
Operation, file formats and remote control follow HiPic.

- Installation: [INSTALL.md](INSTALL.md)
- Remote commands: [REMOTE_COMMANDS.md](REMOTE_COMMANDS.md)
- File formats: [FILE_FORMATS.md](FILE_FORMATS.md)

---

## 1. Start and camera selection

Start with `DCView.bat` (exe version: `DCView.exe`).

- With one camera, it opens directly.
- With several cameras, a list with model and serial number appears. Select one and press OK (or double-click).
  The camera used last time is preselected.
- If no camera is found, a message asks you to check the connection, power and DCAM-API, and DCView exits.

## 2. Screen layout

```
┌──────────────────────────────────────────┬────────────────────┐
│ Histogram / LUT       Lower Upper Auto …  │ [Live][Acquire][Integrate][Software trigger] │
│                                          │ Tabs: Camera / Display-ROI / Save / Remote  │
│            Image (with scroll bars)       │                    │
│                                          │                    │
│ Cursor: X Y I   ROI: …   Zoom  Fit  1:1   │                    │
├──────────────────────────────────────────┤                    │
│ Tabs: Profile / ROI statistics            │ Status (fps, size, min/mean/max …) │
└──────────────────────────────────────────┴────────────────────┘
```

Drag the border between image and profile to change their heights. Menus: “Language / 言語”, “View” and “Help”.

**Zone colours**: “View” → “Zone colours…” sets the background of the histogram (LUT), the image background, the information line below the image (cursor, zoom), the profile / ROI statistics, the control panel and the status box separately. Choose a scheme (“Pale (standard)” = default, “Pale (grey)”, “No colours”) or click a colour to pick it. Changes show at once and are saved in the settings.

## 3. Basic acquisition

| Button | Action |
|---|---|
| Start / Stop live | Continuous acquisition and display |
| Acquire | Acquire one frame and stop (HiPic Acquire) |
| Integrate | Add up the set number of frames into one image (analog integration, chapter 5) |
| Software trigger | Sends one trigger when the trigger source is “Software” |

The live display updates as fast as the PC can draw (frames are skipped on a slow PC).
**Recording and integration always use every frame; skipped display frames do not affect saved data.**

## 4. Camera settings (Camera tab)

**Applied immediately** (also during live)

- Exposure [ms] (ORCA-spark: 0.026 ms to 10 s; rounded to the camera step and the actual value is shown)
- Gain (CONTRAST GAIN 0–240)
- Defect pixel correction
- **Software binning** (H 1 / 2 / 4 / 8 / 16 / 32 / 64 × V 1 / 2 / 4 / 8 / 16): DCView **sums** pixel values. H and V are chosen separately
  (e.g. 4 × 1, 64 × 2). Remainder pixels at the edges are dropped; sums above 65535 are clipped at 65535
  (12-bit values are not clipped up to 16 pixels, e.g. 4 × 4). Applied to display and saving.
  Combined with camera binning (below) the factors multiply. A running recording keeps the setting it started with

**Applied at once** (live is stopped and restarted automatically; not possible while recording)

- Binning (only values supported by the camera; ORCA-spark: 1×1 / 2×2)
- Trigger: internal / external (edge) / external (level) / external (sync readout) / software
- Trigger polarity: positive (rising) / negative (falling)
- Ticking or unticking “Use subarray”

**Applied with “Apply subarray values”**

- Subarray X, Y, width, height (ORCA-spark: steps of 2 pixels). The numbers are sent together when you press the
  button, so the camera is not restarted while you are still typing. While there are unapplied changes the button turns
  blue and reads “(changes not applied yet)”. The button works only when “Use subarray” is ticked (ticking it uses the
  current values).
- “Use selected rectangle ROI as subarray” fills the values from a drawn rectangle ROI (without rotation / flip)

## 5. Analog integration

Set it up in “Analog integration” at the bottom of the Camera tab and start with the “Integrate” button.

| Setting | Meaning |
|---|---|
| No. of exposures | Number of frames added (HiPic # of Exposures) |
| Create 32-bit image | On: 32-bit; off: 16-bit (clipped at 65535) |
| Clear on start | Off: add to the previous integration result |
| Output the average (16-bit) | Average instead of sum (DCView extension) |

- While running the button shows “Integrating 12 / 100”; pressing it aborts and shows the partial result.
- When finished, live stops and the result is shown. Pixels saturated in any frame are shown in red.
- Save the result with “Save current image” in the Save tab as TIFF (32-bit possible) or IMG.

## 6. Display

### Histogram / LUT (above the image)

- Drag the triangles at both ends, or type “Lower” and “Upper”, to set the contrast (independent limits).
- “Auto”: fit to the 0.5–99.5 % range on every frame (turned off when you adjust manually).
- “Once”: auto-adjust once. “Full”: 0–4095. “Min–max”: minimum to maximum of the current frame.

### Information line (below the image)

- **Cursor**: X, Y and intensity at the mouse position (updated during live).
- **ROI**: coordinates of the selected ROI (X1, Y1, X2, Y2, width, height; for a line also length and angle)
  and its mean value.

### Zoom and pan

- Mouse wheel zooms, dragging pans.
- When the zoomed image is larger than the view, the horizontal and vertical scroll bars become active
  (the view stays inside the image).
- “Zoom” shows the current zoom (100 % = one image pixel per screen pixel). Choose a value or type one and press Enter.
- “Fit”: whole image. “1:1”: 100 %.

### Image orientation (Display / ROI tab)

- Rotation (0 / 90 / 180 / 270°, clockwise), flip horizontal, flip vertical.
- **Applied to both display and saving** (rotation first, then flips). Recording uses the orientation at its start,
  and `_info.json` records rotation / flip_h / flip_v. Images already in RAM keep their orientation.

### Saturation

With “Show saturated pixels (≥4095) in red” on, saturated pixels are overlaid in red,
and the number of saturated pixels follows min / mean / max in the status box.
Saturation is judged on the camera pixel values (before software binning or integration).
In addition, pixels whose sum was clipped at 65535 by software binning or 16-bit integration are shown in red and
counted as saturated (the camera pixels may be below their limit, but the sum is not correct).

With “Show pixels above the display limit in yellow” on, pixels larger than the upper limit of the histogram / LUT
are overlaid in yellow (as in HiPic; e.g. with a display range of 100–1002 a pixel of value 1010 is yellow).
Saturated pixels stay red. The overlay follows the upper limit at once. With “Auto” on, the top 0.5 % of the pixels
are yellow. This affects the display only, not the saved data.

**When the image is shown smaller than 100 %**: only every k-th pixel is drawn (e.g. every third at 1/3 size; this keeps
the display fast). The skipped pixels are not visible, but red and yellow are judged on all pixels: a screen pixel is
coloured if any of its image pixels is marked. Statistics, profiles, the value at the cursor and saved data always
use all pixels.

### Cross-hair and scale bar (Display / ROI tab)

- **Show cross-hair**: a vertical and a horizontal line over the image, at first at the image centre. Drag a line to
  move it (each line separately). The number at the end of a line is its position in pixels. “Back to centre” resets
  them. The position is saved in the settings; if it falls outside the image after a size change, the lines go back
  to the centre.
- **Pixel size**: size of one camera pixel (without binning) at the sample, in µm. 0 means “not set”.
  The factors of the camera binning and the software binning are applied automatically.
- **Scale bar**: a bar of a round length (at most about a fifth of the visible width) with its length, at the bottom
  right of the image. It follows the zoom. It is not shown while the pixel size is not set. It uses the horizontal
  pixel size (with different horizontal / vertical software binning it does not apply to the vertical direction).
- Cross-hair and scale bar are display only; they are not part of saved data.

### Background subtraction (“Display / ROI” tab)

Subtracts a background image (e.g. a dark image) from the displayed image: image + offset − background;
values below 0 become 0.

1. Choose the background image file with “…” (TIFF or HiPic ITEX .img, 8 / 16 / 32-bit integers, one image).
   Choosing a file switches the subtraction on.
2. “Subtract the background image (below 0 becomes 0)” switches it on and off. While it is on, the line below
   the image shows “Background subtracted”.

- **Making a background image**: with the light off, record with the same settings as the measurement (exposure
  time, gain, binning, subarray, software binning, rotation / flips) and store it with “Save current image”.
  A single-frame background raises the noise by about 1.4 times, so a background made with the integration option
  “Output the average (16-bit)” is recommended. An integration *sum* has values multiplied by the number of frames
  and cannot be used as a background (a warning is shown).
- **Size**: the background must have the same pixel size as the displayed image (after software binning and
  rotation). If not, nothing is subtracted and a red note says so; the subtraction resumes when binning or
  subarray are set back.
- **Where it applies**: image, histogram, statistics, ROIs, profiles, cursor value and “Save current image” use the
  subtracted values. **Sequences (TIFF / HIS / IMG sequence, RAM) are stored as raw data**; the background file
  name and the on / off state are written to `_info.json`.
- **Red saturation overlay**: judged on the raw data before the subtraction. The yellow overlay uses the
  subtracted values.
- **Offset**: a constant added during the subtraction (default 0). In dark areas only the negative side of the
  noise is cut at 0, which shifts the mean upwards; for mean values or profiles of dark areas enter a value larger
  than the noise (e.g. 100).
- **Integration**: “background × number of frames” is subtracted once from the sum (the background once when the
  average is output), so the clipping at 0 happens only once.
- For an IMG background, which contains its exposure time, a warning is shown when the current exposure time
  differs. TIFF files saved by DCView contain no conditions, so this cannot be checked for them.
- File name, on / off and offset are stored in the settings and restored at the next start.

### Camera parameters (menu “Camera”)

“Camera” → “Camera parameters…” opens a window listing every property of the camera (as listed by DCAM-API).
It can be opened during live view and recording.

- Top: vendor, model, serial number, bus, versions of camera, driver and DCAM-API
- Table: name, value, meaning (e.g. “ON”, “INTERNAL” for modes), unit, min, max, step, default, access (R / W), type, ID
- “Filter” shows only the rows whose name contains the text. “Refresh” reads the current values again.
- **Display only: values cannot be changed here.**
- “Save…” stores the list as CSV (UTF-8, opens in Excel) or JSON; “Copy to clipboard” lets you paste it into a
  spreadsheet. The file also contains the time, the DCView version and DCView's own settings (software binning,
  rotation / flips, background subtraction, …).
- With every sequence the same list (name, value, unit) is written to `camera_properties` in `_info.json`.
- For properties with one value per channel or view (marked `[ ]` after the name) only the first value is listed.

## 7. ROIs and profiles

- Press “Rectangle”, “Ellipse” or “Line” in the Display / ROI tab and drag on the image. Up to 10 ROIs (numbers 0–9).
  Drag **with Shift held** for a square or circle (same number of pixels in width and height; Shift may also be pressed during the drag).
- **Point**: press “Point” and **click** on the image to put a point ROI on that pixel. It is drawn as a cross (+)
  with its number; the cross keeps its size on the screen at any zoom (the middle is left open so that the pixel stays
  visible). Drag it to move it pixel by pixel, or type X1 / Y1. The value of the pixel is shown in the information line
  below the image and as “Mean” in the ROI statistics tab (pixel count 1). A point has no profile and cannot be used
  for “Save ROI area only”.
- Click to select, drag the handles (◇) to resize, drag to move. Delete key or “Delete selected ROI”; “Delete all”.
- **Show ROIs**: when off, all ROIs (outlines and numbers) are hidden on the image. Statistics and profile go on.
  Drawing a new ROI switches it on again. This setting is not saved (ROIs are shown at start-up).
- Handles of rectangles and ellipses:
  - **Middle of each side** (on an ellipse: its top, bottom, left and right points): top / bottom change only the
    height, left / right only the width; the opposite side stays where it is.
  - **Corners** (top left, bottom right): width and height together; the opposite corner stays.
  - The diagonal handle of an ellipse: size around the centre.
- ROI coordinates are those of the displayed (= saved) image.
- **Showing and typing coordinates**: an ROI is given as X1, Y1, X2, Y2, width, height. Rectangle / ellipse: X1, Y1 is the
  top left pixel and X2, Y2 the bottom right pixel (the last pixel inside; X2 = X1 + width − 1). Line: X1, Y1 is the start,
  X2, Y2 the end, width / height are X2 − X1 and Y2 − Y1.
  The six boxes in the ROI group of the Display / ROI tab show the selected ROI. Type a value and press **Enter** to change it.
  - **X1, Y1, X2, Y2**: only that side (end point of a line) moves; the other three values stay, width / height change.
  - **Width, height**: X1, Y1 stay and X2, Y2 change.
  - An X2 smaller than X1 swaps left and right (same for Y). Leaving a box without pressing Enter changes nothing.
- **Profile** tab: profile of the selected ROI.
  Line: values along the line. Rectangle / ellipse: “Horizontal (mean per column)” or “Vertical (mean per row)”.
  **Line width**: “Line width” in the ROI box of the Display / ROI tab sets the width (pixels) of a line ROI. The
  profile is the mean over that many pixels across the line, which reduces noise (1 = values on the line only).
  From a width of 2 the area is outlined with a dashed frame on the image. The ROI statistics use the same area.
  The value applies to the selected line and to lines drawn afterwards; each line keeps its own width.
  “Save profile…” writes HiPic profile format (.prf) or CSV.
  **Peak and FWHM**: above the plot, the position and value of the maximum of the profile and its full width at half
  maximum. The half level is midway between the minimum and the maximum of the profile; the width is taken between the
  linearly interpolated crossings on both sides of the peak and drawn as a red dashed line. With a pixel size set it is
  also given in µm. “-” if the profile does not fall to the half level inside the ROI. As the minimum is the baseline,
  take it as a guide when the background is tilted or noisy. Widths of dips are not evaluated.
  **Two cursors**: when on (default), the plot shows two vertical cursor lines. Drag them; the position is written on
  each line. Peak and FWHM are taken **only between the two cursors** (maximum, minimum and half level of that part).
  Use them when there are several peaks or to leave out the background at the ends. The cursor positions and their
  distance are shown above the plot. “Reset cursors” puts them back near the two ends of the profile (at 10 % and
  90 %); selecting another ROI or changing the direction does the same. When off, the whole profile is used.
  A saved profile is always the whole profile.
  **Auto intensity axis**: on (default), the vertical axis follows the data. Off keeps the range shown at that
  moment; Lower / Upper set it as numbers. Zooming or dragging the vertical axis with the mouse also fixes it; the
  “A” button at the bottom left of the plot makes it automatic again. The setting is saved on exit.
- **ROI statistics** tab: coordinates (X1, Y1, X2, Y2, width, height), mean, SD, min, max, sum and pixel count of each ROI (click a row to select that ROI).

## 8. Saving (Save tab)

### Store to

| Target | Contents |
|---|---|
| TIFF sequence | One file per frame (16-bit, uncompressed), default names `NAME0001.tif, NAME0002.tif …` |
| IMG sequence | One HiPic ITEX file per frame (.img, with status string), default names `NAME0001.img …` |
| HIS streaming | All frames in one HIS file (same as HiPic HD streaming) |
| RAM | Acquire into memory, review, then save as TIFF sequence or HIS |

### File names

- Set by folder, prefix, start number and name pattern. The first and last names are shown.
- Each storage target keeps its own name pattern; changing “Store to” also switches the pattern field.

  | Target | Default pattern | Example (prefix image) |
  |---|---|---|
  | TIFF sequence, RAM | `{prefix}{num:04d}.tif` | `image0001.tif` |
  | IMG sequence | `{prefix}{num:04d}.img` | `image0001.img` |
  | HIS | `{prefix}.his` | `image.his` |

  `{num:03d}` gives the 3 digits of HiPic (`image001.tif`). HIS files can also be numbered, e.g. `{prefix}{num:03d}.his`.
  “Default” next to the pattern restores the default of the current target.
- If the pattern cannot be used (no `{num}`, a name that is only an extension, …) the example line turns red with the reason and recording does not start.
  A stored pattern that cannot be used is reset to the default at start-up.
- When a RAM sequence is saved as IMG or HIS, the IMG or HIS pattern is used.
- IMG and HIS files always get `.img` / `.his`. A TIFF or IMG pattern without `{num}` would give every file the same name, so recording does not start.
- The start number does not change after recording. Recording again uses the same names, so you are asked before overwriting (remote `SeqStart` does not overwrite and returns `7,SeqStart,file exists: …`). Change the start number or prefix before the next recording.
- If files with the same names exist, you are asked before overwriting.

### Recording

- Enter “Frames” and press “Record”. 0 means “until stop” (TIFF, IMG and HIS only). While recording the button reads “Abort”.
- Progress is shown as frame counts: “Acquired 37 / 100” → “Written 90 / 100” if writing is still going on → “Saved 100 / 100”.
- “Save only the selected ROI area”: crops to the selected rectangle ROI (bounding box for an ellipse).
  Applies to recording (TIFF / IMG / HIS), saving from RAM, saving the current image and integration results.
  Recording does not start with a line ROI or no ROI selected. Recording uses the ROI at its start; saving from RAM uses
  the ROI at the time of saving (RAM keeps full frames, so the area can be chosen after reviewing)
- “Stop live when recording ends” (default on): when the set number of frames is reached or recording is aborted,
  live stops with the last frame on screen.
- Every recording writes `_log.csv` (frame number, elapsed time [ms], framestamp; the first frame is 0) and
  `_info.json` (settings, lost frames, …). See [FILE_FORMATS.md](FILE_FORMATS.md).

### RAM recording

1. Set “Store to” to “RAM” and enter the number of frames. The memory needed and the free memory are shown
   (recording does not start unless 1 GB stays free). A full ORCA-spark frame is about 4.6 MB.
2. Press “Record”.
3. Review frame by frame with the slider in “RAM sequence” (the time of each frame is shown).
4. “Save as TIFF seq.” / “Save as IMG seq.” / “Save as HIS”, or “Discard”. The folder and names above are used.

- “Wrap-around”: keep acquiring until stopped and keep only the latest “Frames” images (to catch what happened just before).
- You are asked for confirmation before an unsaved RAM sequence is discarded by a new recording or by quitting.

### Save current image

Saves the displayed image (latest live frame, RAM frame or integration result) as TIFF or HiPic ITEX (.img).
With the background subtraction on, the subtracted image is saved as displayed (status `BacksubCorr=1` in .img files).

### Write buffer (main memory)

When recording a TIFF or IMG sequence or HIS, frames are first kept in main memory and then written. If the disk is
temporarily slow (virus scan, other writes), frames collect here and are written when the disk catches up.
Set it in “Write buffer (main memory)” in the Save tab.

- **Share of free memory** (default 80 %): up to this share of the memory that is free when recording starts is used.
  2 GB are always left for Windows and other programs.
- **Prepare memory ahead (recommended)**: about 2 s of memory is prepared in advance and more is added in the
  background, little by little, as frames pile up (up to the share above). If nothing piles up, only a few seconds of
  memory are used. If off, memory is taken at the moment it is needed, which can lose frames with fast cameras.
  Preparing stops if free memory falls below 2 GB. (Earlier versions prepared the whole buffer at start; preparing
  tens of GB loaded the PC so much that writing could fall behind.)
- The buffer holds the original frames, before software binning, rotation and cropping (done on the writing side):
  even when the saved data is small, each waiting frame uses the memory of a full frame.
- When not recording, an estimate is shown: “Free … GB → … GB (… frames), lasts about … s if writing stalls”
  (seconds from the live frame rate).
- While recording: “Waiting N / M frames” (frames waiting to be written / buffer size), the peak and the memory prepared. The text turns
  orange above one half and red above 90 %. If it stays red, the disk is too slow for the frame rate.
- The memory is released as soon as recording ends. The peak is kept in `_info.json`
  (`buffer_peak_frames`, `buffer_peak_gb`).
- Frames that arrive while the buffer is full are lost (visible as framestamp jumps in `_log.csv`).
- RAM capture does not use this setting; it prepares memory for all frames before it starts.

### Recording with fast cameras (ORCA-Fire and other CoaXPress cameras)

The acquisition thread only copies frames out of the camera buffer; binning, rotation, cropping and writing run in
separate threads in parallel. The camera ring buffer holds about 2 s of frames (up to 4 GB).
In a test simulating ORCA-Fire full frames (4432 × 2368, 115 frames/s, about 2.4 GB/s), HIS, RAM and integration
recorded without lost frames (not yet confirmed with the real camera).

- **Use HIS or RAM.** A TIFF sequence creates one file per frame, which adds file system load.
- Save to an NVMe SSD that sustains 2.5 GB/s or more (not the system drive).
- On a network drive, prefer HIS: there it is written with several writes at a time (`his_write_mode` = `auto`),
  which is faster than one by one. If it is still not enough, record to a local NVMe SSD and move the files afterwards.
- Excluding the data folder from real-time virus scanning (e.g. Windows Defender) makes writing steadier.
- RAM recording prepares its memory before starting, so large frame counts take a few seconds to start.
- If frames are lost, increase the write-buffer share or `ring_buffer_s` (chapter 11).
- See also Hamamatsu's “PC Recommendations” (e.g. disabling CPU power saving).

## 9. Remote control (Remote tab)

DCView can be controlled with HiPic RemoteEx-compatible commands. See [REMOTE_COMMANDS.md](REMOTE_COMMANDS.md).

| Item | Meaning |
|---|---|
| Enable RemoteEx-compatible server | Start listening |
| Command port / data port | Default 1001 / 1002 |
| Accept from | “This PC only” (default) or “All networks” |
| Allowed IPs | With “All networks”: client addresses allowed (comma separated, `*` allowed; empty = any) |
| Save the communication log to files (one per day) | Records the communication in `log\remote_YYYYMMDD.log` in the folder of DCView.exe (one file per day). Also switched by the remote command `RemoteLogSet(1/0)`. See section 8.1 of REMOTE_COMMANDS.md |
| Communication log | Received commands and responses |

**There is no authentication. Use only on a trusted network.**

## 10. Language

Choose Japanese / English in the menu “Language / 言語”; it applies from the next start.
`--lang en` at start-up switches to English for that session.

## 11. Settings file

Settings are saved to `dcview_settings.json` in the DCView folder when DCView exits and restored at the next start.
Items not on screen can be edited in this file (edit it while DCView is not running).

| Key | Default | Meaning |
|---|---|---|
| `saturation_level` | 2^bits−1 (4095) | Value regarded as saturated |
| `nbuf` | 64 | Minimum frames in the camera ring buffer |
| `ring_buffer_s` | 2.0 | Ring buffer length in seconds at the current frame rate |
| `ring_buffer_max_gb` | 4.0 | Memory limit of the ring buffer [GB] |
| `write_buffer_percent` | 80 | Share of free memory used for the write buffer [%] (same as in the Save tab) |
| `write_buffer_prefill` | true | Prepare the write buffer ahead, little by little |
| `his_write_mode` | `auto` | How HIS is written. `auto`: local drives one write after the other, network drives unbuffered with several writes at a time (the fastest way for each). `simple` / `parallel` / `unbuffered` to fix it |
| `his_io_threads` | 16 | Writes in flight for `parallel` and `unbuffered` |
| `his_block_mb` | 32 | Size of each unbuffered write [MB] |
| `writer_threads` | 4 | Parallel TIFF writers |
| `soft_bin_h` / `soft_bin_v` | 1 / 1 | Software binning (H, V) |
| `save_roi_only` | false | Save only the ROI area |
| `bg_on` / `bg_file` / `bg_offset` | false / empty / 0 | Background subtraction on / off, background image file, offset |
| `show_crosshair` / `crosshair_pos` | false / centre | Cross-hair on / off and its position |
| `pixel_size_um` / `show_scalebar` | 0 / false | Pixel size (µm, 0 = not set) and scale bar on / off |
| `profile_cursors` | true | Two cursors in the profile (peak and FWHM between the cursors) |
| `profile_auto_y` / `profile_y_range` | true / [0, 4095] | Profile intensity axis automatic, and its limits when fixed |
| `remote_appinfo` | `DCView` | Answer of `Appinfo(type)`; `HiPic` for old HiPic-only clients |
| `remote_scope` / `remote_allowed` | `local` / empty | Remote access scope and allowed IPs |
| `remote_log_file` | `false` | Save the communication log to files |
| `language` | `ja` | `ja` / `en` |
| `zone_colors` | pale (standard) | Background colour per zone (`#RRGGBB`; empty = none) |

Delete the file to return to the default settings.

## 12. Troubleshooting

| Symptom | Remedy |
|---|---|
| “No camera found” | Check cable and power. Check that DCAM-API is installed and no other software (e.g. HiPic) is using the camera |
| `python` only prints “Python” | Windows placeholder; use `py` (see INSTALL.md) |
| Lost frames (“lost N”) | Save to a fast SSD, use HIS or RAM, increase the write-buffer share or `ring_buffer_s`, exclude the data folder from virus scanning (chapter 8, fast cameras) |
| RAM recording does not start | Not enough free memory. Reduce frames, or make images smaller with subarray / binning |
| Remote connection from another PC fails | Set “Accept from” to “All networks”, check “Allowed IPs”, allow ports 1001 / 1002 in Windows Firewall |
| Remote server cannot start | The port is used by other software (e.g. HiPic). Change the port or close that software |
| Buttons respond slowly | Lower the zoom, turn off auto contrast, use fewer ROIs |
| Settings are broken | Quit DCView and delete `dcview_settings.json` |

## 13. Known limitations

- Only the ORCA-spark (C11440-36U) has been tested. ORCA-Fire and other CoaXPress cameras have only been checked for speed in simulation.
- Selecting among several cameras has not been tested with two or more real cameras.
- HIS frame time stamps are written in seconds; how HiPic displays them has not been checked.
- Photon counting, the DCIMG format and HiPic corrections (background, shading) are not supported.
- RAM sequences are saved from DCView's Save tab (different from HiPic's sequence window).

## 14. License

DCView is released under the GNU General Public License v3.0 (`LICENSE`).
DCAM-API, HiPic and ORCA are products / trademarks of Hamamatsu Photonics K.K. DCView is not a Hamamatsu product.
