# PSI4ワークフロー

PSI4はMoleviaの対応計算プログラムです。molecule block、memory/thread設定、method/basis、energy/optimization/frequency driverを含むPSI4入力を生成できます。

## 最初に確認する項目

1. 計算セットアップ画面で **PSI4** を選択します。
2. 電荷、多重度、メモリ、thread数、method、basisを確認します。
3. 生成した入力ファイルを保存します。
4. 使用環境に応じてlocalまたはremoteで実行します。
5. 出力をMoleviaで開き、存在する範囲でエネルギー、構造、振動数、電荷、双極子を確認します。

parserは保守的に動作し、未対応セクションがあってもファイル全体の読み込みを失敗させない方針です。
