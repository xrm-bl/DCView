# DCView リモートコマンド説明書

DCView は HiPic の RemoteEx と同じ方式の TCP コマンドで外部から操作できます。
既存の RemoteEx クライアントの多くはそのまま使えます（違いは 9 章）。

---

## 1. 準備

1. DCView の「通信」タブで「RemoteEx互換サーバを有効にする」にチェックを入れます。
2. 別の PC から操作する場合は、受付範囲を「ネットワーク全体」にし、必要なら「許可IP」を入れます
   （例 `192.168.1.10, 192.168.1.*`）。Windows ファイアウォールでポート 1001・1002 の受信を許可します。

**通信には認証がありません。信頼できるネットワークでのみ使ってください。**
既定の受付範囲は「このPCのみ」です。

## 2. 接続とやりとりの形式

| ポート | 用途 | 接続時に送られる文字列 |
|---|---|---|
| 1001（コマンド） | コマンドの送信と応答 | `RemoteEx Ready` + CR |
| 1002（データ） | 画像データ（`ImgDataGet`）の受信 | `RemoteEx Data Ready` + CR |

- コマンドは `コマンド名(引数1,引数2,…)` の形で、最後に CR（`\r`）を付けて送ります（LF でも可）。
- コマンド名・パラメータ名は大文字小文字を区別しません。
- 応答は `エラーコード,コマンド名[,値…]` + CR です。1 つのコマンドに 1 つの応答が返ります。
- コマンドは 1 つずつ順に処理されます（応答を受け取ってから次を送ってください）。

### エラーコード

| コード | 意味 | 例 |
|---|---|---|
| 0 | 成功 | `0,AcqStart` |
| 1 | 構文エラー | `1,AcqStart(,Invalid syntax` |
| 2 | 不明なコマンド・パラメータ | `2,Foo,Unknown command` |
| 3 | 今は実行できない | `3,CamParamSet,sequence running` |
| 4 | DCView からの自発的なメッセージ（3 章） | `4,Sequence finished,100,0` |
| 6 | 引数が足りない | `6,CamParamSet,Missing parameter` |
| 7 | 実行できない | `7,ImgSave,file exists: C:\data\one.tif` |
| 8 | 実行中のエラー | `8,…,<理由>` |
| 9 | データを送れない（データポート未接続） | `9,ImgDataGet,data port not connected` |
| 10 | 値が範囲外 | `10,CamParamSet,gain 0-240` |

## 3. DCView からのメッセージ

次のタイミングで、コマンドとは別に `4,…` が全コマンド接続に送られます。

| メッセージ | タイミング |
|---|---|
| `4,Sequence finished,枚数,取りこぼし数` | 連続撮影（TIFF／HIS／RAM）が終わったとき |
| `4,Save finished,枚数,0` | RAM の画像の保存（`SeqSave`）が終わったとき |

クライアントは応答を読むときに `4,` で始まる行を読み飛ばす（または別に処理する）ようにしてください。

## 4. コマンド一覧

### 4.1 全般

| コマンド | 応答の例 | 内容 |
|---|---|---|
| `Appinfo(type)` | `0,Appinfo,DCView` | アプリ名（設定 `remote_appinfo` で変更可） |
| `Appinfo(version)` | `0,Appinfo,DCView 1.2.3` | バージョン |
| `Appinfo(directory)` | `0,Appinfo,C:\tools\DCView` | DCView のフォルダ |
| `AppStart()` `AppEnd()` `AppShowEntry()` `Shutdown()` | `0,AppStart` | 互換のため受け付けます（何もしません） |
| `Status()` | `0,Status,idle` / `0,Status,busy,Live` | 全体の状態 |
| `Stop()` | `0,Stop` | 連続撮影を止めます |
| `AsyncCommandStatus()` | `0,AsyncCommandStatus,1,0,1,SeqStart` | 非同期コマンド（`AcqStart`、`SeqStart`、`SeqSave`）の進み具合。下の説明を参照 |
| `RemoteLogSet(1)` / `RemoteLogSet(0)` | `0,RemoteLogSet` | 通信ログのファイルへの保存を始める／やめる（DCView の拡張。8.1 節）。書けないときはコード 7 |
| `RemoteLogGet()` | `0,RemoteLogGet,1,C:\tools\DCView\log\remote_20261218.log` | 保存中なら `1`、していなければ `0`。続けて今日のログファイル名 |

