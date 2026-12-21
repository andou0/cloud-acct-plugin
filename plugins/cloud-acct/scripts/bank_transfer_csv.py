"""支払請求書PDF → 銀行の振込データCSV（総合振込など）（cloud-acct プラグインの bank-transfer-csv スキルが使う）

仕訳（MF仕訳帳インポートCSV）は作らない（別のスキル）。

PDFの取引先名・金額・請求日・振込先は Claude が読み、読み取りCSV（claude/tmp/bank_transfer_読み取り.csv）に書く。
振込CSVの形は、ユーザーが選んだ claude/settings/振込_{銀行名}・{種類}.md（--format）から読む。業務フォルダに無ければ、
プラグインのひな形（templates/settings/振込_*.md）を選べ、選ぶとコピーして使う（new-project ではコピーしない）。
口座は業務フォルダの claude/settings/支払先(yyyymmdd更新).md の「支払先の振込先情報一覧」から読む（無ければ空の表で作る。振り込む銀行が変わっても共通）。
yyyymmdd は Claude（このスクリプト）が書き換えた日。書き換えるたびに今日の日付の名前に変える（ユーザーが直しても名前は変わらない）。2つ以上あれば止まる。
一覧に無い取引先は --payees が読み取りCSVの振込先から足す（請求書に無い銀行番号・支店番号は data/銀行支店コード.csv で名前から引く。引けない番号は空のまま。ユーザーが md で埋める）。
業務フォルダ = 引数で渡したフォルダ（省略時は今のフォルダ）。

使い方:
    python3 bank_transfer_csv.py {業務フォルダ} --formats                     # 振込の設定（claude/settings/振込_*.md。無ければプラグインのひな形）を表示する
    python3 bank_transfer_csv.py {業務フォルダ} --list                        # claude/in/ のPDFを表示する
    python3 bank_transfer_csv.py {業務フォルダ} --text ファイル名 …           # PDFの文字を表示する
    python3 bank_transfer_csv.py {業務フォルダ} --dates                       # 振込日の候補（今月末・来月末）を表示する
    python3 bank_transfer_csv.py {業務フォルダ} --payees                      # 一覧に無い取引先を読み取りCSVの振込先から足し、今回の口座の表を出す
    python3 bank_transfer_csv.py {業務フォルダ} --format {設定} --date yyyymmdd  # 選んだ設定の形で振込CSVを作り、読み直して検算する
    python3 bank_transfer_csv.py {業務フォルダ} --draft-format "{銀行名}・{種類}"  # 新しい銀行の設定の素案（楽天銀行のひな形のコピー）を作る
    python3 bank_transfer_csv.py {業務フォルダ} --check-format {設定}          # 設定の形が読めるか確かめる
    python3 bank_transfer_csv.py {業務フォルダ} --clear                       # 読み取りCSVを消す
止まるとき（CSVは作らない）: [pdfplumber] [PDFなし] [読み取り] [支払先] [口座] [設定] [STOP]（[支払先]・[口座] はユーザーの確認待ちなので終了コード 0）
"""
import calendar
import csv
import datetime as dt
import glob
import os
import re
import sys
import unicodedata
from pathlib import Path

for _s in (sys.stdout, sys.stderr):  # Windows でも日本語・記号が文字化け・エラーにならないように
    _s.reconfigure(encoding="utf-8")

PLUGIN = Path(__file__).resolve().parent.parent  # プラグインのフォルダ

FLAGS = ("--formats", "--list", "--text", "--dates", "--payees", "--clear")
VALUED = ("--date", "--format", "--draft-format", "--check-format")  # 後ろに値を1つ取る
argv = sys.argv[1:]
VALUES, args = {}, []
_i = 0
while _i < len(argv):
    if argv[_i] in VALUED:
        VALUES[argv[_i]] = argv[_i + 1] if _i + 1 < len(argv) else None
        _i += 2
        continue
    if argv[_i] not in FLAGS:
        args.append(argv[_i])
    _i += 1
