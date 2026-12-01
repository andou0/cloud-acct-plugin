# cloud-acct

経理などの業務を Claude Code で行うための業務フォルダを、決まった設計で作るプラグイン。

- `/cloud-acct:new-project` … 今のフォルダに業務フォルダの中身（CLAUDE.md・.claude/skills・claude/script・settings・in・out・tmp・archive）を作る。質問はしない
- `/cloud-acct:sales-invoice` … 業務フォルダの `claude/in/` の売上請求書PDFから、MF仕訳帳インポートCSVを `claude/out/` に作る。読み取り方と科目は会社ごとに `claude/settings/売上請求書.md` に登録する（初回は質問して決める）。プラグインを更新すると手順は新しくなり、登録した設定はそのまま残る
- `cloud-acct:login-setup` … ID・パスワードでログインする業務を初めて行うときに、Claude が自動で使う（一覧には出ない）。会社の略称を聞き、ID・パスワードを `~/.claude/envs/{略称}.env` に保存して使う設定にする（Claude はこのフォルダを読み書きできない設定にする）
- その会社だけの業務は「〇〇の業務をスキルにして」と伝えると、Claude が業務フォルダの `.claude/skills/` に作る（名前は英語。ひな形は `claude/tmp/tmp_SKILL.md`）

必要なもの: macOS（Windows は現在未対応です）、python3。

python3 が入っているかは、ターミナル（「アプリケーション」→「ユーティリティ」→「ターミナル」）で次を実行するとわかる。`Python 3.…` と出れば入っている。

```bash
python3 --version
```

入っていない Mac では、初めて python3 を使うとき（上のコマンドや、スキルの実行時）に「"python3"コマンドを実行するには、コマンドライン・デベロッパ・ツールが必要です。ツールを今すぐインストールしますか？」という画面が出る。

1. 「インストール」を押す（「Xcode を入手」は押さない。Xcode 本体は要らない）
2. 使用許諾の画面で「同意する」を押す
3. 終わるまで待つ（数分〜十数分。Apple の無料のツール）
4. 「ソフトウェアがインストールされました」と出たら「完了」を押し、Claude に「もう一度やって」と伝える

売上請求書のスキルは、PDFの文字を読み取るのに `pdfplumber`（Python のライブラリ）を使う。入っていないときは、初めて使うときに Claude が入れてよいかを聞き、許可すると次のコマンドを実行する（自分でターミナルから実行してもよい）。

```bash
python3 -m pip install pdfplumber
```

ID・パスワードは、ログインする業務を初めて実行したときに出る入力画面で本人が入力する（`.env` はそのときに作られる）。プラグインにも Claude にも認証情報は含めない。

ライセンス: MIT（リポジトリの `LICENSE`）。無保証で、作ったCSVなどの内容は使う人が確かめる。