`AsyncCommandStatus()` の応答は `iPending,iPreparing,iActive,sCommand` です（HiPic と同じ）。

| 状態 | 応答 |
|---|---|
| 何も動いていない | `0,0,0,` |
| 開始の応答は返したが、カメラの撮影開始がまだ終わっていない | `1,1,0,SeqStart` |
| カメラが動いている（外部トリガーなら、トリガー待ちか取り込み中） | `1,0,1,SeqStart` |

- 外部トリガーを使うときは、`SeqStart()` の応答のあと `iPreparing` が 0 になってからトリガーを出してください。
  それより前のトリガーは取りこぼします。
- `sCommand` は、連続撮影中は `SeqStart`、積算中とライブ中は `AcqStart`、RAM の保存中は `SeqSave` です。
- 連続撮影のあともライブを続ける設定のときは、撮影が終わっても `1,0,1,AcqStart` になります。
  撮影の終わりは `SeqStatus()` で確認してください。
- `SeqStatus()`、`AcqStatus()`、`Status()` は準備中も `busy` を返します（HiPic は準備中 `idle`）。

### 4.2 取得

| コマンド | 内容 |
|---|---|
| `AcqStart(Live)` | ライブ開始 |
| `AcqStart(Acquire)` / `AcqStart(SingleLive)` | 1 枚取得して停止 |
| `AcqStart(AI)` | アナログインテグレーション開始（積算枚数は `CamParamSet(AI,NrExposures,n)`） |
| `AcqStop()` / `AcqStop(5000)` | ライブ停止、積算の中止（引数は互換用） |
| `AcqStatus()` | `0,AcqStatus,idle` / `busy,Live` / `busy,AI` |
| `AcqParamSet(32BitInAI,1)` / `AcqParamGet(32BitInAI)` | 積算を 32 ビット画像で作る（0 で 16 ビット） |
| `AcqParamSet(MeanInAI,1)` / `AcqParamGet(MeanInAI)` | 積算を平均で出力（DCView の拡張） |
| `AcqParamsList()` | `0,AcqParamsList,2,32BitInAI,MeanInAI` |

### 4.3 カメラ設定

書式：`CamParamSet(場所,パラメータ,値)` / `CamParamGet(場所,パラメータ)`。
場所（`Live` `Acquire` `AI` `Setup` など）は互換のため受け付けますが、DCView では区別しません。

| パラメータ | 値の例 | 内容 |
|---|---|---|
| `Exposure` | `10ms` `200us` `0.5s`（単位なしは ms） | 露光時間。Get は `10 ms` の形で返します |
| `Gain` / `ContrastGain` | `0`〜`240` | ゲイン |
| `DefectCorrection` | `1` / `0` | 欠陥画素補正 |
| `TimingMode` | `Internal timing` / `External timing` | 内部／外部トリガー |
| `TriggerMode` | `Edge trigger` / `Level trigger` / `Synchronous readout` / `Software trigger` | トリガー種別 |
| `TriggerPolarity` | `pos.` / `neg.` | 極性 |
| `Binning` | `1 x 1` / `2 x 2`（`2` でも可） | ビニング |
| `ScanMode` | `Normal` / `Subarray` | サブアレイのオン・オフ |
| `HOffs` `HWidth` `VOffs` `VWidth` | 画素数 | サブアレイの位置と大きさ |
| `SoftBinning` | `4 x 2`（横 x 縦。`2` は `2 x 2`） | ソフトビニング。横 1〜64、縦 1〜16 の2のべき乗（DCView の拡張） |
| `NrExposures` | `1` 以上 | 積算枚数（`CamParamSet(AI,NrExposures,100)`） |
| `ClearOnStart` | `1` / `0` | 積算開始時にクリア（0 で前回に足し込み） |
| `CameraName` / `CameraInfo` | （Get のみ） | 型名／型名とシリアル番号 |

| `Dcam2SetupProp_名前` | 数値または値の名前 | DCAM のプロパティを名前で読み書きします。下の説明を参照 |

`CamParamsList()` で一覧を返します（上の表の項目に続けて、カメラが持つ DCAM プロパティが `Dcam2SetupProp_…` の形で並びます）。

**DCAM プロパティの読み書き**（HiPic と同じ書き方）

