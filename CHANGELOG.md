# Changelog / 変更履歴

## 1.2.3 — 2026-12-18

- Communication log files: check box “Save the communication log to files (one per day)” in the Remote tab and remote
  `RemoteLogSet(1/0)` / `RemoteLogGet()`; written to `log\remote_YYYYMMDD.log` next to DCView.exe (one file per day,
  time with milliseconds, client address, commands, responses, messages, connections)
  通信ログのファイル保存：リモートタブの「通信ログをファイルに保存する（日ごと）」とリモートの `RemoteLogSet(1/0)`・
  `RemoteLogGet()`。DCView.exe のあるフォルダの `log\remote_YYYYMMDD.log` に記録（日ごとに 1 ファイル。ミリ秒までの
  時刻、相手のアドレス、コマンド、応答、メッセージ、接続・切断）

## 1.2.2 — 2026-12-17

- `remote_his_series.py` / `remote_his_series.exe`: remote-command script that records several HIS files in a row
  (per file: HIS and file name, internal trigger, wait, external trigger, wait, start, end by frame count or time)
  `remote_his_series.py`／`remote_his_series.exe`：ファイル名を変えながら HIS を続けて記録するリモートコマンドの
  スクリプト（ファイルごとに：HIS とファイル名の設定、内部トリガー、待ち、外部トリガー、待ち、撮影開始、枚数または
  時間で終了）

## 1.2.1 — 2026-12-16

- Remote: `ImgCentroidGet(current[,threshold])` returns the centre of gravity of the displayed image
  (`x,y,sum of weights,pixels used`); also `centroid` as a type of `ImgAnalyze` and `ImgRoiAnalyze`
  リモート：`ImgCentroidGet(current[,しきい値])` で表示中の画像の重心を返す（`x,y,重みの合計,使った画素数`）。
  `ImgAnalyze`・`ImgRoiAnalyze` の種類にも `centroid` を追加

## 1.2.0 — 2026-12-16

- Point ROI (“Point” button, click on the image): drawn as a cross of constant size on the screen; the value of the
  pixel is shown in the information line and as mean in the ROI statistics
  ポイント ROI を追加（「ポイント」ボタン、画像上をクリック）：画面上で大きさが一定の十字で表示。その画素の値を
  情報行と ROI統計の「平均」に表示
- “Show ROIs” check box and remote `DispParamSet(ShowRoi,0/1)`: hide / show the ROIs on the image
  「ROIを表示」チェックとリモートの `DispParamSet(ShowRoi,0/1)`：画像上の ROI の表示・非表示
- Remote: `ImgRoiListGet(current)` (existing ROIs), `ImgRoiAnalyze(current,index,type)` (statistics of an existing ROI,
  also line and point), `ImgRoiSet(current,all,0)` (delete all), short forms `ImgRoiSet(current,n,Point,x,y)` and
  `ImgRoiSet(current,n,0)`
  リモート：`ImgRoiListGet(current)`（ROI の一覧）、`ImgRoiAnalyze(current,番号,種類)`（既にある ROI の統計。ライン・
  ポイントも可）、`ImgRoiSet(current,all,0)`（全削除）、省略形 `ImgRoiSet(current,n,Point,x,y)`・`ImgRoiSet(current,n,0)`

## 1.1.1 — 2026-12-16

- Profile: two cursors that can be dragged; peak and FWHM are taken between them (can be switched off)
  プロファイル：ドラッグで動かせる 2 本のカーソルを追加。ピークと半値幅はカーソルの間で求める（オフにもできる）
- Line ROI: the width can be set (“Line width”); the profile is the mean over that width across the line, the area is
  outlined on the image, and the ROI statistics use it
  ライン ROI：幅を設定可能に（「ライン幅」）。線に直交する方向にその幅を平均したプロファイルになり、範囲を画像上に
  枠で表示、ROI 統計もその範囲で計算
- Fix: the coordinate labels of the cross-hair showed 0 when the cross-hair was switched on, and were not updated by
  "Back to centre" (the lines themselves were at the right place)
  修正：十字線の座標表示が、表示した直後は 0 のままで、「中心に戻す」でも更新されなかった（線の位置は正しかった）

## 1.1.0 — 2026-12-16

- Remote: DCAM properties can be written by name, `CamParamSet(Setup,Dcam2SetupProp_ReadoutSpeed,FAST)` (number or
  value name; range checked; not for the properties DCView sets from its own controls; not while recording)
  リモート：DCAM プロパティを名前で書き込み可能に：`CamParamSet(Setup,Dcam2SetupProp_ReadoutSpeed,FAST)`
  （数値または値の名前。範囲を確認。DCView が操作欄から設定するプロパティと、記録中は不可）
