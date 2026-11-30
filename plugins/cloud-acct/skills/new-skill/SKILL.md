---
name: new-skill
description: "業務フォルダに新しい業務スキル（.claude/skills/{接頭辞}-{英字名}/SKILL.md）を雛形から作り、CLAUDE.md の目次に1行足す。新しい業務を追加するとき・業務をスキルにするときに使う"
---

# 業務スキルの追加

> プラグインの雛形（`${CLAUDE_PLUGIN_ROOT}/templates/skill/SKILL.md`）から、今の業務フォルダにスキルを1つ作る

1. 今のフォルダの直下に `CLAUDE.md` と `.claude/skills/` があるか確かめる。無ければ停止し、業務フォルダで起動し直すか、先に `new-project` を行うよう伝える
2. 接頭辞は `CLAUDE.md` の「業務の目次（スキル）」の既存スキル名から取る。目次が空なら、ユーザーに聞く
3. ユーザーに次を聞く（推測で埋めない）
   1. 業務名（日本語。例: 売上請求書 MF仕訳帳CSV作成）
   2. 英字名（略さず中身が分かる名前。例: `uriage` ではなく `uriage-csv-sakusei`）。案を出してユーザーに選んでもらってよい
   3. この業務で、ID・パスワードを入れてログインするか（例: ネットバンキング・会計ソフトのサイトに入る）。選択肢は「ログインしない」「ログインする」
4. `.claude/skills/{接頭辞}-{英字名}/` が既にあれば停止して報告する（上書きしない）
5. 雛形をコピーし、`name`・`description`・見出しを書き換える（`{会社名}` は業務フォルダの名前。`CLAUDE.md` に `~/.claude/envs/{略称}.env` があればその略称）

```bash
# 雛形をスキルのフォルダにコピーする（既存は上書きしない）
mkdir -p ".claude/skills/{接頭辞}-{英字名}" && cp -n "${CLAUDE_PLUGIN_ROOT}/templates/skill/SKILL.md" ".claude/skills/{接頭辞}-{英字名}/SKILL.md"
```

6. 3-3 で「ログインする」と答え、業務フォルダに `claude/script/env_loader.py` が無ければ、このスキルと同じフォルダの `login-setup.md`（`${CLAUDE_PLUGIN_ROOT}/skills/new-skill/login-setup.md`）を読み、そのとおりに ID・パスワードの準備をする（業務フォルダで1回だけ）
7. `CLAUDE.md` の「業務の目次（スキル）」の表の最後に `| {業務名} | `{接頭辞}-{英字名}` |` を1行足す
8. 作ったファイルのパスと目次に足した行を報告し、手順は業務を初めて実行したときに書き足すと伝える