メニュー「カメラ」→「カメラパラメータ…」の一覧にあるプロパティは、どれも名前で読めます。

```
CamParamGet(Setup,Dcam2SetupProp_InternalFrameInterval)  → 0,CamParamGet,0.0333
CamParamGet(Setup,Dcam2SetupProp_TriggerSource)          → 0,CamParamGet,INTERNAL
CamParamGet(Setup,Dcam2SetupProp_TimingReadoutTime)      → 0,CamParamGet,0.0332
```

- 名前は一覧の「名前」欄のとおりです。大文字と小文字、空白、下線は区別しません（`INTERNAL FRAME INTERVAL` は `InternalFrameInterval` でも `internal_frame_interval` でも可）。
- 値に名前があるプロパティ（モードなど）はその名前を、それ以外は数値を返します。単位は一覧の「単位」欄のとおりです（時間は秒）。
- `DCam3SetupProp_…`、`DCam3AcqProp_…` と書いても同じです。
- カメラにないプロパティはコード 2 になります。使える名前はカメラの機種で変わります。
- 撮影中も読めます。

書き込みは `CamParamSet` で行います。

```
CamParamSet(Setup,Dcam2SetupProp_ReadoutSpeed,1)       → 0,CamParamSet
CamParamSet(Setup,Dcam2SetupProp_ReadoutSpeed,FAST)    → 0,CamParamSet
```

- 値は数値か、値の名前（モードのプロパティ。一覧の「値の意味」欄）で指定します。
- カメラが値を丸めることがあります。実際の値は `CamParamGet` で読み直してください。
- 範囲外の値と、知らない値の名前はコード 10 になります。
- 書き込めないプロパティ（一覧で書き込み不可のもの）はコード 7 になります。
- **DCView が自分の操作欄から設定しているプロパティは、この方法では書けません**（コード 7）。露光時間、ゲイン、ビニング、サブアレイ、
  トリガー（ソース・種類・極性）、欠陥補正です。上の表の `Exposure`、`Binning` などを使ってください
  （直接書くと画面の表示と食い違い、次に設定を適用したとき上書きされるため）。
- 連続撮影（記録）中は書けません（コード 7）。ライブ中にカメラが書き込みを断ったときは、ライブを一度止めて書き込み、ライブを再開します。
- 画像の大きさやビット数が変わるプロパティを書いた場合、DCView の表示（飽和値など）は自動では追従しません。
- 書いた値は DCView の設定ファイルには保存されません。カメラの電源を入れ直したときの扱いはカメラによります。

トリガー・ビニング・サブアレイを変えると、ライブ中なら自動で止めて再開します。撮影中は変更できません（コード 3）。

### 4.4 連続撮影（シーケンス）

| コマンド | 内容 |
|---|---|
| `SeqParamSet(StoreTo,HD <individual files, all modes>)` | 1 フレーム 1 ファイルで記録。TIFF か IMG かは `FirstImgToStore` の拡張子（`.tif` / `.img`）で決まります（`TIF`・`IMG` と書いても可） |
| `SeqParamSet(StoreTo,HD <streaming, LIVE only>)` | HIS に記録（`HIS` でも可） |
| `SeqParamSet(StoreTo,RAM)` | RAM に取り込み |
| `SeqParamSet(FirstImgToStore,C:\data\run001.his)` | 保存先フォルダ・接頭辞・開始番号・桁数（拡張子 `.his` / `.tif` で記録先も切り替え。HIS はこの名前そのままで保存） |
| `SeqParamSet(NoOfLoops,100)` | 枚数（0 = 停止まで。RAM は 1 以上） |
| `SeqParamSet(DoAcquireWrap,1)` | RAM のラップアラウンド |
| `SeqParamSet(SaveRoiOnly,1)` | 選択中の ROI の範囲だけ保存（DCView の拡張。`ImgSave` にも効きます） |
| `SeqStart()` | 撮影開始（すぐ `0,SeqStart` が返り、撮影は裏で進みます） |
| `SeqStatus()` | `0,SeqStatus,idle` / `busy,Live Streaming` / `busy,Sequence Acquisition` / `busy,Save Sequence` / `busy,Analog Integration` |
| `SeqStop()` | 撮影を止める |
| `SeqParamGet(NumberOfSamples)` | 記録した枚数（RAM なら RAM 内の枚数） |
| `SeqSave(HIS,C:\data\ram001.his,0)` / `SeqSave(TIF,C:\data\ram001.tif,1)` / `SeqSave(IMG,C:\data\ram001.img,0)` | RAM の画像を保存（最後の引数は上書き可否。すぐ応答が返り、保存は裏で進みます） |
| `SeqDelete()` | RAM の画像を破棄 |
| `SeqImgExist()` | RAM に画像があれば `1` |
| `SeqParamSet(CurrentSample,i)` / `SeqParamGet(CurrentSample)` | RAM の i 番目を表示 |
| `SeqParamGet(StoreTo)` / `(FirstImgToStore)` / `(NoOfLoops)` | 現在の設定 |
| `SeqParamsList()` | パラメータ一覧 |