DATE = VALUES.get("--date")
ROOT = Path(args[0] if args else ".").expanduser().resolve()  # 業務フォルダ
NAMES = args[1:]
IN_DIR = ROOT / "claude" / "in"
OUT_DIR = ROOT / "claude" / "out"
SETTINGS_DIR = ROOT / "claude" / "settings"
SETTINGS_RE = re.compile(r"支払先\((\d{8})更新\)\.md")  # 支払先(yyyymmdd更新).md
SETTINGS = None  # 今の設定ファイル（settings_file() で決まる）
READ = ROOT / "claude" / "tmp" / "bank_transfer_読み取り.csv"
BANK_COLS = ["銀行名", "支店名", "銀行番号", "支店番号", "預金種目", "口座番号", "口座名"]  # 口座（請求書の振込先から読む）
READ_COLS = ["ファイル", "支払先", "金額", "金額の言葉", "請求日"] + BANK_COLS
TITLE = "支払先の振込先情報一覧"
COLS = ["支払先"] + BANK_COLS
DIGITS = {"銀行番号": 4, "支店番号": 3, "預金種目": 1, "口座番号": 7}  # 半角数字の桁数
KIND = {"普通": "1", "当座": "2", "貯蓄": "4"}  # 預金種目の言葉 → 振込データの番号（全銀協の決まり）
BANK_CODES = PLUGIN / "data" / "銀行支店コード.csv"  # 銀行・支店の番号の一覧（全銀協の金融機関コード。請求書に番号が無いときに名前から引く）
SHORT = [("信用金庫", "信金"), ("信用組合", "信組"), ("労働金庫", "労金"), ("農業協同組合", "農協"), ("漁業協同組合", "漁協")]  # 一覧の略し方
FMT_RE = re.compile(r"振込_.+\.md")  # 振込CSVの形の設定（振込_{銀行名}・{種類}.md。Claude は素案を作るときのほかは書き換えない）
FMT_TEMPLATES = PLUGIN / "templates" / "settings"  # ひな形（new-project ではコピーしない。使う会社だけに置く）
FMT_BASE = FMT_TEMPLATES / "振込_楽天銀行・総合振込.md"  # 新しい銀行の素案のもと
FMT = None  # 選んだ設定のパス（csv_format() で決まる）
ENCODINGS = {"Shift-JIS": "cp932", "UTF-8": "utf-8", "UTF-8（BOM付き）": "utf-8-sig"}
NEWLINES = {"CRLF": "\r\n", "LF": "\n"}
HEADERS = ("なし", "あり")
DATE_STYLES = {"MMDD": "%m%d", "YYYYMMDD": "%Y%m%d", "YYMMDD": "%y%m%d", "YYYY/MM/DD": "%Y/%m/%d"}
NAME_STYLES = ("そのまま", "半角カナ")
VALUES_OK = ["振込実行日", "銀行番号", "支店番号", "銀行名", "支店名", "預金種目", "口座番号", "口座名", "金額", "連番", "空"]  # 列の「値」に書ける名前（ほかに「固定: 値」）
FMT_KEYS = ["文字コード", "改行", "見出しの行", "振込実行日の書き方", "連番の始まり", "口座名の文字"]
SETTINGS_INIT = f"""# 支払先の振込先情報

> この会社の支払先の口座。cloud-acct プラグインの `bank-transfer-csv` が読み、Claude が請求書の振込先から書き込む（振り込む銀行が変わっても共通。振込CSVの形は 振込_{{銀行名}}・{{種類}}.md）
> このファイルは直接直してもよい（次の実行から使われる）。直すときの注意:
> - 「{TITLE}」の行と表の見出しは消さない・名前を変えない
> - 表は `|` 区切りのまま書き、表の途中に空行を入れない（セルの中に `|` は使えない）
> - 支払先は、請求書に書いてある取引先名と1文字も違わずに書く（違うと「一覧に無い」として止まる）
> - 銀行番号（4桁）・支店番号（3桁）・預金種目（1＝普通・2＝当座・4＝貯蓄）・口座番号（7桁）は半角数字（頭の 0 も書く）。口座名はカナ（通帳・請求書の口座名義）
> - 請求書に銀行番号・支店番号が無いときは、銀行名・支店名から一覧（プラグインの data/銀行支店コード.csv）で引いて書く（一覧に無ければ空のまま）。CSV には銀行名・支店名は使わない
> - ※ 銀行番号・支店番号は AI が読み取り・一覧から引いたもので、間違っている可能性があります。必ず確かめてから銀行に登録してください。

{TITLE}

| {' | '.join(COLS)} |
| {' | '.join('-' * len(c) for c in COLS)} |
"""


def stop(tag, msg):
    raise SystemExit(f"[{tag}] {msg}")


def wait(tag, msg):
    """ユーザーの確認待ちで止まる（[支払先]・[口座]）。失敗ではないので終了コードは 0"""
    print(f"[{tag}] {msg}")
    sys.exit(0)


