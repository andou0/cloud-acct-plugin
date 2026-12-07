---
name: login-setup
description: "ID・パスワードでログインする業務（ネットバンキング・会計ソフトのサイトなど）を業務フォルダで初めて行う・作るときに、ID・パスワードを ~/.claude/envs/{略称}.env に安全に保存して使う準備をする。ほかのスキルから呼ぶ"
user-invocable: false
---

# ID・パスワードの用意（ログインが要る業務を初めて行うとき）

> ログインが要る業務を、業務フォルダで初めて実行する・スキルにするときに1回だけ行う。業務フォルダに `claude/script/env_loader.py` が既にあれば何もしない（用意済み）

1. 次の文面で1問だけ聞く（質問は返信の最後に置く。推測で埋めない）。英小文字以外を含むときは、理由を1行添えて聞き直す

> **質問**: ID・パスワードを保存するファイルの名前に使う、会社の略称を英字の小文字で教えてください。
> （例: サンプル商事 → `sample`。このパソコンの `~/.claude/envs/{略称}.env` に保存します）

2. スクリプトをコピーし、`__ENV_NAME__`・`{ENV_NAME}` を略称に置き換える

```bash
# ID・パスワードを読み書きするスクリプトを業務フォルダの claude/script/ へコピーする（既存は上書きしない: -n）
cp -n "${CLAUDE_PLUGIN_ROOT}/templates/login/claude/script/env_loader.py" "${CLAUDE_PLUGIN_ROOT}/templates/login/claude/script/set_env_value.py" "{業務フォルダ}/claude/script/"
# __ENV_NAME__・{ENV_NAME} を略称に置き換える
sed -i '' -e 's/__ENV_NAME__/{略称}/g' -e 's/{ENV_NAME}/{略称}/g' "{業務フォルダ}/claude/script/env_loader.py" "{業務フォルダ}/claude/script/set_env_value.py"
```

3. `.claude/settings.local.json` の `permissions.deny` に `Read(~/.claude/envs/**)`・`Edit(~/.claude/envs/**)` があるか確かめ、無ければ足す（ほかの行は変えない。ファイルが無ければ `{"permissions": {"allow": [], "deny": [この2つ]}}` で作る）
4. 業務フォルダの `CLAUDE.md` に次の3か所を足す（`{略称}` は答えに置き換える。既にあれば足さない）
   1. 「全業務共通ルール」の箇条書きの最後に:

```markdown
- 認証情報（ID・パスワード）は `~/.claude/envs/{略称}.env`（権限 600）に保存する。Claude はこのファイルを開かない（`Read`・`cat` しない。`.claude/settings.local.json` の deny で読み書きを禁止している）。本人に値をチャットに書かせない（会話の記録に残るため）
  1. スクリプトは `env_loader.get("変数名", "何のIDか")` で読む。未登録なら入力画面（ダイアログ）が出て、本人が入力した値が保存される（入力を待つため、Bash の timeout を 600000 にして実行する）
  2. パスワードを変えた・ログインに失敗したときは、`claude/script/` で `python3 set_env_value.py {変数名} "{何のIDか}"` を実行し、入力画面を出して書き換える。登録済みの変数名は `python3 set_env_value.py --list`（値は出ない）
  3. `CLAUDE.md`・`SKILL.md` には変数名とこのパスだけを書く
```

   2. 「ディレクトリ設計」のコードブロックの最後の行（`in/ out/ tmp/ archive/` の行）の下に:

```
~/.claude/envs/{略称}.env       ← 認証情報（権限 600。変更は set_env_value.py）
```

   3. 「参照先一覧」の表の最後に:

```markdown
| `~/.claude/envs/{略称}.env` | ID・パスワード | 各業務（`env_loader.py`） | 本プロジェクト専用 |
```

5. 置き換え残し（`grep -n '__ENV_NAME__\|{ENV_NAME}' "{業務フォルダ}/claude/script/env_loader.py" "{業務フォルダ}/claude/script/set_env_value.py"`）が無いことを確かめ、次の文面をそのまま表示して、元の業務の手順に戻る（`.env` は作らない。初めて入力したときに `env_loader.py` が作る）

```markdown
ID・パスワードを使う準備をしました。

**ID・パスワードの保存のしかた**
1. この業務を初めて実行したとき、Mac の入力画面が出ます。そこに入力してください（パスワードは ●●● で隠れます）
2. 入力した値は、このパソコンの `~/.claude/envs/{略称}.env` にだけ保存されます。Claude は中身を見ず、チャットにも出しません
3. 2回目からは自動で読み込むので、入力画面は出ません。パスワードを変えたときは「〇〇のパスワードを変更したい」と伝えてください

**※ ID・パスワードはチャットに書かないでください（このパソコンと Anthropic のサーバーに保存されるため）。**
```
