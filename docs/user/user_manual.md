# Molevia ユーザーマニュアル

このマニュアルはMoleviaの主要ワークフローを簡潔にまとめたものです。詳細な化学機能はヘルプメニューの各トピックを参照してください。

## 1. ファイルを開く

**ファイル > 開く** またはドラッグ&ドロップでファイルを開きます。通常のOpen/Save/Exportダイアログは、最後に正常に使用したファイルフォルダをワークフロー間・再起動後も共有します。ダイアログをキャンセルしても履歴は変更されません。work/download directoryなどフォルダ選択専用ダイアログの履歴は分離されています。

Moleviaはdocument capabilityに応じてファイルを分類します。

- 編集可能な分子: XYZ、MOL、SDF、PDB、Gaussian inputなど
- read-only計算結果: Gaussian/ORCA/PSI4/xTB/Q-Chem/CP2K log、FCHK、Cube、Moldenなど
- read-only結晶: CIF
- multi-frame document: 複数構造XYZ/SDFやtrajectory

read-only documentの構造を変更するときは **構造編集用にコピーを作成** を使用します。

## 2. 分子編集

編集可能構造では、構造ビルダー、原子選択、結合操作、内部座標編集、Quick Clean、Undo/Redoを使用できます。原子を選択するとstatus barに距離、角度、二面角などが表示されます。

表示の回転操作は **編集 > 環境設定... > 表示・操作 > 回転操作** から左ドラッグ／右ドラッグを選択できます。

## 3. 計算入力の作成

**ツール > 計算をセットアップ** からGaussian、GRRM17、xTB、PSI4、LAMMPSなどの入力を作成します。入力プレビューと検証結果を確認してから保存／投入してください。GRRM17ではMIN、FREQ、SADDLE、IRC、MC-AFIR、SC-AFIR、DS-AFIR、LUP、RePATH、ReStruct、ReEnergyを選べ、必要に応じてジョブ名も直接入力できます。`Product`、`Reactant`、`External Atoms`、`Frozen Atoms`などの座標ブロックとOptionsブロックも生成・復元しますが、実行と結果読込はMoleviaの外部で、ご利用のライセンス済み環境にて行います。

Remote Gaussianではリモートプロファイル、投入プレビュー、リモートジョブダッシュボードを使用します。passwordやprivate-key passphraseはMoleviaに保存しません。

## 4. 計算結果の確認

計算結果はread-onlyで開きます。結果ダッシュボード、trajectory、IR/Raman/TD-DFTスペクトル、MO、電荷、NMR、双極子、Cube/ESP/表面解析などを元ファイルに存在するデータの範囲で使用できます。

電子密度の定量的な等値面では、exact GTO densityが利用できる場合に `0.001 e/bohr³` を既定値として使用します。fallback表示は相対プレビューとして区別されます。

## 5. 結晶解析

CIFでは単位胞、Packing、接触、ADP、occupancy、disorder、粉末XRD、void、Miller面、多面体、morphologyなどを確認できます。熱楕円体/ADPの設定で「ORTEP（クロス線）」スタイルを選ぶと、各楕円体の表面に主軸に沿った交差線を表示できます。結晶由来構造を編集する場合は編集用コピーを作成します。

## 6. ボリューム／表面解析

**ツール > ボリューム／グリッド管理** から保持中のgridを確認し、**Cube演算** でgrid演算、**Cube/ESP/表面解析** で等値面やESP mappingを行います。互換でないgrid同士を組み合わせる場合は、再サンプリングを明示的に有効化する必要があります。

## 7. 書き出し

**ファイル > 書き出し** から画像、回転フレーム、結晶図などを出力できます。結晶図では表示方向、Packingプリセット、単位胞フレーム、原子／接触ラベル、熱振動楕円体の表示方法を指定できます。

## 8. 設定と診断

**編集 > 環境設定...** で一般、ファイル読込、表示・操作、構造ビルダー、結晶、プログラムパスなどの設定を変更します。

問題が発生した場合は **ヘルプ > 診断情報...** を使用してください。システム、アクセラレーション、設定、描画キャッシュ、ログをまとめて確認できます。

## 9. ヘルプ

F1を押すと現在のワークフローに対応したヘルプを開きます。個別トピックはヘルプメニューから選択できます。
