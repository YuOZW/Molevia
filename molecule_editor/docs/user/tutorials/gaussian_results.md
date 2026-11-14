# Gaussian計算結果

Gaussian log/outまたはFCHKを開くと、元ファイルに存在する範囲でjob概要、エネルギー、最適化構造、振動数、スペクトル、電荷、双極子、MO、ボリュームデータを確認できます。

## スペクトル

IR/RamanおよびTD-DFT解析は計算結果ツールから利用できます。TD-DFT吸収スペクトルは **Energy (eV)** と **Wavelength (nm)** を表示軸として選択できます。Gaussianブロードニングの定義自体はエネルギー領域で扱います。

## MOとボリューム解析

FCHKのMOグリッドは実装済みのGTO評価経路を使用します。Cube/FCHKのボリューム表示では、読み込んだdocumentが対応している範囲で電子密度、MO、ESP、等値面を生成できます。

ボリューム解析の手順は [Cube / ESP / 表面解析](help://topic/cube_esp_surface) を参照してください。

## 関連ヘルプ

- [計算入力セットアップ](help://topic/calculation_setup)
- [トラブルシューティング](help://topic/troubleshooting)
