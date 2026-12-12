# DCView 保存ファイルの形式

## 1. 画像の向きと値

- 画像は画面に表示しているとおり（ソフトビニング → 回転 → 反転 → ROI の切り出し）に保存されます。
  これらの設定は `_info.json` に記録されます。
- 通常のフレームは 16 ビット符号なし整数（ORCA-spark は 12 ビットの値、0〜4095）。
- アナログインテグレーションの結果は 32 ビット符号なし整数（設定により 16 ビット）。
- すべてリトルエンディアン、非圧縮です。

## 2. TIFF 連番

- 1 フレーム 1 ファイル、グレースケール、非圧縮。ImageJ / Fiji、HiPic、Python（tifffile）などで開けます。
- 名前は命名規則で決まります。既定は HiPic の TIFF シーケンスと同じ `接頭辞 + 3 桁の番号 + .tif`
  （`image001.tif, image002.tif …`。1000 枚目以降は `image1000.tif` と桁が増えます）。
- 命名規則の書式：`{prefix}` は接頭辞、`{num}` は番号。`{num:04d}` で 4 桁ゼロ埋め。

## 3. HIS（HiPic シーケンス）

HiPic のマニュアル付録「HIS image sequence file」の形式で、1 ファイルに全フレームを順に格納します。
各フレームは「64 バイトのヘッダ」「コメント」「画像データ」の順です。

| バイト | 型 | 内容 |
|---|---|---|
| 0–1 | char[2] | `IM` |
| 2–3 | uint16 | コメントの長さ（最初のフレームのみ。以降は 0） |
| 4–5 | uint16 | 幅 |
| 6–7 | uint16 | 高さ |
| 8–9 | uint16 | X オフセット（サブアレイ。ソフトビニング・回転・反転・ROI 切り出し時は 0） |
| 10–11 | uint16 | Y オフセット |
| 12–13 | uint16 | ファイル種別（1 = 8 ビット、2 = 16 ビット、3 = 32 ビット） |
| 14–17 | int32 | 画像の枚数（最初のヘッダのみ。記録終了時に書き込み。以降は 0） |
| 18–21 | — | 0 |
| 22–29 | double | タイムスタンプ（カメラの時刻、秒） |
| 30–33 | int32 | マーカー（0） |
| 34–63 | — | 予約（0） |
| 64– | char[] | コメント（HiPic のステータス文字列、UTF-8） |
| 続き | uint16 / uint32 | 画像データ（幅 × 高さ、上の行から） |

コメントは HiPic と同じ `[Application]` `[Camera]` `[Acquisition]` `[DisplayLUT]` `[Scaling]` `[Comment]`
の各節からなり、日時・露光時間・ビニング・サブアレイ・トリガー・型名などが入ります。

Python で読む例：

```python
from dcview.hisfile import read_his
frames, timestamps, comment = read_his("image001.his")   # frames: (枚数, 高さ, 幅)
```

## 4. ITEX IMG（1 枚の画像、IMG 連番）

HiPic の単一画像形式です（「現在の画像を保存」、`ImgSave(current,IMG,…)`、記録先「IMG連番」、RAM の「IMG連番で保存」）。
IMG 連番では 1 フレームごとにこの形式の 1 ファイルになります。
先頭 64 バイトのヘッダ（`IM`、コメント長、幅、高さ、オフセット、種別 2 = 16 ビット / 3 = 32 ビット）、
コメント（ステータス文字列）、画像データの順です。サブアレイのオフセットは、回転・反転・切り出し・ソフトビニングをした画像では 0 になります（HIS と同じ）。

## 5. `_log.csv`（記録ごと）

TIFF・IMG 連番は `最初のファイル名_log.csv`（例 `image001_log.csv`）、HIS は `ファイル名_log.csv`。

```
file,frame,time_ms,framestamp          ← TIFF 連番（HIS には file 列なし）
image001.tif,0,0.000,0
image002.tif,1,15.408,1
```

| 列 | 内容 |
|---|---|
| file | ファイル名（TIFF・IMG 連番のみ） |
| frame | 最初のフレームを 0 とした通し番号 |
| time_ms | 最初のフレームからの経過時間 [ms]（カメラのタイムスタンプ、小数点以下 3 桁） |
| framestamp | カメラのフレーム番号を最初のフレーム基準にしたもの。1 より大きい飛びは取りこぼし |

## 6. `_info.json`（記録ごと）

| キー | 内容 |
|---|---|
| camera, serial | 型名・シリアル番号 |
| exposure_s, gain, binning, subarray | 露光時間 [s]、ゲイン、ビニング、サブアレイ（x, y, 幅, 高さ。オフなら null） |
| trigger, trigger_positive | トリガー種別、極性（true = 正） |
| width, height | 保存画像の幅・高さ（向きを適用した後） |
| soft_binning | ソフトビニング [横, 縦] |
| rotation, flip_h, flip_v | 画像の向き（時計回りの回転角、左右反転、上下反転） |
| roi_crop | ROI だけ保存したときの切り出し範囲 [x, y, 幅, 高さ]（ビニング・向きを適用した後の座標）。全体なら null |
| background | バックグラウンド減算の設定：`file`（背景画像）、`subtract_on_display`（表示で減算していたか）、`offset`、`applied_to_saved_data`（保存データに適用したか。連続記録は常に false = 生データ） |
| camera_properties | 記録開始時のカメラの全プロパティ。1 項目は `id`（16 進）、`name`、`value`、あれば `text`（値の意味）と `unit` |
| format | `TIFF` / `HIS` |
| first_file, last_file | 最初と最後のファイル名 |
| frames_written | 書いた枚数 |
| his_write_mode | HIS の書き方（`unbuffered` キャッシュを通さない／`parallel` 同時書き込み／`simple` 1 枚ずつ） |
| frames_dropped_queue | 書き出しが追いつかず捨てた枚数（通常 0） |
| buffer_frames | 書き出しバッファの大きさ（枚） |
| buffer_peak_frames / buffer_peak_gb | 書き込み待ちが最も多かったときの枚数と容量 |
| framestamp_gaps | framestamp の飛びの回数（取りこぼしの目安） |
| started | 記録開始の日時（PC の時刻） |
| first_frame_timestamp_s, first_framestamp | 最初のフレームのカメラのタイムスタンプ [s] と framestamp（`_log.csv` の基準） |
| source, ram_wrap | RAM から保存した場合のみ（`RAM`、ラップアラウンドの有無） |

## 7. プロファイル（.prf / .csv）

「プロファイル保存…」で HiPic プロファイル形式（.prf）または CSV に保存します。

- .prf：`;` で始まる 5 行のヘッダ（形式名、作成ソフト、ROI 座標 x1,y1,x2,y2、点数・種類〔1 = ライン、2 = 水平積算、3 = 垂直積算〕、単位）
  に続いて `位置,値` の行。
- .csv：1 行目 `x,value`、以降 `位置,値`。

## 8. 設定ファイル（dcview_settings.json）

DCView のフォルダ（exe 版は DCView.exe と同じフォルダ）にある JSON です。
主な項目は [取扱説明書 11 章](MANUAL.md#11-設定ファイル) を参照してください。
