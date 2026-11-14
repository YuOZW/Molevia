# Remote Gaussianワークフロー

MoleviaのRemote Gaussianは、GaussianがGUIを動かすlocal PCではなく、remote workstationまたはclusterにインストールされている構成を想定しています。

## 最小ワークフロー

1. 分子を作成または開きます。
2. **計算をセットアップ** を開き **Gaussian** を選択します。
3. method、basis、電荷、多重度、Link0、ModRedundant設定を確認します。
4. 実行タブでリモートプロファイルJSONを選択します。
5. 生成される入力と投入スクリプトをプレビューします。
6. jobを投入し、**ツール > リモートジョブダッシュボード...** から監視します。
7. ダッシュボードから状態更新、ログ末尾表示、キャンセル、ダウンロード、結果の取り込み／表示を行います。

## 認証ポリシー

Moleviaはpasswordやprivate-key passphraseを保存しません。OpenSSH、SSH config alias、`ssh-agent` はMoleviaの外で設定してください。

## スケジューラ対応

remote coreはshell、Slurm、PBS向けのスクリプト生成に対応します。queue policy、module名、Gaussianコマンドはサイトごとに異なるため、実環境では手動確認してください。
