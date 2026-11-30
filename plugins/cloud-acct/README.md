# cloud-acct

会計業務を Claude Code で行うための業務フォルダを、決まった設計で作るプラグイン。

- `/cloud-acct:new-project` … 今のフォルダに業務フォルダの中身（CLAUDE.md・.claude/skills・claude/script・in・out・tmp・archive・売上請求書の見本スキル）を作る。質問はスキル名の頭に付ける記号（接頭辞）の1つだけ
- `/cloud-acct:new-skill` … 業務フォルダに新しい業務スキル（`{接頭辞}-{英字名}`）を雛形から作り、CLAUDE.md の目次に1行足す。ID・パスワードでログインする業務なら、そのときに1回だけ ID・パスワードを使う準備をする（会社の略称を聞き、`~/.claude/envs/{略称}.env` を使う設定にする。Claude はこのフォルダを読み書きできない設定にする）

必要なもの: macOS、python3（売上請求書の見本スキルは `pdfplumber` を使う）。
ID・パスワードは、ログインする業務を初めて実行したときに出る入力画面で本人が入力する（`.env` はそのときに作られる）。プラグインにも Claude にも認証情報は含めない。