def nfc(s):
    return unicodedata.normalize("NFC", s.strip())  # Mac のファイル名（濁点が別の文字）と指定した名前をそろえる


def pdfs():
    found = sorted(p for p in glob.glob(str(IN_DIR / "*")) if p.lower().endswith(".pdf"))
    if not found:
        stop("PDFなし", "claude/in/ にPDFがありません")
    return found


def pick(names):
    have = {nfc(os.path.basename(p)): p for p in pdfs()}
    gone = [n for n in names if nfc(n) not in have]
    if gone:
        stop("STOP", f"claude/in/ に無いPDFを指定しました: {'、'.join(gone)}")
    return [have[nfc(n)] for n in dict.fromkeys(names)]


def text_of(path):
    try:
        import pdfplumber
    except ImportError:
        stop("pdfplumber", "このパソコンには、PDFの文字を読み取るためのライブラリ（pdfplumber）が入っていません。入れるコマンド: python3 -m pip install pdfplumber")
    with pdfplumber.open(path) as pdf:
        return "\n".join(page.extract_text() or "" for page in pdf.pages)


def month_end(y, m):
    return dt.date(y, m, calendar.monthrange(y, m)[1])


def dates():
    t = dt.date.today()
    nxt = (t.replace(day=1) + dt.timedelta(days=32)).replace(day=1)
    wd = "月火水木金土日"
    for label, d in (("今月末", month_end(t.year, t.month)), ("来月末", month_end(nxt.year, nxt.month))):
        print(f"{label}: {d:%Y%m%d}（{d.year}/{d.month}/{d.day} {wd[d.weekday()]}）")


def settings_file():
    """claude/settings/ の 支払先(yyyymmdd更新).md（無ければ None。2つ以上あれば止まる）"""
    found = sorted(f for f in SETTINGS_DIR.glob("支払先*.md") if SETTINGS_RE.fullmatch(nfc(f.name)))
    if len(found) > 1:
        stop("STOP", "claude/settings/ に支払先の設定が2つ以上あります。1つにしてください（使わないほうを消すか、別のフォルダに移す）\n  "
             + "\n  ".join(f.name for f in found))
    return found[0] if found else None


def save_settings(text):
    """設定ファイルを書き、名前を今日の日付（Claude が書き換えた日）にする"""
    global SETTINGS
    SETTINGS_DIR.mkdir(parents=True, exist_ok=True)
    new = SETTINGS_DIR / f"支払先({dt.date.today():%Y%m%d}更新).md"
    new.write_text(text, encoding="utf-8")
    if SETTINGS is not None and SETTINGS.resolve() != new.resolve():
        SETTINGS.unlink()
        print(f"設定ファイルの名前を変えました: {SETTINGS.name} → {new.name}")
    SETTINGS = new


def fmt_files():
    """業務フォルダの振込の設定と、プラグインのひな形（業務フォルダに同じ名前が無いもの）"""
    have = sorted(f for f in SETTINGS_DIR.glob("振込_*.md") if FMT_RE.fullmatch(nfc(f.name)))
    names = {nfc(f.name) for f in have}
    tmpl = sorted(f for f in FMT_TEMPLATES.glob("振込_*.md") if nfc(f.name) not in names)
    return have, tmpl


def fmt_note(path):
    """設定の先頭の引用の1行（選ぶ画面の説明）"""
    for l in path.read_text(encoding="utf-8").split("\n"):
        if l.startswith(">"):
            return l.lstrip("> ").strip()
    return ""


def formats_cmd():
    have, tmpl = fmt_files()
    if have:
        print("claude/settings/ の振込の設定:")
        for i, f in enumerate(have, 1):
            print(f"  {i}. {f.name}\t{fmt_note(f)}")
    else:
        print("claude/settings/ に振込の設定（振込_*.md）がありません")
    if not have and tmpl:
        print("プラグインのひな形（選ぶと claude/settings/ にコピーして使う）:")
        for i, f in enumerate(tmpl, 1):
            print(f"  {i}. {f.name}\t{fmt_note(f)}")