- 同じ名前のファイルがあると `SeqStart` は `7,SeqStart,file exists: …` を返します（上書きしません）。
- 保存していない RAM の画像がある状態の `SeqStart`（RAM）は `7` になります。先に `SeqSave` か `SeqDelete` を。
- 撮影が終わると（「撮影が終わったらライブを止める」がオンなら）ライブも止まり、`4,Sequence finished,…` が届きます。

### 4.5 画像・ROI・解析

座標はすべて画面（＝保存画像）の座標です（回転・反転後）。

| コマンド | 内容 |
|---|---|
| `ImgSave(current,TIF,C:\data\one.tif,1)` | 表示中の画像を保存。形式は `TIF` / `TIFF` / `data2tiff` / `IMG`。最後の引数は上書き可否 |
| `ImgDataGet(current,data)` | 表示中の画像をデータポートへ送り、`0,ImgDataGet,幅,高さ,バイト数/画素,0` を返す（通常 2、32 ビット積算画像は 4。リトルエンディアン、上の行から順） |
| `ImgDataPointIntensityGet(current,x,y)` | 1 点の値 |
| `ImgRoiSet(current,番号,種類,x,y,dx,dy)` | ROI を作る・変える。番号 0〜9。種類：`0` 削除、`1` ポイント、`3` ライン（始点と終点までの差分）、`4` 矩形、`5` 全幅の矩形、`6` 全高の矩形、`7` 楕円（DCView の拡張）。名前（`Point` `Line` `Rect` `Ellipse` など）でも可。ポイントは dx・dy を省略可：`ImgRoiSet(current,2,Point,512,384)`。削除は座標を省略可：`ImgRoiSet(current,2,0)`。全削除：`ImgRoiSet(current,all,0)`（省略と `all` は DCView の拡張） |
| `ImgRoiGet(current,番号)` | `0,ImgRoiGet,4,100,100,200,150`（種類,x,y,dx,dy） |
| `ImgRoiSelectedRoiSet(current,番号)` / `ImgRoiSelectedRoiGet(current)` | 選択 ROI |
| `ImgRoiListGet(current)` | ROI の個数と番号：`0,ImgRoiListGet,3,0,1,4`（3 個、番号 0・1・4）。無いときは `0,ImgRoiListGet,0`（DCView の拡張） |
| `ImgRoiAnalyze(current,番号,種類)` | 既にある ROI の統計（画面の ROI統計と同じ値。DCView の拡張）。種類：`mean` `sd` `count`（合計） `min` `max` → `値,画素数`、`maxpos` → `最大値,画素数,x,y`（ラインは不可）、`all` → `平均,SD,最小,最大,合計,画素数`。ポイントはその画素の値（画素数 1）、ラインはライン幅の範囲。番号は `selected` も可。ROI が無い・画像の外のときはコード 10 |
| `ImgAnalyze(current,種類,形,x,y,dx,dy)` | 範囲内の解析。種類：`mean` `sd` `count`（合計） `min` `max` → `値,画素数`、`maxpos` → `最大値,画素数,x,y`。形：`0` 矩形、`1` 楕円 |
| `ImgCentroidGet(current)` / `ImgCentroidGet(current,しきい値)` | 表示中の画像全体の重心（強度で重みを付けた中心。DCView の拡張）：`0,ImgCentroidGet,x,y,重みの合計,使った画素数`。x・y は画素の番号で、小数 3 桁（画素の中心が整数。`ImgDataPointIntensityGet` や `maxpos` と同じ数え方）。しきい値（省略時 0）を指定すると、各画素の重みは「値 − しきい値」で、しきい値以下の画素は使いません。**背景があると重心は画像の中央へ引かれる** ので、背景より少し高いしきい値を指定してください。重みのある画素が無いときはコード 9。範囲を限るには `ImgAnalyze(current,centroid,形,x,y,dx,dy[,しきい値])`、既にある ROI には `ImgRoiAnalyze(current,番号,centroid[,しきい値])`（矩形・楕円・ポイント。ラインは不可） |
| `LutSetAuto()` | 自動コントラスト（1 回） |
| `DispParamSet(Rotation,90)` / `DispParamSet(FlipH,1)` / `DispParamSet(FlipV,0)` / `DispParamGet(…)` | 画像の向き（DCView の拡張。保存にも適用） |
| `DispParamSet(ShowRoi,0)` / `DispParamSet(ShowRoi,1)` / `DispParamGet(ShowRoi)` | 画像上の ROI を隠す・表示する（DCView の拡張）。隠していても ROI の作成・読み出し・統計はできます。リモートで ROI を作っても表示・非表示は変わりません |

