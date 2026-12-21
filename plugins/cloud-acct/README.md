# cloud-acct

経理などの業務を Claude Code で行うための業務フォルダを、決まった設計で作るプラグイン。

- `/cloud-acct:new-project` … 今のフォルダに業務フォルダの中身（CLAUDE.md・.claude/skills・claude/script・settings・in・out・tmp・archive）を作る。質問はしない
- `/cloud-acct:sales-invoice` … 業務フォルダの `claude/in/` の売上請求書PDFから、MF仕訳帳インポートCSVを `claude/out/` に作る。読み取り方と科目は会社ごとに `claude/settings/売上請求書.md` に登録する（初回は質問して決める）。プラグインを更新すると手順は新しくなり、登録した設定はそのまま残る
- `/cloud-acct:bank-statement` … 業務フォルダの `claude/in/` の通帳の画像・PDF（入出金明細書のPDFも）を Claude が読み取り、残高を1行ずつ検算して、MFの「連携サービスから入力」で取り込むCSVを `claude/out/` に作る（1ファイル＝1CSV。何行目から・何行目まで取り込むかを表を見て選ぶ）。科目は付けない（MF の自動仕訳ルールで付ける）
- `/cloud-acct:journal-long-table` … 業務フォルダの `claude/in/` の MF の仕訳帳CSV（書き出し）を、借方・貸方を1行ずつにした縦持ちテーブルにして `claude/out/` に書き、貸借を検算する。MF の標準に無い科目（会社で足した科目）は聞かずに科目区分を空にする（キャッシュフロー表では営業CF の「その他」）
- `/cloud-acct:cash-flow-statement` … MF の仕訳帳CSVから、科目内訳付きのキャッシュフロー表（月ごと・直接法・グラフ付きの Excel）を `claude/out/` に作る。未実現の仕訳も含む（MF のキャッシュフローレポートと同じ）。Excel を書くため Python の openpyxl を使う（無ければ入れるか聞く）
- `/cloud-acct:cash-management-table` … MF の仕訳帳CSVから、銀行の書式（公庫の資金繰り表など。`claude/in/` の xlsx）の実績の列に、選んだ月（何月から何月）を書き込んだ資金繰り表を `claude/out/` に作る（見出しは「【実績】{月}月」。`claude/in/` ファイルをコピーして `claude/out/` に新たにファイルを作成する）。どの科目をどの項目に入れるかは書式ごとに `claude/settings/資金繰り表_{銀行名}(yyyymmdd更新).md` に決める（使う設定は選ぶ。新しい書式は Claude が素案を作り、ユーザーが直す。設定の項目・行が書式と合わなければ止まる）。保存した Excel を読み直して検算する。Python の openpyxl を使う
- `/cloud-acct:bank-transfer-csv` … 業務フォルダの `claude/in/` の支払請求書PDFから、取引先名・金額・振込先を Claude が読み取り、ユーザーが選んだ振込の設定（`claude/settings/振込_{銀行名}・{種類}.md`。楽天銀行の総合振込のひな形あり）の形で、銀行にアップロードする振込データのCSVを `claude/out/` に作る（振込の設定と振込日は毎回選ぶ）。振込先の口座は会社ごとに `claude/settings/支払先(yyyymmdd更新).md` に登録する（一覧に無い取引先は請求書の振込先から足す。請求書に無い銀行番号・支店番号は全銀協の金融機関コードの一覧（`data/銀行支店コード.csv`）で引く）。作ったCSVを読み直し、請求書の金額と振込CSVの金額の合計を検算する。仕訳は作らない。固定長の全銀協の形式は作れない
- その会社だけの業務は「〇〇の業務をスキルにして」と伝えると、Claude が業務フォルダの `.claude/skills/` に作る（名前は英語。ひな形は `claude/tmp/tmp_SKILL.md`）

必要なもの: macOS か Windows、Python 3。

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

Python が入っているかは、PowerShell（スタートメニューで「PowerShell」と検索）で次を実行するとわかる。`Python 3.…` と出れば入っている。Microsoft Store が開く・「見つかりません」と出るときは入っていない。

```powershell
python --version
```

入っていなければ、https://www.python.org/downloads/ の「Download Python install manager」からダウンロードして入れる。

1. ダウンロードしたファイルを開いてインストールする
2. PowerShell で `python` と打って Enter を押す。英語で質問が出たら、長いパスの許可は `y`、PATH への追加は `N`（どちらでも `python` は使える）、Python 本体（CPython）を入れるかは `Y` と答える（最初の1回だけ、本体のダウンロードに数分かかる）
3. `>>>` と出たら入っている。`exit()` と打って PowerShell を閉じる
4. Claude アプリを起動し直し、Claude に「もう一度やって」と伝える

Windows では、スキルの手順の `python3` を Claude が `python`（無ければ `py`）に読み替えて実行する。

### pdfplumber

売上請求書・銀行振込データのスキルは、PDFの文字を読み取るのに `pdfplumber`（Python のライブラリ）を使う。入っていないときは、初めて使うときに Claude が入れてよいかを聞き、許可すると次のコマンドを実行する（自分でターミナルから実行してもよい）。

```bash
python3 -m pip install pdfplumber
```

Windows では `python -m pip install pdfplumber`。

普通預金のスキルは、文字の入ったPDFなら `pdfplumber` で文字を読み、無ければ（画像・スキャンしたPDF）Claude が画像として読む。`pdfplumber` が無くても使える。

ライセンス: MIT（リポジトリの `LICENSE`）。無保証で、作ったCSVなどの内容は使う人が確かめる。