def fmt_path(name, copy=True):
    """--format の名前 → claude/settings/ のパス（業務フォルダに無く、プラグインのひな形にあればコピーする）"""
    if not name:
        stop("設定", "振込の設定を --format {振込_*.md の名前} で指定してください（--formats で一覧）")
    name = nfc(Path(name).name)
    if not name.endswith(".md"):  # 選ぶ画面の名前（.md なし）でも受け付ける
        name += ".md"
    if not FMT_RE.fullmatch(name):
        stop("設定", f"振込の設定の名前は 振込_{{銀行名}}・{{種類}}.md の形にしてください: {name}")
    path = SETTINGS_DIR / name
    if not path.exists():
        hit = [f for f in FMT_TEMPLATES.glob("振込_*.md") if nfc(f.name) == name]
        if not hit or not copy:
            stop("設定", f"claude/settings/{name} がありません（--formats で一覧）")
        SETTINGS_DIR.mkdir(parents=True, exist_ok=True)
        path.write_text(hit[0].read_text(encoding="utf-8"), encoding="utf-8")
        print(f"振込の設定をプラグインのひな形からコピーしました: claude/settings/{name}")
    return path


def csv_format(name, copy=True):
    """選んだ claude/settings/振込_*.md の振込CSVの形を読む"""
    global FMT
    FMT = fmt_path(name, copy)
    kv, cols, bad = {}, [], []
    for l in FMT.read_text(encoding="utf-8").split("\n"):
        t = l.strip()
        if t.startswith("- ") and ":" in t:
            k, v = t[2:].split(":", 1)
            kv[k.strip()] = v.strip()
        elif t.startswith("|"):
            c = [x.strip() for x in t.strip("|").split("|")]
            if len(c) == 3 and c[0].isdigit():
                cols.append((c[1], c[2]))
    for k in FMT_KEYS:
        if k not in kv:
            bad.append(f"「{k}」がありません")
    if not bad:
        if kv["文字コード"] not in ENCODINGS:
            bad.append(f"文字コードが {' ・ '.join(ENCODINGS)} のどれでもありません（{kv['文字コード']}）")
        if kv["改行"] not in NEWLINES:
            bad.append(f"改行が {' ・ '.join(NEWLINES)} のどれでもありません（{kv['改行']}）")
        if kv["見出しの行"] not in HEADERS:
            bad.append(f"見出しの行が なし ・ あり のどちらでもありません（{kv['見出しの行']}）")
        if kv["振込実行日の書き方"] not in DATE_STYLES:
            bad.append(f"振込実行日の書き方が {' ・ '.join(DATE_STYLES)} のどれでもありません（{kv['振込実行日の書き方']}）")
        if not re.fullmatch(r"\d+", kv["連番の始まり"]):
            bad.append(f"連番の始まりが半角数字ではありません（{kv['連番の始まり']}）")
        if kv["口座名の文字"] not in NAME_STYLES:
            bad.append(f"口座名の文字が {' ・ '.join(NAME_STYLES)} のどちらでもありません（{kv['口座名の文字']}）")
    if not cols:
        bad.append("列の表（| 順 | 見出し | 値 |）がありません")
    for h, v in cols:
        if v not in VALUES_OK and not re.fullmatch(r"固定:.*", v):
            bad.append(f"列「{h}」の値に書けない名前があります: {v}（書ける名前: {' ・ '.join(VALUES_OK)} ・ 固定: 値）")
    if cols and "金額" not in [v for _, v in cols]:
        bad.append("値が「金額」の列がありません")
    if bad:
        stop("設定", f"claude/settings/{FMT.name} の振込CSVの形が読めません\n  " + "\n  ".join(bad))
    start = kv["連番の始まり"]
    return {"encoding": ENCODINGS[kv["文字コード"]], "encoding_name": kv["文字コード"], "newline": NEWLINES[kv["改行"]],
            "newline_name": kv["改行"], "header": kv["見出しの行"] == "あり", "date": DATE_STYLES[kv["振込実行日の書き方"]],
            "date_name": kv["振込実行日の書き方"], "start": int(start), "width": len(start), "kana": kv["口座名の文字"] == "半角カナ",
            "heads": [h for h, _ in cols], "cols": [v for _, v in cols]}


