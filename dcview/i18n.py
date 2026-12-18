"""
Language support (Japanese / English).

All user-facing strings in the source are written in Japanese and passed through tr().
In English mode tr() returns the English text from EN below; anything missing falls
back to the Japanese original.

The language is read from dcview_settings.json ("language": "ja" | "en") when this
module is imported, and can be overridden with set_language() (main.py --lang).
It takes effect at the next start of DCView.
"""
import json
import os

import sys


def app_dir():
    """Folder of DCView: next to DCView.exe when frozen (PyInstaller), else the source folder."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


SETTINGS_FILE = os.path.join(app_dir(), "dcview_settings.json")

LANGUAGES = [("ja", "日本語"), ("en", "English")]


def _initial_language():
    try:
        with open(SETTINGS_FILE, encoding="utf-8") as f:
            v = json.load(f).get("language", "ja")
            return v if v in ("ja", "en") else "ja"
    except (OSError, ValueError):
        return "ja"


LANG = _initial_language()


def set_language(lang):
    global LANG
    LANG = lang if lang in ("ja", "en") else "ja"


def tr(text):
    if LANG == "en":
        return EN.get(text, text)
    return text


EN = {
    # trigger choices
    "内部": "Internal",
    "外部（エッジ）": "External (edge)",
    "外部（レベル）": "External (level)",
    "外部（同期読み出し）": "External (sync readout)",
    "ソフトウェア": "Software",
    # main layout
    "カーソル: -": "Cursor: -",
    "カーソル: ": "Cursor: ",
    "カーソル: 画像の外": "Cursor: outside image",
    "水平（列ごと）": "Horizontal (per column)",
    "垂直（行ごと）": "Vertical (per row)",
    "プロファイル保存…": "Save profile…",
    "プロファイル保存": "Save profile",
    "強度": "Intensity",
    "プロファイル": "Profile",
    "ROI統計": "ROI statistics",
    "ライブ開始": "Start live",
    "ライブ停止": "Stop live",
    "1枚取得": "Acquire",
    "1フレームだけ取得して止める（HiPic の Acquire）": "Acquire one frame and stop (HiPic Acquire)",
    "ソフトトリガー": "Software trigger",
    "カメラ": "Camera",
    "表示・ROI": "Display / ROI",
    "保存": "Save",
    "通信": "Remote",
    "状態": "Status",
    "フレームレート": "Frame rate",
    "画像サイズ": "Image size",
    "最小/平均/最大": "Min / mean / max",
    "カーソル": "Cursor",
    "センサ温度": "Sensor temp.",
    # LUT bar
    "自動": "Auto",
    "フレームごとに 0.5〜99.5% の範囲へ合わせる": "Fit to the 0.5–99.5 % range on every frame",
    "1回": "Once",
    "今のフレームで1回だけ自動調整": "Auto-adjust once on the current frame",
    "全範囲": "Full",
    "0〜{0}": "0–{0}",
    "最小〜最大": "Min–max",
    "下限": "Lower",
    "上限": "Upper",
    # camera tab
    "露光時間": "Exposure",
    "CONTRAST GAIN（0〜240、アナログゲイン 1×〜15.8×）":
        "CONTRAST GAIN (0–240, analog gain 1× to 15.8×)",
    "ゲイン": "Gain",
    "欠陥画素補正": "Defect pixel correction",
    "── 以下は「適用」で反映（ライブは自動で再開）──":
        "── Settings below take effect with “Apply” (live restarts) ──",
    "ビニング": "Binning",
    "トリガー": "Trigger",
    "正（立ち上がり）": "Positive (rising)",
    "負（立ち下がり）": "Negative (falling)",
    "トリガー極性": "Trigger polarity",
    "サブアレイ": "Subarray",
    "選択中の矩形ROIをサブアレイに": "Use selected rectangle ROI as subarray",
    "回転・反転なしの表示のときに使えます": "Available when the image is not rotated or flipped",
    "適用": "Apply",
    # display tab
    "画像の向き（表示と保存の両方に適用）": "Image orientation (applied to display and saving)",
    "回転": "Rotation",
    "{0}°（時計回り）": "{0}° (clockwise)",
    "左右反転": "Flip horizontal",
    "上下反転": "Flip vertical",
    "表示": "Display",
    "飽和画素（≥{0}）を赤で表示": "Show saturated pixels (≥{0}) in red",
    "表示上限を超えた画素を黄色で表示": "Show pixels above the display limit in yellow",
    "ヒストグラム／LUT の上限より大きい画素。飽和画素は赤が優先":
        "Pixels larger than the upper limit of the histogram / LUT. Saturated pixels stay red",
    "ROI（画像上をドラッグして描く・最大10個）": "ROI (drag on the image to draw, up to 10)",
    "矩形": "Rectangle",
    "楕円": "Ellipse",
    "ライン": "Line",
    "点": "Point",
    "ポイント": "Point",
    "画像上をクリックした画素にポイント ROI（十字）を置きます。その画素の値を ROI 統計の「平均」に表示します":
        "Click on the image to put a point ROI (a cross) on that pixel. Its value is shown as “Mean” in the ROI statistics",
    "ROIを表示": "Show ROIs",
    "オフにすると画像上の ROI を隠します（統計とプロファイルは続きます）。新しく ROI を描くとオンに戻ります":
        "When off, the ROIs on the image are hidden (statistics and profile go on). Drawing a new ROI switches it on again",
    "画像上をクリックしてポイント ROI を置いてください": "Click on the image to put the point ROI",
    "ROI {0} ポイント  X={1}  Y={2}": "ROI {0} point  X={1}  Y={2}",
    "  値={0:.0f}": "  value={0:.0f}",
    "  値=-（画像の外）": "  value=- (outside the image)",
    "ROI {0}: ポイント（プロファイルなし）": "ROI {0}: point (no profile)",
    "選択ROIを削除": "Delete selected ROI",
    "全削除": "Delete all",
    "ROIは画面（＝保存画像）の座標で扱います。\nDeleteキーで選択ROIを削除。":
        "ROI coordinates are those of the displayed (= saved) image.\n"
        "Press Delete to remove the selected ROI.",
    # save tab
    "TIFF連番（NAME001.tif …）": "TIFF sequence (NAME001.tif …)",
    "HIS ストリーミング（1ファイル）": "HIS streaming (one file)",
    "RAM に取り込み（後で保存）": "RAM (save later)",
    "記録先": "Store to",
    "ラップアラウンド（RAM のみ）": "Wrap-around (RAM only)",
    "停止するまで撮り続け、最新の「枚数」分だけを RAM に残す":
        "Keep acquiring until stopped; keep only the latest “Frames” images in RAM",
    "フォルダ": "Folder",
    "接頭辞": "Prefix",
    "開始番号": "Start number",
    "停止まで": "until stop",
    "枚数": "Frames",
    "命名規則": "Name pattern",
    "\nHIS 形式では拡張子が .his になります": "\nIn HIS format the extension becomes .his",
    "使える置換: {prefix} 接頭辞, {num} 通し番号（例 {num:04d} で4桁ゼロ埋め）":
        "Fields: {prefix} prefix, {num} running number (e.g. {num:04d} = 4 digits, zero padded)",
    "連続撮影": "Record",
    "中止": "Abort",
    "停止": "Stop",
    "現在の画像を保存…": "Save current image…",
    "現在の画像を保存": "Save current image",
    "表示中のフレームを TIFF または HiPic IMG で保存": "Save the displayed frame as TIFF or HiPic IMG",
    "RAM の画像": "RAM sequence",
    "なし": "none",
    "TIFF連番で保存": "Save as TIFF seq.",
    "HISで保存": "Save as HIS",
    "破棄": "Discard",
    "保存先と名前は上のフォルダ・接頭辞・開始番号・命名規則を使います":
        "Uses the folder, prefix, start number and name pattern above",
    "　未保存": "  (not saved)",
    "{0} 枚（{1:.2f} GB）": "{0} frames ({1:.2f} GB)",
    "最新 {0} 枚を保持（停止まで）": "keep latest {0} frames (until stop)",
    "{0} 枚": "{0} frames",
    " 枚": " frames",
    " 枚を保持": " frames kept",
    "最新 ": "latest ",
    "（空きメモリ {0:.1f} GB）": " (free memory {0:.1f} GB)",
    "{0}（{1} 枚を1ファイルに）": "{0} ({1} frames in one file)",
    "{0} …（停止まで）": "{0} … (until stop)",
    # remote tab
    "RemoteEx互換サーバを有効にする": "Enable RemoteEx-compatible server",
    "コマンドポート": "Command port",
    "データポート": "Data port",
    "停止中": "stopped",
    "接続": "Connections",
    "通信ログ": "Communication log",
    "通信ログをファイルに保存する（日ごと）": "Save the communication log to files (one per day)",
    "通信ログのファイルに書けません: {0}": "Cannot write the communication log file: {0}",
    "待受中  コマンド 0 / データ 0": "listening  command 0 / data 0",
    "待受中  コマンド {0} / データ {1}": "listening  command {0} / data {1}",
    "通信サーバを開始できません: {0}": "Cannot start the server: {0}",
    # info bar / profile / ROI table
    "X={0:5d}  Y={1:5d}  強度={2:6d}": "X={0:5d}  Y={1:5d}  I={2:6d}",
    "ROI {0} ライン  X1={1}  Y1={2}  X2={3}  Y2={4}  幅={5}  高さ={6}  長さ={7:.1f}  角度={8:.1f}°":
        "ROI {0} line  X1={1}  Y1={2}  X2={3}  Y2={4}  W={5}  H={6}  length={7:.1f}  angle={8:.1f}°",
    "ROI {0} {1}  X1={2}  Y1={3}  X2={4}  Y2={5}  幅={6}  高さ={7}":
        "ROI {0} {1}  X1={2}  Y1={3}  X2={4}  Y2={5}  W={6}  H={7}",
    "選択中のROI: -": "Selected ROI: -",
    "ピーク: -": "Peak: -",
    "ピーク: 位置 {0:.1f}  値 {1:.1f}": "Peak: position {0:.1f}  value {1:.1f}",
    "  半値幅 -（端まで半値に下がらない）": "  FWHM - (does not fall to half within the profile)",
    "  半値幅 {0:.2f} 画素": "  FWHM {0:.2f} pixel",
    "プロファイルの最大値の位置と値、半値幅（FWHM）。半値はプロファイルの最小値と最大値の中間で、グラフに破線で示します":
        "Position and value of the maximum of the profile and its full width at half maximum (FWHM). "
        "The half level is midway between the minimum and the maximum of the profile; it is drawn as a dashed line",
    "十字線を表示": "Show cross-hair",
    "線はドラッグで動かせます（位置は線の端の数字、設定に保存）":
        "Drag the lines to move them (the numbers at the lines are the position; saved in the settings)",
    "中心に戻す": "Back to centre",
    "画素サイズ": "Pixel size",
    "未設定": "not set",
    "試料位置でのカメラ 1 画素（ビニングなし）の大きさ。ビニングとソフトウェアビニングは自動で掛けます。スケールバーと半値幅の µm 表示に使います":
        "Size of one camera pixel (without binning) at the sample. Binning and software binning are applied "
        "automatically. Used for the scale bar and the FWHM in µm",
    "スケールバー": "Scale bar",
    "2 本のカーソル": "Two cursors",
    "グラフに 2 本のカーソルを表示します（ドラッグで移動）。ピークと半値幅はカーソルの間だけで求めます":
        "Shows two cursors in the plot (drag to move). Peak and FWHM are taken only between the cursors",
    "カーソルを戻す": "Reset cursors",
    "カーソルをプロファイルの両端の近くに戻します": "Puts the cursors back near the two ends of the profile",
    "  ｜ カーソル {0:.1f} ～ {1:.1f}（間隔 {2:.1f}）": "  | cursors {0:.1f} to {1:.1f} (distance {2:.1f})",
    "  半値幅 -（カーソルの間で半値に下がらない）": "  FWHM - (does not fall to half between the cursors)",
    "ライン幅": "Line width",
    " 画素": " pixel",
    "ライン ROI の幅。線に直交する方向にこの画素数を平均してプロファイルにします（1 = 線上の値だけ）。選択中のラインと、これから描くラインに使います":
        "Width of a line ROI: the profile is the mean of this many pixels across the line (1 = values on the line only). "
        "Used for the selected line and for lines drawn from now on",
    "ライン（幅 {0} 画素の平均）": "Line (mean over a width of {0} pixel)",
    "選択中のROI: {0}（{1}）": "Selected ROI: {0} ({1})",
    "数値を入力してください": "Enter a number",
    "値を入力して Enter で反映します。X1・Y1・X2・Y2 はその辺（端点）だけが動き、幅・高さは X1・Y1 を保ったまま X2・Y2 が変わります":
        "Type a value and press Enter. X1, Y1, X2, Y2 move only that side (end point); "
        "width and height keep X1, Y1 and change X2, Y2",
    "  平均={0:.1f}": "  mean={0:.1f}",
    "距離 [pixel]": "Distance [pixel]",
    "座標 [pixel]": "Position [pixel]",
    "矩形・楕円ROIの積算方向": "Integration direction (rect / ellipse ROI)",
    "水平積算（列ごとの平均）": "Integrated horizontally (mean per column)",
    "垂直積算（行ごとの平均）": "Integrated vertically (mean per row)",
    "種類": "Type",
    "幅": "Width",
    "高さ": "Height",
    "平均": "Mean",
    "最小": "Min",
    "最大": "Max",
    "合計": "Sum",
    "画素数": "Pixels",
    "  飽和 {0}": "  saturated {0}",
    # messages
    "サブアレイの値を設定しました。「適用」で反映します": "Subarray values set. Press “Apply” to use them",
    "プロファイルを保存しました: {0}": "Profile saved: {0}",
    "プロファイルがありません（ROIを選択してください）": "No profile (select an ROI)",
    "保存フォルダ": "Save folder",
    "前回の書き出しが終わっていません": "The previous save has not finished yet",
    "撮影開始: {0} 枚 → {1}": "Recording: {0} frames → {1}",
    "RAM では枚数を 1 以上にしてください": "For RAM, set Frames to 1 or more",
    "メモリが足りません: 必要 {0:.2f} GB、空き {1:.2f} GB（1 GB は残します）":
        "Not enough memory: need {0:.2f} GB, free {1:.2f} GB (1 GB is kept free)",
    "メモリを確保できません（{0:.2f} GB）": "Cannot allocate memory ({0:.2f} GB)",
    "RAM へ取り込み開始: {0}": "Acquiring into RAM: {0}",
    "RAM に画像がありません": "No images in RAM",
    "撮影中・保存中です": "Recording or saving in progress",
    "RAM の {0} 枚を保存中 → {1}": "Saving {0} frames from RAM → {1}",
    "撮影中は変更できません": "Cannot change while recording",
    "カメラ設定を適用しました": "Camera settings applied",
    "ゲインを設定できませんでした": "Could not set the gain",
    "矩形ROIを選択してください": "Select a rectangle ROI",
    "回転・反転なしの表示で使ってください": "Use this without rotation or flip",
    "RAM の画像は取り込んだときの向きのままです（新しい向きは次の撮影から）":
        "RAM images keep the orientation they were acquired with (the new one applies from the next recording)",
    "画像上をドラッグして{0}ROIを描いてください": "Drag on the image to draw a {0} ROI",
    "ROIは10個までです": "Up to 10 ROIs",
    "命名規則エラー: {0}": "Name pattern error: {0}",
    "上書き確認": "Confirm overwrite",
    "{0} 個のファイルが既にあります（{1} など）。上書きしますか？":
        "{0} file(s) already exist (e.g. {1}). Overwrite?",
    "保存先を開けません: {0}": "Cannot open the destination: {0}",
    "保存していない RAM の画像があります。破棄して撮影しますか？":
        "The RAM sequence has not been saved. Discard it and record?",
    "保存していません。破棄しますか？": "Not saved. Discard?",
    "RAM の画像を保存していません。終了しますか？": "The RAM sequence has not been saved. Quit anyway?",
    "取り込み完了: {0} 枚": "Acquired: {0} frames",
    " — 書き出し中…": " — writing…",
    "（取りこぼし {0}）": " (lost {0})",
    "  取りこぼし {0}": "  lost {0}",
    "RAM に {0} 枚取り込みました（取りこぼし {1}）。「保存」タブから保存できます":
        "{0} frames acquired into RAM (lost {1}). Save them from the “Save” tab",
    "画像がありません": "No image",
    "保存しました: {0}": "Saved: {0}",
    "保存完了: {0} 枚 {1}": "Saved: {0} frames {1}",
    "書き出しエラー: {0}": "Write error: {0}",
    "設定エラー: {0}": "Settings error: {0}",
    "トリガー失敗: {0}": "Trigger failed: {0}",
    "撮影が終わったらライブを止める（最終フレームを表示）": "Stop live when recording ends (keep the last frame)",
    "取得": "Acquired",
    "取得（取りこぼし {0}）": "Acquired (lost {0})",
    "書き出し": "Written",
    "保存完了": "Saved",
    "保存中": "Saving",
    "書き出しエラー": "Write error",
    "全体": "Fit",
    "画像全体を表示": "Show the whole image",
    "等倍": "1:1",
    "1 画素 = 画面 1 ドット（中心を保つ）": "One image pixel per screen pixel (keeps the centre)",
    "倍率": "Zoom",
    "表示倍率（100% = 画像1画素が画面1ドット）。選ぶか入力して Enter":
        "Zoom (100 % = one image pixel per screen pixel). Choose, or type and press Enter",
    "積算": "Integrate",
    "アナログインテグレーション：設定枚数を積算して1枚にする（カメラタブで設定）":
        "Analog integration: add up the set number of frames into one image (settings in the Camera tab)",
    "アナログインテグレーション": "Analog integration",
    "積算枚数": "No. of exposures",
    "32ビット画像で作る": "Create 32-bit image",
    "オフにすると16ビット（65535で頭打ち）": "When off: 16-bit (clipped at 65535)",
    "開始時にクリア": "Clear on start",
    "オフにすると前回の積算結果に足し込む": "When off: add to the previous integration result",
    "平均で出力（16ビット）": "Output the average (16-bit)",
    "積算中 {0} / {1}": "Integrating {0} / {1}",
    "積算開始: {0} 枚": "Integration started: {0} frames",
    "積算完了: {0} 枚（{1}）": "Integration done: {0} frames ({1})",
    "32ビット": "32-bit",
    "16ビット": "16-bit",
    "このPCのみ": "This PC only",
    "ネットワーク全体": "All networks",
    "受付範囲": "Accept from",
    "許可IP": "Allowed IPs",
    "例: 192.168.1.10, 10.0.0.*（空欄 = 制限なし）": "e.g. 192.168.1.10, 10.0.0.* (empty = any)",
    "「ネットワーク全体」のとき接続を許可するIPアドレス。カンマ区切り、* 使用可":
        "Client IP addresses allowed when “All networks” is selected. Comma separated, * allowed",
    "通信には認証がありません。信頼できるネットワークでのみ使ってください。":
        "There is no authentication. Use only on a trusted network.",
    "ヘルプ": "Help",
    "DCView について": "About DCView",
    "浜松ホトニクス DCAM-API 対応カメラのビューワー兼レコーダー":
        "Viewer and recorder for Hamamatsu DCAM-API cameras",
    "ライセンス: GNU General Public License v3.0（LICENSE を参照）":
        "License: GNU General Public License v3.0 (see LICENSE)",
    "DCAM-API・HiPic・ORCA は浜松ホトニクス株式会社の製品・商標です。DCView は浜松ホトニクスの製品ではありません。":
        "DCAM-API, HiPic and ORCA are products / trademarks of Hamamatsu Photonics K.K. "
        "DCView is not a Hamamatsu product.",
    "横": "H",
    "× 縦": "× V",
    "ソフトビニング": "Software binning",
    "DCView が行う加算ビニング（横は 1〜64、縦は 1〜16 の2のべき乗）。端の余り画素は切り捨て、65535 で頭打ち。表示と保存の両方に適用":
        "Summing binning done by DCView (powers of two: H 1–64, V 1–16). Remainder pixels at "
        "the edges are dropped, values are clipped at 65535. Applied to display and saving",
    "選択中のROIの範囲だけ保存": "Save only the selected ROI area",
    "矩形・楕円ROI（楕円は外接矩形）の範囲を切り出して保存。連続撮影・RAMからの保存・現在の画像の保存・積算結果に適用":
        "Crops to the rectangle / ellipse ROI (bounding box for an ellipse). Applies to recording, "
        "saving from RAM, saving the current image and integration results",
    "「ROIの範囲だけ保存」には矩形か楕円のROIを選択してください":
        "Select a rectangle or ellipse ROI for “Save only the selected ROI area”",
    "ROIが画像の外にあります": "The ROI is outside the image",
    "積算結果は積算したときの設定のままです（新しい設定は次の積算から）":
        "The integration result keeps the settings it was made with (new settings apply from the next integration)",
    "撮影中の記録は開始時のビニングのままです": "The running recording keeps the binning it was started with",
    "表示": "View",
    "ゾーンの色…": "Zone colours…",
    "ゾーンの色": "Zone colours",
    "ヒストグラム・情報行": "Histogram / information line",
    "ヒストグラム（LUT）": "Histogram (LUT)",
    "画像の下の情報行（カーソル・倍率）": "Information line below the image (cursor, zoom)",
    "画像の背景": "Image background",
    "プロファイル・ROI統計": "Profile / ROI statistics",
    "操作パネル": "Control panel",
    "状態欄": "Status box",
    "配色": "Colour scheme",
    "（選んでください）": "(choose)",
    "淡色（標準）": "Pale (standard)",
    "淡色（グレー系）": "Pale (grey)",
    "色なし（元の表示）": "No colours (original look)",
    "色なし": "None",
    "色をクリックして選びます。変更はすぐ画面に反映されます。": "Click a colour to change it. Changes show immediately.",
    "色を選ぶ": "Choose a colour",
    "サブアレイを使う（オン／オフはすぐ反映）": "Use subarray (on / off applies at once)",
    "チェックするとサブアレイで読み出します。X・Y・幅・高さを変えたときは「適用」":
        "When checked the camera reads out the subarray. After changing X, Y, width or height press “Apply”",
    "サブアレイを切り替えられません: {0}": "Cannot switch the subarray: {0}",
    "サブアレイ: オン": "Subarray: on",
    "サブアレイ: オフ": "Subarray: off",
    "── 変えるとすぐ反映（ライブは自動で再開）──": "── Applied at once (live restarts automatically) ──",
    "チェックするとサブアレイで読み出します。X・Y・幅・高さを変えたときは「サブアレイの値を適用」":
        "Reads out only the subarray when ticked. After changing X, Y, width or height press “Apply subarray values”.",
    "サブアレイの値を適用": "Apply subarray values",
    "サブアレイの値を適用（未適用の変更あり）": "Apply subarray values (changes not applied yet)",
    "X・Y・幅・高さの変更をカメラに送ります（サブアレイを使うときだけ有効）":
        "Sends the changed X, Y, width and height to the camera (only when the subarray is in use)",
    "サブアレイの値を適用しました": "Subarray values applied",
    "書き出しバッファ（メインメモリ）": "Write buffer (main memory)",
    "先回りして確保する（推奨）": "Prepare memory ahead (recommended)",
    "数秒分のメモリを先に用意しておき、待ちが増えるのに合わせて少しずつ足します。オフにすると、必要になったその場で確保します（高速カメラでは取りこぼしの原因になることがあります）":
        "A few seconds of memory are prepared in advance and more is added little by little as frames pile up. If off, memory is taken only at the moment it is needed (can lose frames with fast cameras)",
    "  確保済み {0:.1f} GB": "  prepared {0:.1f} GB",
    "\n命名規則は TIFF と HIS で別々に覚えます（RAM は TIFF と同じ）。HIS 形式では拡張子が .his になります":
        "\nTIFF and HIS each keep their own pattern (RAM uses the TIFF one). HIS files always get .his",
    "既定": "Default",
    "強度軸を自動調整": "Auto intensity axis",
    "オフにすると強度軸の範囲を固定します（下限・上限で指定。グラフ上のマウス操作でも変えられます）":
        "Off: the intensity axis keeps a fixed range (set by Min / Max, or with the mouse on the plot)",
    "命名規則に {num} がありません（全部同じ名前になります）。「既定」で戻せます":
        "The pattern has no {num} (every file would get the same name). “Default” restores it",
    "ファイル名が拡張子だけになります。接頭辞か命名規則を入れてください":
        "The file name would be only an extension. Enter a prefix or a pattern",
    "IMG連番（HiPic、NAME0001.img …）": "IMG sequence (HiPic, NAME0001.img …)",
    "\n命名規則は TIFF・IMG・HIS で別々に覚えます（RAM は TIFF と同じ）。IMG・HIS では拡張子がそれぞれ .img・.his になります":
        "\nTIFF, IMG and HIS each keep their own pattern (RAM uses the TIFF one). IMG and HIS files always get .img / .his",
    "この記録先の既定の命名規則に戻す（TIFF: {prefix}{num:04d}.tif、IMG: {prefix}{num:04d}.img、HIS: {prefix}.his）":
        "Back to the default pattern of this target (TIFF: {prefix}{num:04d}.tif, IMG: {prefix}{num:04d}.img, HIS: {prefix}.his)",
    "連番の命名規則に {num} がありません（全部同じ名前になります）": "The pattern has no {num} (every file would get the same name)",
    "IMG連番で保存": "Save as IMG seq.",
    "保存先と名前は上のフォルダ・接頭辞・開始番号と、各形式の命名規則を使います":
        "Folder, prefix, start number and the name pattern of each format above are used",
    "TIFF連番（NAME0001.tif …）": "TIFF sequence (NAME0001.tif …)",
    "この記録先の既定の命名規則に戻す（TIFF: {prefix}{num:04d}.tif、HIS: {prefix}.his）":
        "Back to the default pattern of this target (TIFF: {prefix}{num:04d}.tif, HIS: {prefix}.his)",
    "TIFF連番の命名規則に {num} がありません（全部同じ名前になります）":
        "The TIFF pattern has no {num} (every file would get the same name)",
    "TIFF連番・HIS の連続撮影で、ディスクへの書き込みが一時的に遅れても、その間のフレームをメモリにためて取りこぼしを防ぎます":
        "When recording a TIFF sequence or HIS, frames are kept in memory while the disk is temporarily slow, so none are lost",
    "撮影開始時の空きメモリのうち、この割合まで使います（2 GB は常に残します）":
        "Use up to this share of the memory that is free when recording starts (2 GB are always left free)",
    "空きメモリの": "Share of free memory",
    "開始時にまとめて確保する（推奨）": "Prepare the whole buffer at start (recommended)",
    "撮影を始めたら、裏でバッファ全体を確保しておきます。オフにすると、必要になったときに少しずつ確保します（高速カメラでは取りこぼしの原因になります）":
        "When recording starts, the whole buffer is prepared in the background. If off, memory is taken only when needed (this can lose frames with fast cameras)",
    "待ち {0} / {1} 枚（{2:.1f} / {3:.1f} GB）  最大 {4} 枚": "Waiting {0} / {1} frames ({2:.1f} / {3:.1f} GB)  peak {4}",
    "  確保中 {0:.0f}%": "  preparing {0:.0f}%",
    "空きメモリを調べられません（2 GB を使います）": "Cannot read free memory (2 GB will be used)",
    "空き {0:.1f} GB → {1:.1f} GB（{2} 枚）": "Free {0:.1f} GB → {1:.1f} GB ({2} frames)",
    "、書き込みが止まっても約 {0:.1f} 秒もちます": ", lasts about {0:.1f} s if writing stalls",
    "サブアレイの値を設定しました。「サブアレイの値を適用」で反映します":
        "Subarray values set. Press “Apply subarray values” to use them.",
    "{0}を変更できません: {1}": "Cannot change {0}: {1}",
    "{0}: {1}": "{0}: {1}",
    "予期しないエラーが発生しました（{0}）。\n内容を次のファイルに記録しました:\n{1}\n\n操作は続けられますが、動作がおかしい場合は DCView を再起動してください。":
        "An unexpected error occurred ({0}).\nDetails were written to:\n{1}\n\nYou can keep working, but restart DCView if anything behaves oddly.",
    # language
    "言語": "Language",
    "言語を {0} にしました。DCView を再起動すると切り替わります。":
        "Language set to {0}. Restart DCView to apply.",
    # startup
    "DCView — カメラの選択": "DCView — Select camera",
    "{0} 台のカメラが接続されています。使うカメラを選んでください。":
        "{0} cameras are connected. Select the camera to use.",
    "カメラを開けません:\n{0}": "Cannot open the camera:\n{0}",
    "カメラが見つかりません。\n接続と電源、DCAM-API のインストールを確認してください。":
        "No camera found.\nCheck the connection, power and the DCAM-API installation.",
    "(型名不明)": "(unknown model)",
}

# background subtraction and camera parameter window (texts already above keep their wording)
for _k, _v in {
    "バックグラウンド減算（表示）": "Background subtraction (display)",
    "背景画像を引いて表示（0 未満は 0）": "Subtract the background image (below 0 becomes 0)",
    "表示・統計・プロファイル・「現在の画像を保存」に適用。連続記録（TIFF／HIS／IMG／RAM）は生データのまま保存":
        "Applied to the display, statistics, profiles and “Save current image”. "
        "Sequences (TIFF / HIS / IMG / RAM) are stored as raw data",
    "背景画像（TIFF / IMG）": "Background image (TIFF / IMG)",
    "背景画像のファイルを選ぶ（表示画像と同じ画素数の TIFF / IMG）":
        "Choose the background image file (TIFF / IMG with the same pixel size as the displayed image)",
    "オフセット": "Offset",
    "減算のときに足す定数。暗い部分のノイズが 0 で切れて平均がずれるのを防ぐ":
        "Constant added during the subtraction. Keeps noise in dark areas from being cut at 0, which would shift the mean",
    "背景画像が選ばれていません": "No background image chosen",
    "{0} × {1}、{2} ビット、最小 {3} / 平均 {4} / 最大 {5}": "{0} × {1}, {2} bit, min {3} / mean {4} / max {5}",
    "大きさが違うため減算していません（表示画像は {0} × {1}）":
        "Not subtracted: the size differs (the displayed image is {0} × {1})",
    "背景の露光時間（{0} ms）が今の設定（{1} ms）と違います":
        "The exposure time of the background ({0} ms) differs from the current setting ({1} ms)",
    "背景の値が 1 フレームの上限より大きい（積算の合計では？ 平均で作った背景を使ってください）":
        "The background has values above the limit of one frame (an integration sum? Use a background made as an average)",
    "背景減算中": "Background subtracted",
    "背景減算: 大きさ不一致": "Background: size differs",
    "背景減算: 画像なし": "Background: no image",
    "背景画像を読めません: {0}": "Cannot read the background image: {0}",
    "背景画像を選ぶ": "Choose the background image",
    "画像": "Images",
    "背景画像: {0}": "Background image: {0}",
    "1枚のグレースケール画像ではありません（{0}）": "Not a single grey-scale image ({0})",
    "整数の画像（8／16／32ビット）だけ使えます（{0}）": "Only integer images (8 / 16 / 32 bit) can be used ({0})",
    "負の値を含む画像は使えません": "Images with negative values cannot be used",
    "カメラパラメータ…": "Camera parameters…",
    "カメラパラメータ": "Camera parameters",
    "絞り込み": "Filter",
    "名前の一部（例: TRIGGER）": "Part of the name (e.g. TRIGGER)",
    "名前": "Name", "値": "Value", "値の意味": "Meaning", "単位": "Unit", "最小": "Min",
    "最大": "Max", "刻み": "Step", "既定値": "Default", "読み書き": "Access", "種類": "Type",
    "表示だけで、ここからカメラの値は変えられません。「更新」で今の値を読み直します。":
        "Display only: values cannot be changed here. “Refresh” reads the current values again.",
    "更新": "Refresh", "保存…": "Save…", "クリップボードにコピー": "Copy to clipboard", "閉じる": "Close",
    "読み出せません: {0}": "Cannot read: {0}",
    "{0} に読み出し": "Read at {0}",
    "{0} / {1} 件": "{0} / {1} items",
    "カメラパラメータを保存": "Save camera parameters",
    "保存できません: {0}": "Cannot save: {0}",
    "保存しました: {0}": "Saved: {0}",
    "クリップボードにコピーしました（表計算ソフトに貼り付けできます）":
        "Copied to the clipboard (can be pasted into a spreadsheet)",
}.items():
    EN.setdefault(_k, _v)
