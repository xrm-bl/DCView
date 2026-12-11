# DCView インストール手順

## 1. 動作環境

| 項目 | 内容 |
|---|---|
| OS | Windows 10 / 11（64ビット） |
| Python | 3.10 以上（exe 版を使う場合は不要） |
| カメラ | 浜松ホトニクスの DCAM-API 対応カメラ |
| ドライバ | DCAM-API（浜松ホトニクス） |
| メモリ | 8 GB 以上を推奨（RAM 記録を使う場合は記録枚数 × 1枚の容量 + 余裕） |

**確認済みの組み合わせ**：Windows、DCAM-API 25.10.7045、ORCA-spark C11440-36U（USB3.0）。
ほかの機種も DCAM-API で動く設計ですが、動作は確認していません。

DCView の実行に DCAM-SDK は不要です（DCAM-API のドライバに含まれる `dcamapi.dll` を直接使います）。

## 2. DCAM-API（カメラドライバ）を入れる

1. 浜松ホトニクスの DCAM-API のページからインストーラを入手し、実行します。
   カメラの接続方式（USB3、CoaXPress、Camera Link など）に合ったドライバを選びます。
2. カメラを接続し、電源を入れます。
3. DCAM-API に付属する確認用ツールでカメラが認識されていることを確認します（DCView の `test_dcam.py` でも確認できます）。

> DCAM-API・DCAM-SDK と浜松ホトニクスの資料は DCView に含めていません。各自で浜松ホトニクスから入手してください。

## 3. DCView を入れる

### 方法 A：exe 版（Python 不要）

1. 配布された `DCView` フォルダを任意の場所（例：`C:\tools\DCView`）にコピーします。
2. `DCView.exe` をダブルクリックして起動します。

`DCView.exe` は同じフォルダの `_internal` フォルダを使って動きます。exe だけを別の場所へコピーすると
「Failed to load Python DLL … 指定されたモジュールが見つかりません」と出て起動しません。
デスクトップなどから起動したいときは、コピーではなくショートカットを作ってください（4 章の最後）。

### 方法 B：Python 版

1. **Python を入れる**
   python.org から Windows 用インストーラ（64-bit）を入手し、最初の画面で
   **「Add python.exe to PATH」にチェック**を入れて「Install Now」を押します。
   winget が使える場合は `winget install Python.Python.3.12` でも入ります。
   インストール後はコマンドプロンプトを開き直してください。
2. **DCView のファイルを置く**
   GitHub から取得（`git clone` または ZIP をダウンロードして展開）し、任意のフォルダ（例：`C:\tools\DCView`）に置きます。
3. **必要なライブラリを入れる**
   ```
   cd C:\tools\DCView
   py -m pip install -r requirements.txt
   ```
4. **実機の確認**（画面なしでカメラから画像が取れるかを確認）
   ```
   py test_dcam.py
   ```
   次のように表示されれば成功です。
   ```
   camera #0: C11440-36U  S/N: 000123  [USB3]
   model   : C11440-36U
   ...
   frames 200 in 3.11s = 64.2 fps, framestamp gaps 0
   ```
5. **起動**
   `DCView.bat` をダブルクリック、または `py main.py`。

> `python` と入力して「Python」とだけ表示される場合、それは Windows の案内用ダミーです。`py` を使ってください。

### デスクトップにショートカットを作る（任意）

`DCView.bat`（または `DCView.exe`）を右クリック →「その他のオプションを表示」→「送る」→「デスクトップ（ショートカットを作成）」。

## 4. 起動オプション

| コマンド | 内容 |
|---|---|
| `py main.py` | 通常起動（カメラが複数あれば選択画面） |
| `py main.py --index 1` | 選択画面を出さずに #1 のカメラを開く |
| `py main.py --lang en` | 英語表示で起動（`ja` / `en`） |
| `py main.py --dummy` | カメラなしのシミュレーションで起動（操作の練習・確認用） |

exe 版では `DCView.exe --index 1` のように同じオプションを使えます。

## 5. 通信機能を使う場合

- 同じ PC から使うだけなら設定は不要です（初期設定は「このPCのみ」）。
- 別の PC から操作する場合は、DCView の「通信」タブで受付範囲を「ネットワーク全体」にし、
  Windows ファイアウォールでポート 1001・1002（または python / DCView.exe）の受信を許可してください。
  詳しくは [リモートコマンド説明書](REMOTE_COMMANDS.md) を参照してください。

## 6. 困ったとき

- **「Failed to load Python DLL」と出て起動しない**：`_internal` フォルダのない `DCView.exe` を起動しています。
  `dist\DCView\DCView.exe`（配布フォルダの中の exe）を起動してください。
  以前の `build_exe.bat` で作った場合、`build\DCView\` にも作業途中の `DCView.exe` が残っていますが、これは起動できません。
- **予期しないエラー**：内容と時刻が DCView のフォルダの `dcview_error.log` に記録されます
  （書き込めない場所に置いた場合は `%LOCALAPPDATA%\DCView\`）。最初のエラーのときだけ画面にもお知らせが出ます。
  5 MB を超えると `dcview_error.old.log` に名前を変えて新しく始めます。不具合の報告にはこのファイルを添えてください。
- **書き込み速度を測る**：カメラなしで、保存先の書き込み速度を DCView の各書き方で測れます。
  `DCView.exe --bench-write D:\temp`（Python 版は `py main.py --bench-write D:\temp`）。`--gb 6`（1 回の量）、`--size 4096x2304`（画像サイズ）で変更できます。
  各試験はディスクへの書き込み完了まで測り、間に 10 秒休みます。最初の方式を最後にもう一度測るので、2 回目が大きく遅ければ
  ドライブ自体が途中で遅くなった（SSD の高速な領域を使い切ったなど）と分かります。
  結果は画面に出るほか、DCView のフォルダの `dcview_write_test.txt` に追記されます。試験用のファイルは最後に消えます。
- **保存が間に合わない（取りこぼしが出る）**：Windows Defender が保存ファイルを 1 枚ずつ検査していることがあります。
  保存先フォルダをウイルス対策の除外に加えると改善します。

## 7. 更新・アンインストール

- **更新**：新しい版のファイルで上書きします。設定は `dcview_settings.json` に残ります。
- **アンインストール**：DCView のフォルダを削除します。Python 版で入れたライブラリが不要なら
  `py -m pip uninstall numpy pyqtgraph PyQt6 tifffile`。

## 8. exe 版を自分で作る（開発者向け）

Python 版の環境で `build_exe.bat` を実行すると、`dist\DCView\` に exe 版のフォルダができます。
このフォルダごと配布します。作業用のファイルは一時フォルダ（`%TEMP%\dcview_build`）に作られ、終わると消えます。
同じ内容を 1 つにまとめた `dist\DCView-<版>-win64.zip` もできます。別の PC へはこの zip をコピーして展開すると速く確実です
（細かいファイルが約 200 個あるため、フォルダのままコピーすると時間がかかります）。