def draft_format(label):
    """新しい銀行の設定の素案（楽天銀行のひな形のコピー）を作る。Claude が銀行の見本・仕様に合わせて直す"""
    if not label or not label.strip():
        stop("設定", "--draft-format に「{銀行名}・{種類}」を付けてください（例: サンプル銀行・総合振込）")
    label = re.sub(r'[\\/:*?"<>|]', "", nfc(label))
    path = SETTINGS_DIR / f"振込_{label}.md"
    if path.exists():
        stop("設定", f"claude/settings/{path.name} はもうあります（作り直すときは、消すか名前を変えてから）")
    SETTINGS_DIR.mkdir(parents=True, exist_ok=True)
    text = FMT_BASE.read_text(encoding="utf-8").replace("楽天銀行・総合振込", label)
    path.write_text(text, encoding="utf-8")
    print(f"素案を作りました: claude/settings/{path.name}（楽天銀行の形のコピー。銀行の見本・仕様に合わせて直す）")


_HANKAKU = None


def to_hankaku(s):
    """全角のカナ・英数字・記号を半角にする（ガ → ｶﾞ）"""
    global _HANKAKU
    if _HANKAKU is None:
        _HANKAKU = {}
        for c in map(chr, range(0xFF61, 0xFFA0)):
            _HANKAKU.setdefault(unicodedata.normalize("NFKC", c), c)
        for c in map(chr, range(0x30A0, 0x3100)):  # 濁点・半濁点の付いたカナ
            d = unicodedata.normalize("NFD", c)
            if len(d) == 2 and d[0] in _HANKAKU and d[1] in "\u3099\u309a":
                _HANKAKU[c] = _HANKAKU[d[0]] + ("ﾞ" if d[1] == "\u3099" else "ﾟ")
        _HANKAKU.update({"ー": "ｰ", "－": "-", "　": " "})
    out = []
    for c in s:
        if c in _HANKAKU:
            out.append(_HANKAKU[c])
        elif "\uff01" <= c <= "\uff5e":
            out.append(chr(ord(c) - 0xFEE0))
        else:
            out.append(c)
    return "".join(out)


def payees():
    """支払先の振込先情報一覧を {支払先: {列: 値}} で返す"""
    global SETTINGS
    SETTINGS = settings_file()
    if SETTINGS is None:
        save_settings(SETTINGS_INIT)
        print(f"設定ファイルを作りました: claude/settings/{SETTINGS.name}")
    lines = SETTINGS.read_text(encoding="utf-8").split("\n")
    pos = [i for i, l in enumerate(lines) if l.strip() == TITLE]
    if len(pos) != 1:
        stop("STOP", f"claude/settings/{SETTINGS.name} に「{TITLE}」の行が{'見つかりません' if not pos else f'{len(pos)}行あります'}")
    table = []
    for l in lines[pos[0] + 1:]:
        if not l.strip():
            if table:
                break
            continue
        if not l.strip().startswith("|"):
            break
        table.append([c.strip() for c in l.strip().strip("|").split("|")])
    if len(table) < 2 or table[0] != COLS:
        stop("STOP", f"claude/settings/{SETTINGS.name} の「{TITLE}」の表の見出しが違います（見出し: {' | '.join(COLS)}）")
    out, bad = {}, []
    for r in table[2:]:
        if len(r) != len(COLS):
            bad.append(f"列の数が {len(r)}（{len(COLS)} 列のはず）: {' | '.join(r)}")
            continue
        row = dict(zip(COLS, r))
        if row["支払先"] in out:
            bad.append(f"支払先が2行あります: {row['支払先']}")
        out[row["支払先"]] = row
    if bad:
        stop("STOP", f"claude/settings/{SETTINGS.name} の「{TITLE}」の書き方が違います\n  " + "\n  ".join(bad))
    return out


def read_rows():
    if not READ.exists():
        stop("読み取り", f"読み取りCSV（claude/tmp/{READ.name}）がありません")
    with open(READ, encoding="utf-8-sig", newline="") as f:
        rd = csv.DictReader(f)
        if rd.fieldnames != READ_COLS:
            stop("読み取り", f"読み取りCSVの見出しが違います（見出し: {','.join(READ_COLS)}）")
        rows = list(rd)
    if not rows:
        stop("読み取り", "読み取りCSVに行がありません")
    bad = []
    for r in rows:
        r = {k: (v or "").strip() for k, v in r.items()}
        if not r["支払先"] or not r["金額"]:
            bad.append(f"{r['ファイル']}: {'支払先' if not r['支払先'] else ''}{'・' if not r['支払先'] and not r['金額'] else ''}{'金額' if not r['金額'] else ''}が見つかりません")
        elif not re.fullmatch(r"[1-9]\d*", r["金額"]):
            bad.append(f"{r['ファイル']}: 金額が半角数字（カンマなし）ではありません: {r['金額']}")
        if r["請求日"] and not re.fullmatch(r"\d{4}/\d{1,2}/\d{1,2}", r["請求日"]):
            bad.append(f"{r['ファイル']}: 請求日が yyyy/m/d ではありません: {r['請求日']}")
    if bad:
        stop("読み取り", "読み取れない請求書があります\n  " + "\n  ".join(bad))
    pick([r["ファイル"] for r in rows])  # claude/in/ にあるか
    return [{k: (v or "").strip() for k, v in r.items()} for r in rows]


