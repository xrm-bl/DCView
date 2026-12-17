# DCView

浜松ホトニクスの DCAM-API 対応カメラ用のビューワー兼レコーダーです。
操作・保存形式・通信は HiPic に合わせてあります。 [English](README.en.md)

- ライブ表示、1 枚取得、アナログインテグレーション（積算）
- TIFF 連番、HiPic IMG 連番、HIS ストリーミング、RAM に取り込んで後で保存（命名規則は形式ごと）
- メインメモリの書き出しバッファ（ディスクやネットワークが一時的に遅れても取りこぼさない）
- 横長のヒストグラム／LUT、回転・反転、拡大とスクロール、飽和表示
- ROI（矩形・楕円・ライン）と統計、プロファイル、ROI の範囲だけ保存
- ソフトビニング（横・縦別、加算）
- 高速カメラ（CoaXPress）向けの並列処理。HIS は保存先（ローカル／ネットワーク）に合わせた書き方を自動で選択
- カメラなしの書き込み速度測定（`--bench-write`）、想定外のエラーの記録（`dcview_error.log`）
- HiPic RemoteEx 互換の TCP 制御
- 日本語／英語の画面

確認済み：Windows、DCAM-API 25.10.7045、ORCA-spark C11440-36U

## すぐ使う

```
git clone https://github.com/<アカウント>/DCView.git
cd DCView
py -m pip install -r requirements.txt
py test_dcam.py        （カメラから画像が取れるかの確認）
DCView.bat             （起動）
py main.py --dummy     （カメラなしで試す）
```

## 説明書

| 文書 | 内容 |
|---|---|
| [インストール手順](manual/ja/INSTALL.md) | 動作環境、DCAM-API・Python・DCView の入れ方、起動オプション |
| [取扱説明書](manual/ja/MANUAL.md) | 画面と操作、保存、設定ファイル、困ったとき、既知の制限 |
| [リモートコマンド説明書](manual/ja/REMOTE_COMMANDS.md) | 通信の形式、コマンド一覧、例、HiPic との違い |
| [保存ファイルの形式](manual/ja/FILE_FORMATS.md) | TIFF、HIS、IMG、ログ CSV、情報 JSON |
| [変更履歴](CHANGELOG.md) | 版ごとの変更 |

## ファイル構成

| ファイル | 内容 |
|---|---|
| `main.py` / `DCView.bat` | 起動 |
| `test_dcam.py` | 画面なしでのカメラ確認 |
| `remote_client.py` | リモートコマンドを試す対話式クライアント |
| `remote_his_series.py` | リモートコマンドの使用例：ファイル名を変えながら HIS を続けて記録 |
| `build_exe.bat` | exe 版（PyInstaller）を作る |
| `dcview/dcam.py` | DCAM-API の ctypes ラッパー |
| `dcview/acquisition.py` | 取得スレッド |
| `dcview/recorder.py` | TIFF／HIS／RAM 記録、アナログインテグレーション |
| `dcview/hisfile.py` | HIS・IMG 形式 |
| `dcview/processing.py` | ソフトビニング・回転・反転・ROI 切り出し |
| `dcview/roi.py` | ROI・プロファイル |
| `dcview/remote.py` | RemoteEx 互換サーバ |
| `dcview/gui.py` | 画面 |
| `dcview/i18n.py` | 日本語／英語の文言 |
| `dcview/dummy.py` | シミュレーション用カメラ |
| `dcview/directio.py` | キャッシュを通さない書き込み（ネットワークドライブ向け） |
| `dcview/theme.py` | ゾーンの色、チェックボックスの表示 |
| `dcview/errorlog.py` | エラーの記録 |
| `dcview/bench.py` | 書き込み速度の測定 |

DCAM-API・DCAM-SDK と浜松ホトニクスの資料は含めていません。浜松ホトニクスから入手してください。

## ライセンス

GNU General Public License v3.0（[LICENSE](LICENSE)）。

DCAM-API・HiPic・ORCA は浜松ホトニクス株式会社の製品・商標です。
DCView は浜松ホトニクスの製品ではなく、浜松ホトニクスとは関係のない独自のソフトウェアです。