- Profile: position and value of the peak and its FWHM (also in µm when a pixel size is set), half level drawn in the plot
  プロファイル：ピークの位置・値と半値幅（FWHM）を表示（画素サイズを設定すると µm も）。半値の位置をグラフに表示
- Display: cross-hair (lines can be dragged), pixel size setting and scale bar
  表示：十字線（ドラッグで移動可）、画素サイズの設定、スケールバー

## 1.0.3 — 2026-12-15

- ROI coordinates are shown as X1, Y1, X2, Y2, width, height (information line and ROI statistics), and can be typed
  in the Display / ROI tab: Enter in X1 / Y1 / X2 / Y2 moves that side, Enter in width / height keeps X1, Y1
  ROI の座標を X1・Y1・X2・Y2・幅・高さ で表示（情報行・ROI統計）。「表示・ROI」タブで数値入力が可能：
  X1・Y1・X2・Y2 は Enter でその辺が移動、幅・高さは X1・Y1 を保ったまま X2・Y2 が変化

- Pixels whose sum was clipped at 65535 by software binning (or 16-bit integration) are shown in red and counted
  as saturated; before, they stayed white unless a camera pixel itself was saturated
  ソフトウェアビニング（または 16 ビット積算）の合計が 65535 で頭打ちになった画素を赤で表示し、飽和画素数に数えるように。
  これまではカメラの画素自体が飽和していないと白のままだった
- Faster display: an image shown smaller than 100 % is drawn from every k-th pixel instead of block means
  (display only; statistics, profiles, cursor values and saved data use all pixels)
  表示を高速化：100 % より小さく表示するとき、ブロック平均ではなく画素の間引きで描画
  （表示だけ。統計・プロファイル・カーソル位置の値・保存データは全画素を使用）

- Remote: `AsyncCommandStatus()` reports iPreparing as HiPic does: `1,1,0,…` from the response of AcqStart / SeqStart until
  the camera capture really runs (send external triggers after it has become 0); it now also reports live (`AcqStart`)
  and saving a RAM sequence (`SeqSave`)
  リモート：`AsyncCommandStatus()` が HiPic と同じく iPreparing を返すように。AcqStart／SeqStart の応答からカメラの撮影開始が
  終わるまで `1,1,0,…`（外部トリガーは 0 になってから）。ライブ中（`AcqStart`）と RAM の保存中（`SeqSave`）も報告
- Remote: every DCAM property can be read by its name, written as in HiPic:
  `CamParamGet(Setup,Dcam2SetupProp_InternalFrameInterval)`; `CamParamsList()` also lists these names (read only)
  リモート：DCAM の全プロパティを名前で読み出し可能に（HiPic と同じ書き方）：
  `CamParamGet(Setup,Dcam2SetupProp_InternalFrameInterval)`。`CamParamsList()` にもこれらの名前を追加（読み出し専用）
- Fixed: red (saturated) and yellow (above the display limit) marks vanished for single pixels and thin lines whenever
  the image was shown smaller than 100 %; a screen pixel is now coloured if any of its image pixels is marked
  修正：画像を 100 % より小さく表示していると、孤立した画素や細い線の赤（飽和）・黄色（表示上限超え）が消えていた。
  画面の 1 画素に含まれる画像の画素が 1 つでも該当すれば色を付けるように
- Faster ROI statistics and profiles (no slow-down of the live view with ROIs, also large ellipses)
  ROI の統計とプロファイルの計算を高速化（ROI があってもライブ表示が遅くならないように。大きな楕円も）
- A sequence no longer stays “busy” for ever when the camera capture cannot be started
  カメラの撮影を開始できなかったとき、連続撮影が「busy」のまま残らないように

## 1.0.2 — 2026-12-12

- Pixels above the upper display limit are shown in yellow, as in HiPic (check box, on by default); saturated pixels stay red
  表示上限を超えた画素を黄色で表示（HiPic と同じ。チェックボックス、既定オン）。飽和画素は赤が優先
- The red / yellow check boxes take effect at once, also on a stopped image
  赤・黄色のチェックボックスは、止まっている画像にもすぐ反映