def out_path(name):
    """同じ名前があれば _2・_3 … を付ける（前のファイルを消さない）"""
    base, n = OUT_DIR / name, 1
    path = base.with_suffix(".csv")
    while path.exists():
        n += 1
        path = base.with_name(f"{base.name}_{n}.csv")
    return path


def pay_date():
    if not DATE or not re.fullmatch(r"\d{8}", DATE):
        stop("STOP", "振込日を yyyymmdd で指定してください（例: --date 20260831）")
    try:
        return dt.datetime.strptime(DATE, "%Y%m%d").date()
    except ValueError:
        stop("STOP", f"振込日が日付になりません: {DATE}")


def bank_problems(p):
    """支払先の行の口座の、空・違う項目の一覧"""
    bad = []
    for c, n in DIGITS.items():
        if not p[c]:
            bad.append(f"{c}が空")
        elif not re.fullmatch(rf"\d{{{n}}}", p[c]):
            bad.append(f"{c}が半角数字{n}桁ではない（{p[c]}）")
    if not p["口座名"]:
        bad.append("口座名が空")
    else:
        try:
            p["口座名"].encode("cp932")
        except UnicodeEncodeError:
            bad.append(f"口座名に Shift-JIS で書けない文字がある（{p['口座名']}）")
    return bad


_codes = None


def bank_key(s):
    """銀行名を一覧の書き方にそろえる（全角半角・空白・株式会社・「銀行」・信用金庫→信金 など）"""
    s = unicodedata.normalize("NFKC", s).replace(" ", "").replace("株式会社", "").replace("(株)", "")
    for a, b in SHORT:
        s = s.replace(a, b)
    return s.removesuffix("銀行")


def lookup_codes(p):
    """空の銀行番号・支店番号を、銀行名・支店名から一覧で引いて書く。1つに決まらなければ空のまま。書いた列の一覧を返す"""
    global _codes
    if p["銀行番号"] and p["支店番号"]:
        return []
    if _codes is None:
        with open(BANK_CODES, encoding="utf-8-sig", newline="") as f:
            _codes = list(csv.DictReader(f))
    done = []
    bank = p["銀行番号"]
    if not bank and p["銀行名"]:
        hit = {r["銀行番号"] for r in _codes if bank_key(r["銀行名"]) == bank_key(p["銀行名"])}
        if len(hit) == 1:
            bank = p["銀行番号"] = hit.pop()
            done.append("銀行番号")
    if bank and not p["支店番号"] and p["支店名"]:
        name = unicodedata.normalize("NFKC", p["支店名"]).replace(" ", "")
        keys = {name, name.removesuffix("支店"), name.removesuffix("店")}  # 「第一営業支店」→ 第一営業、ゆうちょ銀行の「〇一八店」→ 〇一八
        hit = {r["支店番号"] for r in _codes if r["銀行番号"] == bank and unicodedata.normalize("NFKC", r["支店名"]).replace(" ", "") in keys}
        if len(hit) == 1:
            p["支店番号"] = hit.pop()
            done.append("支店番号")
    return done


def missing(rows, table):
    new = list(dict.fromkeys(r["支払先"] for r in rows if r["支払先"] not in table))
    if new:
        wait("支払先", f"claude/settings/{SETTINGS.name} の「{TITLE}」に無い支払先があります（--payees で足す）\n  " + "\n  ".join(
            f"{n}（{'、'.join(r['ファイル'] for r in rows if r['支払先'] == n)}）" for n in new))