## 5. 例

### 5.1 露光を変えて TIFF 連番を 100 枚

```
CamParamSet(Live,Exposure,20ms)          → 0,CamParamSet
SeqParamSet(StoreTo,HD <individual files, all modes>)
SeqParamSet(FirstImgToStore,D:\data\sample001.tif)
SeqParamSet(NoOfLoops,100)
SeqStart()                                → 0,SeqStart
                                          ← 4,Sequence finished,100,0
SeqStatus()                               → 0,SeqStatus,idle
```

### 5.2 外部トリガーで HIS に記録

```
CamParamSet(Setup,TimingMode,External timing)
CamParamSet(Setup,TriggerMode,Edge trigger)
CamParamSet(Setup,TriggerPolarity,pos.)
SeqParamSet(FirstImgToStore,D:\data\scan001.his)
SeqParamSet(NoOfLoops,1800)
SeqStart()
AsyncCommandStatus()  を 1,0,1,SeqStart になるまで確認（カメラがトリガー待ちになった）
  … トリガーを入れる …
SeqStatus()  を idle になるまで確認
CamParamSet(Setup,TimingMode,Internal timing)
```

### 5.3 RAM に取り込んでから保存

```
SeqParamSet(StoreTo,RAM)
SeqParamSet(NoOfLoops,500)
SeqStart()             ← 4,Sequence finished,500,0
SeqSave(HIS,D:\data\ram001.his,0)
SeqStatus() が idle になるまで待つ   ← 4,Save finished,500,0
SeqDelete()
```

### 5.4 積算して画像を受け取る

```
CamParamSet(AI,NrExposures,50)
AcqStart(AI)
AcqStatus()  を idle になるまで確認
ImgDataGet(current,data)   → 0,ImgDataGet,1920,1200,4,0   （データポートに 1920×1200×4 バイト）
```

## 6. 試し方（remote_client.py）

DCView に付属の対話式クライアントで、コマンドを手で試せます。

```
cd C:\tools\DCView
py remote_client.py                 （exe 版は remote_client.exe）
py remote_client.py 192.168.1.20    （別の PC の DCView に接続）
```

`>` に続けてコマンドを入力して Enter。`help` で例の一覧、`quit` で終了。
`ImgDataGet(current,data)` で受け取った画像は `remote_image.tif` に保存されます。

## 7. Python から使う例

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

### 7.1 HIS を続けて記録するスクリプト（remote_his_series.py）

付属の `remote_his_series.py` は、ファイルごとに次の手順を繰り返します（Python の標準ライブラリだけで動きます。exe 版は `remote_his_series.exe`）。

1. 記録先を HIS にして、ファイル名を設定
2. 内部トリガーにして待つ（既定 10 秒）
3. 外部トリガーにして待つ（既定 10 秒）
4. 撮影開始（`SeqStart`。カメラがトリガー待ちになるまで確認）
5. 撮影終了（`--frames` の枚数に達したとき、または `--duration` の秒数で停止）

