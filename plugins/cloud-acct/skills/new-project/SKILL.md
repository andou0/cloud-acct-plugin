---
name: new-project
description: "新しい会社・業務フォルダを、決まったディレクトリ設計（直下に CLAUDE.md・.claude/skills、claude/ の中に script・in・out・tmp・archive）で作る。新規プロジェクト・新しい会社の業務を始めるときに使う"
---

# 新規プロジェクトの作成

> プラグインのテンプレート（`${CLAUDE_PLUGIN_ROOT}/templates/project/`）の中身（`CLAUDE.md`・`.claude/`・`claude/`）を今の作業フォルダにコピーする。ID・パスワードの準備はしない（設計はテンプレートの `CLAUDE.md`「ディレクトリ設計」）

1. 今の作業フォルダ（Claude Code を起動したフォルダ）を業務フォルダとし、そこに作る（ユーザーには聞かない）
2. 業務フォルダに `CLAUDE.md`・`.claude/skills/`・`claude/` のどれかが既にあれば、何も作らず停止してユーザーに報告する（上書きしない。`.claude/settings.local.json` だけなら Claude Code が許可の保存で作ったものなので、止めずに残す）

```bash
# 既にあるものを「あり: 〇〇」と表示する（無いものは何も出ない。エラー終了しないよう最後に true）
cd "{業務フォルダ}" && for f in CLAUDE.md .claude/skills claude .claude/settings.local.json; do [ -e "$f" ] && echo "あり: $f"; done; true
```
3. テンプレートの中身を業務フォルダにコピーする（ユーザーには何も聞かない）

```bash
# テンプレートの中身を業務フォルダへコピーする（既存ファイルは上書きしない: -n）
cp -Rn "${CLAUDE_PLUGIN_ROOT}/templates/project/" "{業務フォルダ}/"
```

4. 次の文面（外側の ```` の中身）を、言い換え・句読点の変更をせず一字一句そのまま表示して終了する（木の図はコードブロックのまま出す。残した既存の `settings.local.json` があれば、その行に「もとからあったものを残しました」と書き足す）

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
    ├── settings/         この会社の設定（請求書の読み取り方・科目など。Claudeが質問しながら書く）
    ├── tmp/              作業途中のファイル・ひな形（ユーザー・Claudeが使用）
    ├── archive/          使わなくなった業務の手順書の保管場所（ユーザー・Claudeが使用）
    └── スキルの作り方.md   業務を手順書（スキル）にする方法
```

**次にやること**
1. 売上請求書のPDFを `claude/in/` に置いて、「請求書からMFの仕訳を作って」と伝えてみてください。初回は、請求書の読み取り方と科目を質問し、`claude/settings/` に登録します。答えると、MF にインポートできる仕訳帳CSVが `claude/out/` にできます
2. 通帳の画像・PDFを `claude/in/` に置いて、「通帳からMF自動連携用のCSVを作って」と伝えてみてください。口座は `claude/settings/` に自動で登録します。MF の「連携サービスから入力」で取り込めるCSVが `claude/out/` にできます
3. ご自身の業務をスキルにする方法は「スキルの作り方を教えて」と伝えると表示されます

**※ チャットに書いた内容は、このパソコンと Anthropic のサーバーに保存されます。ID・パスワードなどの機密情報はチャットに書かないでください。**
````

5. この会話で続けて作業するときは、Claude が作った `CLAUDE.md` を読んでから進める（次の会話からは自動で読み込まれる）。作った業務スキルが `/` の候補に出ないときは、同じフォルダで新しい会話を始めるよう伝える
6. 新しい業務は `CLAUDE.md` の「全業務共通ルール」のとおり、`claude/tmp/tmp_SKILL.md` から `.claude/skills/{英語名}/SKILL.md` を作り、目次に1行足す
