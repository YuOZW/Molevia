# LAMMPSワークフロー

LAMMPSは量子化学プログラムではなく、MDとtrajectoryを扱う対象として位置付けています。

## 入力生成

Moleviaは保守的な `molecule.data` と `in.lammps` のひな形を生成できます。force-field係数は自動割り当てされないため、本計算の前にユーザーが確認・設定する必要があります。

## 結果表示

一般的なLAMMPS thermo logと `ITEM:` dump trajectoryを読み込み、frame、timestep、unit-cell bounds、原子座標を共通trajectory modelへ格納します。