def payees_cmd():
    """一覧に無い取引先を読み取りCSVの振込先から足し、今回の請求書の口座の表を出す"""
    rows = read_rows()
    table = payees()
    added, looked = [], []
    for r in rows:
        n = r["支払先"]
        if n in table or n in added:
            continue
        row = dict.fromkeys(COLS, "")
        row["支払先"] = n
        for c in BANK_COLS:
            row[c] = r[c].replace("|", "")
        row["預金種目"] = KIND.get(row["預金種目"].replace("預金", ""), row["預金種目"])
        if got := lookup_codes(row):
            looked.append(f"{n}（{'・'.join(f'{c} {row[c]}' for c in got)}）")
        table[n] = row
        added.append(n)
    if added:
        lines = SETTINGS.read_text(encoding="utf-8").split("\n")
        pos = [i for i, l in enumerate(lines) if l.strip() == TITLE][0]
        last = None  # 表の最後の行（payees() と同じ読み方: 見出しの後の空行を飛ばし、| で始まる行が続く所）
        for i in range(pos + 1, len(lines)):
            if not lines[i].strip():
                if last is not None:
                    break
                continue
            if not lines[i].strip().startswith("|"):
                break
            last = i
        new_lines = [f"| {' | '.join(table[n][c] for c in COLS)} |" for n in added]
        lines[last + 1:last + 1] = new_lines
        save_settings("\n".join(lines))
        payees()  # 書いた表が読めるか
        print(f"claude/settings/{SETTINGS.name} に足した取引先（請求書の振込先から）: {'、'.join(added)}")
        if looked:
            print(f"請求書に無い番号を、銀行名・支店名から一覧（data/{BANK_CODES.name}）で引いて書いた: {'、'.join(looked)}")
    print("支払先\t" + "\t".join(BANK_COLS) + "\t空・違う項目")
    bad_all = []
    for n in dict.fromkeys(r["支払先"] for r in rows):  # 支払先ごとに1行（請求書の順）
        p = table[n]
        bad = bank_problems(p)
        if bad:
            bad_all.append((n, bad))
        print(f"{n}\t" + "\t".join(p[c] for c in BANK_COLS) + f"\t{'・'.join(bad) or 'なし'}")
    print("※ 銀行番号・支店番号は AI が読み取り・一覧から引いたもので、間違っている可能性があります。必ず確かめてから銀行に登録してください。")
    if bad_all:
        wait("口座", f"claude/settings/{SETTINGS.name} の口座に空・違う項目があります（振込CSVは作れません）\n  "
             + "\n  ".join(f"{n}: {'・'.join(b)}" for n, b in bad_all))
    print("口座の空・違う項目はありません（この口座で振込CSVを作れます）")