```
py remote_his_series.py D:\data\scan --count 5 --frames 1800
      → D:\data\scan001.his 〜 scan005.his（各 1800 枚）
py remote_his_series.py D:\data\scan --count 3 --start 10 --duration 30
      → scan010.his 〜 scan012.his（開始から 30 秒で停止）
py remote_his_series.py --files D:\data\a.his D:\data\b.his --frames 100
      → ファイル名を個別に指定
```

| オプション | 内容 |
|---|---|
| `--count` `--start` `--digits` | ファイル数、開始番号、番号の桁数（既定 1、1、3） |
| `--files` | ファイル名を並べて指定（`.his` は省略可） |
| `--frames` | 1 ファイルの枚数。その枚数で自動的に終わります |
| `--duration` | 開始からこの秒数で止めます（`--frames` と併用すると早い方で終了） |
| `--wait-internal` `--wait-external` | 内部・外部トリガーに切り替えた後の待ち時間 [秒] |
| `--timeout` | `--frames` だけのとき、この秒数で終わらなければ止めてエラー終了（0 = 待ち続ける） |
| `--keep-external` | 最後に内部トリガーへ戻さない |
| `--host` `--port` | 接続先（既定 127.0.0.1、1001） |

同じ名前のファイルが既にあると `SeqStart` がコード 7 を返し、そこで終了します。Ctrl+C で撮影を止めて終了します。

## 8. 注意

- 応答はコマンドを実際に処理した後に返ります。カメラ設定の変更は数百 ms かかることがあります。
- `SeqStart` と `SeqSave` は開始の応答だけをすぐ返します。終わりは `SeqStatus()` または `4,…` のメッセージで確認してください。
- `ImgDataGet` はデータポートに接続していないとコード 9 になります。データを読み切ってから次のコマンドを送ってください。
- 画像は画面の向き（回転・反転後）です。

### 8.1 通信ログのファイル

通信の内容をファイルに残せます。リモートタブの「通信ログをファイルに保存する（日ごと）」をオンにするか、
`RemoteLogSet(1)` を送ります（オフは同じチェックか `RemoteLogSet(0)`）。チェックの状態は設定に保存され、次回の起動時にも
引き継がれます。

- 保存先は DCView.exe のあるフォルダの `log` フォルダ（無ければ作ります）。ファイルは日ごとに `remote_YYYYMMDD.log`
  （例：`log\remote_20261218.log`）。日付が変わると次の行から新しいファイルに書きます。同じ日は追記です。
- 1 行に 1 件。先頭は日時（ミリ秒まで）、続けて相手のアドレスとポート。`>` は受け取ったコマンド、`<` は返した応答です。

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

- 記録するもの：コマンドと応答、DCView からのメッセージ（`all (接続数) < 4,…`）、データポートへ送ったバイト数（画像の
  中身は記録しません）、接続・切断・接続の拒否、サーバの開始・停止、ログのオン・オフ（`GUI` か `remote command` か）。
- `RemoteLogSet(1)` 自身のコマンドの行は残りません（その応答から記録）。`RemoteLogSet(0)` は応答の代わりに `log off` の行が残ります。
- 状態を短い間隔で問い合わせ続けるとログが大きくなります（1 回の問い合わせで 2 行、約 130 バイト）。古いファイルは自動では消しません。
- フォルダに書き込めないときはログがオフになり、画面にエラーを表示します（`RemoteLogSet(1)` はコード 7）。

## 9. HiPic RemoteEx との違い

| 項目 | DCView |
|---|---|
| `Appinfo(type)` | `DCView` を返します。HiPic 専用の古いクライアントで必要な場合は設定 `remote_appinfo` を `HiPic` に |
| RAM シーケンス | `SeqSave` は DCView の RAM 記録の保存。シーケンスウィンドウの操作はありません |
| 記録先 | `RAM`、`HD <streaming…>`（HIS）、`HD <individual files…>`（TIFF 連番・IMG 連番）。DCIMG はありません |
| 取得モード | `Live` `Acquire` `SingleLive` `AI`。フォトンカウンティング（`PC`）はありません |
| 拡張 | `DispParamSet/Get`、`AcqParamSet(MeanInAI)`、`CamParamSet(…,SoftBinning,…)`、`SeqParamSet(SaveRoiOnly,…)`、ROI 種類 7（楕円） |
| 未対応 | 補正（バックグラウンド・シェーディング）、LUT の詳細設定、マクロ、上記以外のコマンド（コード 2 が返ります） |
