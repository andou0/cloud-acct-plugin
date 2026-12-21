# cloud-acct

経理などの業務を [Claude Code](https://claude.com/claude-code) で行うためのプラグイン。業務フォルダを決まった設計で作り、業務ごとの手順をスキルとして足していける。売上請求書PDFから MF仕訳帳インポートCSV、通帳の画像・PDFから MF自動連携インポートCSVを作るスキル付き。

- 対応: macOS・Windows
- 必要なもの: Claude Code、python3（入れ方は [プラグインの README](plugins/cloud-acct/README.md)）

## 入れ方

Claude アプリ（デスクトップ版）で次のとおりにする（ターミナルは使わない）。

1. 左上の `</>`（Code）に切り替えてから、左のメニューの「プラグイン」を開く
2. 右上の「追加」→「マーケットプレイスを追加」→「リポジトリから追加」を選ぶ
3. `andou0/cloud-acct-plugin` と入力して「同期」を押す
4. 「Cloud acct」が出たら「追加」（「このコンピューターに追加」と出ることもある）を押し、確認の画面で「続ける」を押す（プラグインの画面に「開発者不明」と出るが、そのまま使える）
5. 新しいセッションの入力欄で `/` を打ち、`cloud-acct:new-project` が候補に出れば完了（出なければアプリを再起動する）

新しい版が出たら、「プラグイン」→「Skills」→「Cloud acct」を開き、右上の「更新」を押す（押したあとに始めたセッションから新しい版になる）。「更新」が押せないときは、その左の「…」→「アップデートを確認」を押してから「更新」を押す。

ターミナルで入れるときは次のとおり。

```bash
# マーケットプレイスを登録して、プラグインを入れる
claude plugin marketplace add andou0/cloud-acct-plugin
claude plugin install cloud-acct@cloud-acct
# 新しい版に更新する（終わったらアプリを再起動）
claude plugin marketplace update cloud-acct
claude plugin update cloud-acct@cloud-acct
```

## 使い方

1. 業務用の空のフォルダを Claude Code で開き、「新しい業務フォルダを作って」と伝える（`/cloud-acct:new-project`）
2. 売上請求書のPDFを `claude/in/` に置き、「請求書からMFの仕訳を作って」と伝える（`/cloud-acct:sales-invoice`）。初回は読み取り方と科目を質問して決め、`claude/settings/売上請求書.md` に残す
3. 通帳の画像・PDF（入出金明細書のPDFも）を `claude/in/` に置き、「通帳からMF自動連携用のCSVを作って」と伝える（`/cloud-acct:bank-statement`）。残高を1行ずつ検算してから、MFの「連携サービスから入力」で取り込むCSVを作る（何行目から・何行目まで取り込むかを選べる）
4. MF の仕訳帳から書き出したCSV（「エクスポート」→「MF形式」）を `claude/in/` に置き、「キャッシュフロー表を作って」と伝える（`/cloud-acct:cash-flow-statement`）。科目内訳付きのキャッシュフロー表（グラフ付きの Excel）を作る。未実現の仕訳も含む（MF のキャッシュフローレポートと同じ）。縦持ちテーブルだけ作るときは「仕訳帳を縦持ちにして」（`/cloud-acct:journal-long-table`）
5. 仕訳帳CSVと銀行の資金繰り表の書式（xlsx。公庫の資金繰り表など）を `claude/in/` に置き、「資金繰り表を作って」と伝える（`/cloud-acct:cash-management-table`）。選んだ月（何月から何月）を、書式の実績の列に書き込んだ Excel を作る（`claude/in/` ファイルをコピーして `claude/out/` に新たにファイルを作成する）。どの科目をどの項目に入れるかは、新しい書式のときに Claude が素案を `claude/settings/資金繰り表_{銀行名}(yyyymmdd更新).md` に作り、それを直して決める。2回目からは使う設定を選ぶ
6. 取引先からの支払請求書PDFを `claude/in/` に置き、「銀行振込データのCSVを作って」と伝える（`/cloud-acct:bank-transfer-csv`）。振込の設定（銀行ごとの形。楽天銀行の総合振込のひな形あり）と振込日を選ぶと、銀行にアップロードする振込データのCSVを `claude/out/` に作る。振込先の口座は `claude/settings/支払先(yyyymmdd更新).md` に登録する（一覧に無い取引先は請求書の振込先から足し、表で確かめてもらう）。ほかの銀行は「〇〇銀行の振込設定を作って」で設定の素案を作る
7. その会社だけの業務は「〇〇の業務をスキルにして」と伝えると、Claude が業務フォルダにスキルを作る

スキルの詳しい説明は [plugins/cloud-acct/README.md](plugins/cloud-acct/README.md)。

## ライセンス

[MIT](LICENSE)。無保証です。作ったCSVなどの内容は、取り込む前に必ず確かめてください。