def build_bank():
    pay = pay_date()
    rows = read_rows()
    table = payees()
    missing(rows, table)
    bad = [f"{n}: {'・'.join(b)}" for n in dict.fromkeys(r["支払先"] for r in rows) if (b := bank_problems(table[n]))]
    if bad:
        wait("口座", f"claude/settings/{SETTINGS.name} の口座に空・違う項目があります\n  " + "\n  ".join(bad))
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    # 振込CSV（形は選んだ claude/settings/振込_*.md のとおり）
    fmt = csv_format(VALUES.get("--format"))
    want_rows = []
    for i, r in enumerate(rows):
        p = table[r["支払先"]]
        val = {"振込実行日": pay.strftime(fmt["date"]), "金額": r["金額"], "連番": f"{fmt['start'] + i:0{fmt['width']}d}", "空": "",
               **{c: p[c] for c in ("銀行番号", "支店番号", "銀行名", "支店名", "預金種目", "口座番号")},
               "口座名": to_hankaku(p["口座名"]) if fmt["kana"] else p["口座名"]}
        want_rows.append([val[c] if c in val else c.split(":", 1)[1].strip() for c in fmt["cols"]])
    for i, r in enumerate(rows):
        try:
            "".join(want_rows[i]).encode(fmt["encoding"])
        except UnicodeEncodeError:
            wait("口座", f"{r['支払先']}: {fmt['encoding_name']} で書けない文字があります（{'・'.join(want_rows[i])}）")
    bank = out_path(f"{DATE}_{FMT.stem.removeprefix('振込_')}")
    with open(bank, "w", encoding=fmt["encoding"], newline="") as f:
        w = csv.writer(f, lineterminator=fmt["newline"])
        if fmt["header"]:
            w.writerow(fmt["heads"])
        w.writerows(want_rows)

    # 保存したファイルを読み直して検算する（形どおりか・請求書と合うか）
    want = sum(int(r["金額"]) for r in rows)
    raw_bytes = bank.read_bytes()
    raw = raw_bytes.decode(fmt["encoding"])
    nl_ok = (raw.count("\r\n") == raw.count("\n")) if fmt["newline"] == "\r\n" else "\r" not in raw
    bom_ok = raw_bytes.startswith(b"\xef\xbb\xbf") == (fmt["encoding"] == "utf-8-sig")
    got = list(csv.reader(raw.lstrip("\ufeff").splitlines()))
    head_ok = (got[:1] == [fmt["heads"]]) if fmt["header"] else True
    bank_rows = got[1:] if fmt["header"] else got
    amt = fmt["cols"].index("金額") if "金額" in fmt["cols"] else None
    bank_sum = sum(int(b[amt]) for b in bank_rows) if amt is not None else 0
    print(f"振込日: {pay.year}/{pay.month}/{pay.day}（CSV の振込実行日 {pay.strftime(fmt['date'])}）")
    print(f"保存: claude/out/{bank.name}（{len(bank_rows)}行・{fmt['encoding_name']}・{fmt['newline_name'] if nl_ok else '⚠️ 改行が ' + fmt['newline_name'] + ' ではない'}・見出し{'あり' if fmt['header'] else 'なし'}）")
    print(f"列: {','.join(fmt['heads'])}（claude/settings/{FMT.name} のとおり{'。口座名は半角カナ' if fmt['kana'] else ''}）")
    print("No\t支払先\t金額の言葉\t請求書の金額\t振込CSV\t口座\t判定\tPDF")
    ok = len(bank_rows) == len(rows) and nl_ok and bom_ok and head_ok and amt is not None
    for i, (r, b, wr) in enumerate(zip(rows, bank_rows, want_rows), 1):
        p = table[r["支払先"]]
        row_ok = b == wr and amt is not None and int(b[amt]) == int(r["金額"])
        ok &= row_ok
        print(f"{i}\t{r['支払先']}\t{r['金額の言葉']}\t{int(r['金額']):,}\t{int(b[amt]) if amt is not None else 0:,}"
              f"\t{p['銀行番号']}-{p['支店番号']} {p['預金種目']} {p['口座番号']} {wr[fmt['cols'].index('口座名')] if '口座名' in fmt['cols'] else p['口座名']}"
              f"\t{'一致' if row_ok else '⚠️ 不一致'}\t{r['ファイル']}")
    ok &= bank_sum == want
    print(f"検算: 請求書の合計 {want:,} ／ 振込CSVの金額の合計 {bank_sum:,}（{len(rows)}件）→ {'一致' if ok else '⚠️ 不一致'}")
    if amt is None:
        print("⚠️ 列に「金額」がありません")
    if not ok:
        bank.unlink()
        stop("STOP", f"保存したCSVが設定の形・請求書と合わないので、作ったファイル（{bank.name}）を消しました")
    print(f"作ったCSVの中身（{fmt['encoding_name']} で読み直したもの）:")
    print("\n".join(raw.lstrip("\ufeff").splitlines()))
    print(f"読み取りCSV（claude/tmp/{READ.name}）は残しています（直して作り直すときに使う。次の請求書を読むときは書き直す）")


def main():
    if not (ROOT / "claude").is_dir():
        stop("STOP", f"{ROOT} は業務フォルダではありません（claude/ がありません）。業務フォルダで起動するか、/cloud-acct:new-project で作ってください")
    if "--formats" in argv:
        formats_cmd()
    elif "--draft-format" in VALUES:
        draft_format(VALUES["--draft-format"])
    elif "--check-format" in VALUES:
        f = csv_format(VALUES["--check-format"], copy=False)
        print(f"claude/settings/{FMT.name} は読めます（{f['encoding_name']}・{f['newline_name']}・見出し{'あり' if f['header'] else 'なし'}・振込実行日 {f['date_name']}・口座名{'は半角カナ' if f['kana'] else 'はそのまま'}）")
        print("列: " + "、".join(f"{h}＝{v}" for h, v in zip(f["heads"], f["cols"])))
    elif "--list" in argv:
        print("claude/in/ のPDF:")
        for i, p in enumerate(pdfs(), 1):
            print(f"  {i}. {os.path.basename(p)}")
    elif "--text" in argv:
        for p in pick(NAMES):
            print(f"===== {os.path.basename(p)} =====\n{text_of(p)}\n")
    elif "--dates" in argv:
        dates()
    elif "--payees" in argv:
        payees_cmd()
    elif "--clear" in argv:
        if READ.exists():
            READ.unlink()
        print("読み取りCSVを消しました")
    else:
        build_bank()


if __name__ == "__main__":
    main()
