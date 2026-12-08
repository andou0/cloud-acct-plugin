# cloud-acct

経理などの業務を Claude Code で行うための業務フォルダを、決まった設計で作るプラグイン。

- `/cloud-acct:new-project` … 今のフォルダに業務フォルダの中身（CLAUDE.md・.claude/skills・claude/script・settings・in・out・tmp・archive）を作る。質問はしない
- `/cloud-acct:sales-invoice` … 業務フォルダの `claude/in/` の売上請求書PDFから、MF仕訳帳インポートCSVを `claude/out/` に作る。読み取り方と科目は会社ごとに `claude/settings/売上請求書.md` に登録する（初回は質問して決める）。プラグインを更新すると手順は新しくなり、登録した設定はそのまま残る
- `/cloud-acct:bank-statement` … 業務フォルダの `claude/in/` の通帳の画像・PDF（入出金明細書のPDFも）を Claude が読み取り、残高を1行ずつ検算して、MFの「連携サービスから入力」で取り込むCSVを `claude/out/` に作る。口座と前回取り込んだところ（最終日・最終残高）は会社ごとに `claude/settings/普通預金.md` に残す。科目は付けない（MF の自動仕訳ルールで付ける）
- その会社だけの業務は「〇〇の業務をスキルにして」と伝えると、Claude が業務フォルダの `.claude/skills/` に作る（名前は英語。ひな形は `claude/tmp/tmp_SKILL.md`）

必要なもの: macOS か Windows（Windows は動作をまだ確かめていません）、Python 3。

### Mac

python3 が入っているかは、ターミナル（「アプリケーション」→「ユーティリティ」→「ターミナル」）で次を実行するとわかる。`Python 3.…` と出れば入っている。

```bash
python3 --version
```

入っていない Mac では、初めて python3 を使うとき（上のコマンドや、スキルの実行時）に「"python3"コマンドを実行するには、コマンドライン・デベロッパ・ツールが必要です。ツールを今すぐインストールしますか？」という画面が出る。

1. 「インストール」を押す（「Xcode を入手」は押さない。Xcode 本体は要らない）
2. 使用許諾の画面で「同意する」を押す
3. 終わるまで待つ（数分〜十数分。Apple の無料のツール）
4. 「ソフトウェアがインストールされました」と出たら「完了」を押し、Claude に「もう一度やって」と伝える

### Windows

Claude Code を Windows で使うには Git for Windows（https://git-scm.com/downloads/win）が要る（Claude Code がコマンドを実行するのに使う）。

Python が入っているかは、PowerShell（スタートメニューで「PowerShell」と検索）で次を実行するとわかる。`Python 3.…` と出れば入っている。Microsoft Store が開く・「見つかりません」と出るときは入っていない。

```powershell
python --version
```

入っていなければ、https://www.python.org/downloads/ から Windows 用をダウンロードしてインストールする。

1. 最初の画面の下にある「Add python.exe to PATH」にチェックを入れる（入れないと Claude Code から使えない）
2. 「Install Now」を押し、終わるまで待つ
3. Claude Code を起動し直し、Claude に「もう一度やって」と伝える

Windows では、スキルの手順の `python3` を Claude が `python`（無ければ `py`）に読み替えて実行する。

### pdfplumber

売上請求書のスキルは、PDFの文字を読み取るのに `pdfplumber`（Python のライブラリ）を使う。入っていないときは、初めて使うときに Claude が入れてよいかを聞き、許可すると次のコマンドを実行する（自分でターミナルから実行してもよい）。

```bash
python3 -m pip install pdfplumber
```

Windows では `python -m pip install pdfplumber`。

普通預金のスキルは、文字の入ったPDFなら `pdfplumber` で文字を読み、無ければ（画像・スキャンしたPDF）Claude が画像として読む。`pdfplumber` が無くても使える。

ID・パスワードは、ログインする業務を初めて実行したときに出る入力画面で本人が入力する（`.env` はそのときに作られる）。プラグインにも Claude にも認証情報は含めない。

ライセンス: MIT（リポジトリの `LICENSE`）。無保証で、作ったCSVなどの内容は使う人が確かめる。
