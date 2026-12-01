# cloud-acct

経理などの業務を [Claude Code](https://claude.com/claude-code) で行うためのプラグイン。業務フォルダを決まった設計で作り、業務ごとの手順をスキルとして足していける。売上請求書PDFから MF仕訳帳インポートCSVを作るスキル付き。

- 対応: macOS（Windows は現在未対応です）
- 必要なもの: Claude Code、python3（入れ方は [プラグインの README](plugins/cloud-acct/README.md)）

## 入れ方

ターミナルで次を実行し、Claude Code（アプリ）を再起動する。

```bash
# マーケットプレイスを登録する
claude plugin marketplace add andou0/cloud-acct-plugin
# プラグインを入れる
claude plugin install cloud-acct@cloud-acct
```

新しい版が出たら、次で更新する（終わったら再起動）。

```bash
claude plugin marketplace update cloud-acct
claude plugin update cloud-acct@cloud-acct
```

## 使い方

1. 業務用の空のフォルダを Claude Code で開き、「新しい業務フォルダを作って」と伝える（`/cloud-acct:new-project`）
2. 売上請求書のPDFを `claude/in/` に置き、「請求書からMFの仕訳を作って」と伝える（`/cloud-acct:uriage-seikyusho`）。初回は読み取り方と科目を質問して決め、`claude/settings/売上請求書.md` に残す
3. 新しい業務を足すときは「新しい業務スキルを作って」と伝える（`/cloud-acct:new-skill`）

スキルの詳しい説明は [plugins/cloud-acct/README.md](plugins/cloud-acct/README.md)。

## ライセンス

[MIT](LICENSE)。無保証です。作ったCSVなどの内容は、取り込む前に必ず確かめてください。
