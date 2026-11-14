# Molevia ワークフローガイド

Moleviaは、現在開いているdocumentの種類と操作目的に応じてワークフローを切り替えます。

## 分子編集ワークフロー

XYZ、MOL、SDF、PDB、Gaussian inputなどの編集可能な分子を作成・修正するためのワークフローです。

主な操作:

1. 構造ビルダーで原子・結合・官能基を追加します。
2. 画面上で原子を選択し、結合長・結合角・二面角を編集します。
3. 必要に応じてQuick Cleanで局所構造を整えます。
4. Undo/Redoで変更を確認して保存します。

## 計算入力セットアップワークフロー

Gaussian入力などの計算入力を作成するワークフローです。

主な操作:

1. job type、method、basis、電荷、多重度、Link0 directiveを設定します。
2. routeプレビューと入力全体のプレビューを確認します。
3. 保存や投入の前に検証メッセージを確認します。
4. 選択原子からModRedundant制約やrelaxed scanを作成します。
5. built-inまたはuser templateを適用して入力を生成します。

### GRRM17 / AFIR入力

GRRM17を選択すると、MIN、FREQ、SADDLE、IRC、MC-AFIR、SC-AFIR、DS-AFIR、LUP、RePATH、ReStruct、ReEnergyの入力を生成できます。ジョブ種別欄は直接入力もできます。選択したジョブに必要な入力はジョブ種別の直下に表示されます。SC-AFIRでは`GAMMA`と必要に応じて`Target`原子番号を、MC-AFIRでは原子ごとのpart番号、2つのフラグメント、`NFault`または`NSample`を指定します。DS-AFIRでは初期構造と同じ原子数・元素順のReactant座標を入力します。

ジョブタイプタブの**Add Interaction設定**では、MINなどの通常ジョブにも任意の`Add Interaction`ブロックを追加できます。`Target`または`Fragm.1`／`Fragm.2`と`GAMMA`を指定します。SC-AFIRとMC-AFIRではこのブロックは必須のため、チェックを外せません。

生成した`.com`のプレビューで`Options`、`Add Interaction`、`END`の順序を確認して保存してください。詳細設定の**GRRM17 ガイド付きオプション**では、選択したジョブに適した探索停止条件、最適化、経路、再精密化、電子状態、熱力学の項目を追加できます。

複数行構文は**ブロック構文**から追加します。`Add Interaction`は2成分・3成分・SC-AFIR向け雛形を選べ、`Fragm.n`、成分対（`1 2`、負の力は`1 2 -`）、`GAMMA=c`または段階的な`GAMMA=c set d`を編集できます。`Bond Condition`と`PriorityPath`は`i j plus`／`i j minus`を1行ずつ、`ReadMultipleInFile`は前計算名を1行ずつ指定します。`ATOM MASS`は対象原子ごとに質量を1行ずつ指定します。

`External Atoms`と`Frozen Atoms`は原子番号で選択しますが、出力ではGRRMの仕様どおり各見出しの下に対応する座標を置きます。`Product`座標はFREQおよびSC-AFIR、`Reactant`座標はDS-AFIRで使用します。MoleviaはGRRM17を実行しません。インプットテキストのプレビューは保存される入力内容だけを表示します。

## 計算結果ビューアワークフロー

Gaussian、ORCA、PSI4、xTB、Q-Chem、CP2K、FCHK、Cube、Moldenなどの計算結果はread-only documentとして開きます。

主な操作:

1. 結果ダッシュボードで終了状態、エネルギー、警告、raw logの参照位置を確認します。
2. 最適化履歴やmulti-frame fileはtrajectory controlで確認します。
3. IR/Ramanの振動モードやスペクトルを解析します。
4. MO、電荷、NMR、双極子、表面解析からproperty tableや3D overlayを表示します。
5. 構造を変更する場合は編集用コピーを作成します。

## 結晶ビューアワークフロー

CIFはread-onlyの結晶documentとして開きます。

主な操作:

1. CIF診断でdisorder、occupancy、欠損H、特殊な原子価、special position、対称性の問題候補を確認します。
2. Packingプリセット、選択分子の周囲、接触に基づく展開、シェル展開から周辺環境を確認します。
3. 相互作用エクスプローラで接触表、3D強調表示、ラベル、対称操作、CSVを扱います。
4. ADP、occupancy、disorder、XRD、void、Miller面、多面体、morphologyを解析します。
5. 論文図向け結晶書き出しから透過背景／高解像度図を作成します。

## トラジェクトリビューアワークフロー

複数構造を含むXYZ/SDFや最適化履歴を表示します。

主な操作:

1. frame slider、表、再生／一時停止、速度設定でtrajectoryを確認します。
2. 利用可能な場合はエネルギープロットを確認します。
3. 個別の構造を編集する場合は現在のframeから編集用コピーを作成します。ファイルの親ノードから「複数構造の編集用コピーを作成」を選ぶと、全frameをひとつの編集可能なセットとして複製できます。
4. 複数構造ファイルの親ノードを選択すると、座標情報タブで「全構造を連結XYZで表示」を選択できます。編集用セットでは親ノードのメニューから構造の追加とXYZ保存、子ノードのメニューから個別構造の削除を行えます。

## read-onlyポリシー

計算ログ、CIF、FCHK、Cube、複数構造XYZ、複数構造SDFはread-onlyです。証拠となる元ファイルの誤編集を防ぐための仕様です。構造編集が必要な場合はコンテキストメニューから編集用コピーを作成してください。