- Background subtraction of the displayed image: background file (TIFF / IMG), below 0 becomes 0, optional offset; applied to
  display, statistics, profiles and “Save current image”; sequences stay raw data (settings recorded in _info.json);
  saturation is judged before the subtraction; for integrations the background is subtracted once from the sum
  表示画像のバックグラウンド減算：背景ファイル（TIFF／IMG）、0 未満は 0、オフセット指定可。表示・統計・プロファイル・
  「現在の画像を保存」に適用。連続記録は生データのまま（設定は _info.json に記録）。飽和は減算前に判定。積算は合計から 1 回だけ減算
- Menu “Camera” → “Camera parameters…”: list of all DCAM properties (value, meaning, unit, range, access), filter,
  save as CSV / JSON, copy to clipboard; the list is also written to _info.json (camera_properties) with every sequence
  メニュー「カメラ」→「カメラパラメータ…」：DCAM の全プロパティの一覧（値、意味、単位、範囲、読み書き）、絞り込み、
  CSV／JSON で保存、クリップボードにコピー。連続記録のたびに _info.json（camera_properties）にも記録
- ITEX .img files can be read (background image)
  ITEX .img ファイルの読み込み（背景画像用）
- dcam.py / dummy.py: statement required by section 1.4 of the DCAM-SDK4 licence agreement added
  dcam.py／dummy.py：DCAM-SDK4 使用許諾 1.4 項が求める文言を追加

## 1.0.1 — 2026-12-12

- Rectangle and ellipse ROIs: handles at the middle of each side change only the height or only the width
  矩形・楕円の ROI：各辺の中央のハンドルで、高さだけ・幅だけを変更できるように
- Shift + drag draws a square / circle ROI
  Shift を押しながらドラッグで正方形・真円の ROI
- Profile: intensity axis automatic or fixed (check box, lower / upper limits)
  プロファイル：強度軸の自動調整のオン／オフ（下限・上限を指定可）

## 1.0.0 — 2026-12-11

First release / 最初の公開版

- Live view, single acquisition, analog integration (sum / average, 16 or 32 bit, add to previous)
  ライブ表示、1枚取得、アナログインテグレーション（合計／平均、16／32ビット、前回への足し込み）
- Camera settings: exposure, gain, defect correction, binning, subarray, trigger (internal / external edge / level / sync readout / software, polarity)
  カメラ設定：露光、ゲイン、欠陥画素補正、ビニング、サブアレイ、トリガー（内部／外部エッジ／レベル／同期読み出し／ソフトウェア、極性）
- Recording to TIFF sequence (HiPic naming NAME001.tif), HIS streaming, or RAM with later saving (incl. wrap-around); per-recording log CSV and info JSON
  記録：TIFF 連番（HiPic 形式の名前）、HIS ストリーミング、RAM（後で保存、ラップアラウンド可）。記録ごとにログ CSV と情報 JSON
- Software binning, H and V separately (H 1–64, V 1–16, sum, clipped at 65535); save only the selected ROI area
  ソフトビニング（横 1〜64・縦 1〜16、加算、65535 で頭打ち）、選択 ROI の範囲だけ保存
- High-speed recording: processing and writing in parallel worker threads, recycled frame buffers, ring buffer sized in seconds
  (simulated ORCA-Fire 4432×2368 @115 fps and 128×128 @1900 fps without lost frames)
  高速記録：処理・書き込みを並列スレッドで実施、フレームバッファの再利用、リングバッファを秒数で確保
  （ORCA-Fire 4432×2368・115 fps と 128×128・1900 fps のシミュレーションで取りこぼしなし）
- Display: horizontal histogram / LUT with independent limits, rotation and flips (applied to saving), zoom display and scroll bars, saturation overlay
  表示：横長ヒストグラム／LUT（上下限を独立設定）、回転・反転（保存にも適用）、倍率表示・スクロールバー、飽和表示
- ROIs (rectangle, ellipse, line; up to 10), statistics, line and integrated profiles, HiPic profile export
  ROI（矩形・楕円・ライン、最大10個）、統計、ライン／積算プロファイル、HiPic プロファイル形式で保存
- RemoteEx-compatible TCP control (ports 1001 / 1002) with access restriction; test client remote_client.py
  RemoteEx 互換の TCP 制御（ポート 1001 / 1002）、接続制限、テスト用クライアント remote_client.py
- Pale background colours per window zone (View → Zone colours)
  ゾーンごとの淡い背景色（表示 → ゾーンの色）
- Camera selection at start-up, Japanese / English user interface
  起動時のカメラ選択、日本語／英語の画面
