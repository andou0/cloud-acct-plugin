---
name: new-project
description: "新しい会社・業務フォルダを、決まったディレクトリ設計（直下に CLAUDE.md・.claude/skills、claude/ の中に script・in・out・tmp・archive）で作る。新規プロジェクト・新しい関与先の立ち上げ時に使う"
---

# 新規プロジェクトの作成

> プラグインのテンプレート（`${CLAUDE_PLUGIN_ROOT}/templates/project/`）の中身（`CLAUDE.md`・`.claude/`・`claude/`）を今の作業フォルダにコピーする。ID・パスワードの準備はしない（ログインが要る業務を `new-skill` で足すときに行う）（設計はテンプレートの `CLAUDE.md`「ディレクトリ設計」）

1. 今の作業フォルダ（Claude Code を起動したフォルダ）を業務フォルダとし、そこに作る（ユーザーには聞かない）
2. 業務フォルダに `CLAUDE.md`・`.claude/skills/`・`claude/` のどれかが既にあれば、何も作らず停止してユーザーに報告する（上書きしない。`.claude/settings.local.json` だけなら Claude Code が許可の保存で作ったものなので、止めずに残す）

```bash
# 既にあるものを「あり: 〇〇」と表示する（無いものは何も出ない。エラー終了しないよう最後に true）
cd "{業務フォルダ}" && for f in CLAUDE.md .claude/skills claude .claude/settings.local.json; do [ -e "$f" ] && echo "あり: $f"; done; true
```
3. 次の文面で1問だけ聞く（`{接頭辞の値}` になる。質問は返信の最後に置き、ほかの説明は足さない。推測で埋めない）

> `{作業フォルダ}` に Claude 用のファイルを作ります。
>
> **質問**: 業務の手順書（スキル）の名前の頭に付ける記号を、英字の小文字2〜4文字で教えてください。
> （会社の略称がおすすめです。例: サンプル商事 → `sp` なら `/sp-uriage-csv-sakusei` のように呼びます）

   - 答えが英小文字2〜4文字でないときは、理由を1行添えて同じ質問を聞き直す（接頭辞の重なりは確かめない。手順 2 で `.claude/skills/` が無いことを確かめ済みのため）
4. テンプレートの中身を業務フォルダにコピーし、プレースホルダを置き換える

```bash
# テンプレートの中身を業務フォルダへコピーする（既存ファイルは上書きしない: -n）
cp -Rn "${CLAUDE_PLUGIN_ROOT}/templates/project/" "{業務フォルダ}/"
# 売上請求書スキルのフォルダ名を {接頭辞の値}-uriage-seikyusho にする
mv "{業務フォルダ}/.claude/skills/__PREFIX__-uriage-seikyusho" "{業務フォルダ}/.claude/skills/{接頭辞の値}-uriage-seikyusho"
# {接頭辞} を置き換える（CLAUDE.md・スキルの作り方.md・売上請求書スキル）
sed -i '' -e 's/{接頭辞}/{接頭辞の値}/g' "{業務フォルダ}/CLAUDE.md" "{業務フォルダ}/claude/スキルの作り方.md" "{業務フォルダ}/.claude/skills/{接頭辞の値}-uriage-seikyusho/SKILL.md"
```

5. 置き換え残し（`grep -rn '__PREFIX__\|{接頭辞}' "{業務フォルダ}/CLAUDE.md" "{業務フォルダ}/.claude" "{業務フォルダ}/claude"`）が無いことを確かめ、次の文面（外側の ```` の中身）をそのまま表示して終了する（木の図はコードブロックのまま出す。置き換え残し・残した既存の `settings.local.json` があれば書き足す）

````markdown
作成しました。

```
{作業フォルダ}/
├── CLAUDE.md             このフォルダでの Claude のルール・業務の目次
├── .claude/              Finder では隠れていて見えません
│   ├── skills/           業務の手順書（スキル）。業務ごとに1つ増えます
│   └── settings.local.json   このフォルダだけで Claude に許可した操作
└── claude/               Claude が使うファイルの置き場所
    ├── script/           業務を自動で行うプログラム（Claudeが使用）
    ├── in/               処理に使う元データ（ユーザーが置き、Claudeが読む）
    ├── out/              Claude が作った CSV などの出力（Claudeが作り、ユーザーが使う）
    ├── tmp/              作業途中のファイル・ひな形（ユーザー・Claudeが使用）
    ├── archive/          使わなくなった業務の手順書の保管場所（ユーザー・Claudeが使用）
    └── スキルの作り方.md   業務を手順書（スキル）にする方法
```

**次にやること**
1. 売上請求書のPDFを `claude/in/` に置いて、「請求書からMFの仕訳を作って」と伝えてみてください。初回は、請求書の読み取り方と科目を質問します。答えると、MF にインポートできる仕訳帳CSVが `claude/out/` にできます
2. ご自身の業務をスキルにする方法は「スキルの作り方を教えて」と伝えると表示されます

**※ チャットに書いた内容は、このパソコンと Anthropic のサーバーに保存されます。ID・パスワードなどの機密情報はチャットに書かないでください。**
````

6. この会話で続けて作業するときは、Claude が作った `CLAUDE.md` を読んでから進める（次の会話からは自動で読み込まれる）。作った業務スキルが `/` の候補に出ないときは、同じフォルダで新しい会話を始めるよう伝える
7. 新しい業務は `new-skill` スキルで `.claude/skills/{接頭辞}-{英字名}/SKILL.md` を作り（英字名は略さない）、`CLAUDE.md` の目次に1行足す
