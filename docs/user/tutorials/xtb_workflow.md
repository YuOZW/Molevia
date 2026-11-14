# xTBワークフロー

Moleviaはsingle-point、構造最適化、振動数相当の処理、制約、溶媒、電荷/UHF、GFN version選択、小規模MD template向けのxTB入力生成に対応します。

## 入力生成

**計算をセットアップ** を開き **xTB** を選択します。XYZファイルと必要に応じてcontrol textを保存できます。xTBはlocal実行に対応し、共通remote-job基盤からremote用job packageも作成できます。

## 結果表示

`xtb.log`、近傍の `xtbopt.xyz`、`charges`、`vibspectrum` を保守的に読み取り、共通の結果ダッシュボードmodelへ正規化します。