- Unexpected errors (also in worker threads and DLL crashes) are logged to dcview_error.log; the exe build leaves no half-built exe behind
  想定外のエラー（作業スレッドや DLL 内のクラッシュを含む）を dcview_error.log に記録。exe ビルドで作業途中の exe を残さない
- Binning, trigger mode, trigger polarity and subarray on/off take effect at once; “Apply” is now “Apply subarray values”
  ビニング・トリガー・トリガー極性・サブアレイのオン／オフはすぐ反映。「適用」は「サブアレイの値を適用」に
- Write buffer in main memory for TIFF / HIS recording: share of free memory (default 80 %), prepared in the background, usage shown live, peak in _info.json
  TIFF／HIS 記録の書き出しバッファ：空きメモリの割合（既定 80 %）、裏で確保、使用量を表示、最大値を _info.json に記録
- Separate name patterns for TIFF ({prefix}{num:04d}.tif) and HIS ({prefix}.his), switched with “Store to”
  命名規則を TIFF（{prefix}{num:04d}.tif）と HIS（{prefix}.his）で別々に。記録先の切り替えで入れ替わる
- IMG sequence (HiPic ITEX, one .img per frame) as recording target and for saving RAM sequences; remote StoreTo / SeqSave(IMG,…)
  記録先と RAM の保存に IMG 連番（HiPic ITEX、1 フレーム 1 ファイル）を追加。通信の StoreTo / SeqSave(IMG,…) も対応
- Name patterns: problems shown in red in the example line; unusable stored patterns reset to the default; no “.his.his” with an empty prefix
  命名規則：問題があれば名前の例を赤字で表示、使えない保存値は既定に戻す、接頭辞が空のときの「.his.his」を修正
- Cursor / ROI / zoom line moved below the image, with its own zone colour (different from the histogram)
  カーソル・ROI・倍率の行を画像の下へ移動し、ヒストグラムとは別のゾーン色に
- Histogram bar: grey-scale gradient (half height) and its level handles (2/3 size) fully visible, histogram moved up
  ヒストグラム欄：下のグレースケールと上下限の三角が切れずに見えるように（グレースケールは細く、三角は小さく）。グラフを上寄せ
- Fixed: “Invalid Handle” errors after closing (the status timer kept asking the closed camera; an error notice kept the program running)
  修正：終了時の「Invalid Handle」エラー（閉じたカメラに状態表示が問い合わせ続けていた。エラーのお知らせ画面が終了を妨げていた）
- HIS: several frames written at the same time (his_io_threads, default 4) — much faster on network drives
  HIS：複数フレームを同時に書き込み（his_io_threads、既定 4）。ネットワークドライブで大幅に高速化
- HIS written past the Windows file cache in 8 MB blocks, several at a time (his_unbuffered, default on), like Explorer's copy
  HIS を Windows のファイルキャッシュを通さず 8 MB 単位で同時に書き込み（his_unbuffered、既定オン）。エクスプローラーのコピーと同じ方式
- exe build: about 1000 unused files left out (Tcl/Tk, Qt translations, colour-map tables); dist\DCView-<version>-win64.zip for copying / releases
  exe 版：使わないファイル約 1000 個を除外（Tcl/Tk、Qt の翻訳、カラーマップ表）。コピー・公開用に dist\DCView-<版>-win64.zip を作成
- Write-speed test without a camera: DCView.exe --bench-write FOLDER
  カメラなしの書き込み速度測定：DCView.exe --bench-write フォルダ
- HIS write mode chosen by destination (his_write_mode auto): local drives one by one (parallel writes ahead made NTFS fill gaps with zeros, 29 MB/s), network drives unbuffered x16
  HIS の書き方を保存先で自動選択（his_write_mode auto）：ローカルは 1 枚ずつ（先回りの同時書き込みは NTFS の 0 埋めで 29 MB/s まで低下）、ネットワークはキャッシュなし 16 本
- Write buffer prepared a few seconds ahead, little by little, instead of all at start (preparing tens of GB slowed writing)
  書き出しバッファを開始時にまとめてではなく、数秒分を先回りして少しずつ確保（数十 GB の一括確保が書き込みを遅らせていた）
- HIS: binning / rotation / crop with writer_threads (4) workers instead of 2; wide horizontal software binning about 4x faster
  HIS：ビニング・回転・切り出しを 2 本から writer_threads（4 本）で並行処理。横方向の大きなソフトビニングを約 4 倍高速化

Tested with / 確認環境: Windows, DCAM-API 25.10.7045, ORCA-spark C11440-36U
