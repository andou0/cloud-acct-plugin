"""支払請求書PDF → 楽天銀行 総合振込CSV と MF仕訳帳インポートCSV（cloud-acct プラグインの rakuten-bulk-transfer スキルが使う）

PDFの取引先名・金額・請求日は Claude が読み、読み取りCSV（claude/tmp/rakuten_bulk_transfer_読み取り.csv）に書く。
口座と科目は業務フォルダの claude/settings/支払先.md の「支払先の一覧」から読む（無ければ空の表で作る）。
業務フォルダ = 引数で渡したフォルダ（省略時は今のフォルダ）。

使い方:
    python3 rakuten_bulk_transfer_csv.py {業務フォルダ} --list                # claude/in/ のPDFを表示する
    python3 rakuten_bulk_transfer_csv.py {業務フォルダ} --text ファイル名 …   # PDFの文字を表示する
    python3 rakuten_bulk_transfer_csv.py {業務フォルダ} --dates               # 振込日の候補（今月末・来月末）を表示する
    python3 rakuten_bulk_transfer_csv.py {業務フォルダ} --date yyyymmdd       # 読み取りCSVから2つのCSVを作り、読み直して検算する
    python3 rakuten_bulk_transfer_csv.py {業務フォルダ} --clear               # 読み取りCSVを消す
止まるとき（CSVは作らない）: [pdfplumber] [PDFなし] [読み取り] [支払先] [STOP]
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
TEMPLATE = PLUGIN / "templates" / "project" / "claude" / "tmp" / "tmp_MF仕訳帳インポート用.csv"  # MF仕訳帳インポートの列

OPTIONS = ("--list", "--text", "--dates", "--date", "--clear")
argv = sys.argv[1:]
DATE = argv[argv.index("--date") + 1] if "--date" in argv and argv.index("--date") + 1 < len(argv) else None
args = [a for a in argv if a not in OPTIONS and a != DATE]
ROOT = Path(args[0] if args else ".").expanduser().resolve()  # 業務フォルダ
NAMES = args[1:]
IN_DIR = ROOT / "claude" / "in"
OUT_DIR = ROOT / "claude" / "out"
SETTINGS = ROOT / "claude" / "settings" / "支払先.md"
READ = ROOT / "claude" / "tmp" / "rakuten_bulk_transfer_読み取り.csv"
READ_COLS = ["ファイル", "取得氏名", "金額", "金額の言葉", "請求日"]
TITLE = "支払先の一覧"
COLS = ["取得氏名", "銀行番号", "支店番号", "預金種目", "口座番号", "口座名",
        "借方勘定科目", "借方補助科目", "借方部門", "借方インボイス", "貸方勘定科目", "貸方補助科目"]
DIGITS = ["銀行番号", "支店番号", "預金種目", "口座番号"]  # 半角数字だけ
NEED = ["口座名", "借方勘定科目", "貸方勘定科目"]  # 空にできない
SERVICE = "3"  # 楽天銀行の総合振込の「サービス」の固定値
SETTINGS_INIT = f"""# 楽天銀行 総合振込CSV作成 の設定

> この会社の支払先の口座と科目。cloud-acct プラグインの `rakuten-bulk-transfer` が読み、Claude がユーザーに聞きながら書き込む
> このファイルは直接直してもよい（次の実行から使われる）。直すときの注意:
> - 「{TITLE}」の行と表の見出しは消さない・名前を変えない
> - 表は `|` 区切りのまま書き、表の途中に空行を入れない（セルの中に `|` は使えない）
> - 取得氏名は、請求書に書いてある取引先名と1文字も違わずに書く（違うと「一覧に無い」として止まる）
> - 銀行番号・支店番号・預金種目・口座番号は半角数字（頭の 0 も書く）。口座名は全角カナ。使わない補助科目・部門・インボイスは空にする

{TITLE}

| {' | '.join(COLS)} |
| {' | '.join('-' * len(c) for c in COLS)} |
"""


def stop(tag, msg):
    raise SystemExit(f"[{tag}] {msg}")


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


def payees():
    """支払先の一覧を {取得氏名: {列: 値}} で返す"""
    if not SETTINGS.exists():
        SETTINGS.parent.mkdir(parents=True, exist_ok=True)
        SETTINGS.write_text(SETTINGS_INIT, encoding="utf-8")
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
        if row["取得氏名"] in out:
            bad.append(f"取得氏名が2行あります: {row['取得氏名']}")
        out[row["取得氏名"]] = row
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
        if not r["取得氏名"] or not r["金額"]:
            bad.append(f"{r['ファイル']}: {'取得氏名' if not r['取得氏名'] else ''}{'・' if not r['取得氏名'] and not r['金額'] else ''}{'金額' if not r['金額'] else ''}が見つかりません")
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


def build():
    if not DATE or not re.fullmatch(r"\d{8}", DATE):
        stop("STOP", "振込日を --date yyyymmdd で指定してください（例: --date 20260831）")
    try:
        pay = dt.datetime.strptime(DATE, "%Y%m%d").date()
    except ValueError:
        stop("STOP", f"振込日が日付になりません: {DATE}")
    rows = read_rows()
    table = payees()
    new = list(dict.fromkeys(r["取得氏名"] for r in rows if r["取得氏名"] not in table))
    if new:
        stop("支払先", f"claude/settings/{SETTINGS.name} の「{TITLE}」に無い取得氏名があります\n  " + "\n  ".join(
            f"{n}（{'、'.join(r['ファイル'] for r in rows if r['取得氏名'] == n)}）" for n in new))
    bad = []
    for n in dict.fromkeys(r["取得氏名"] for r in rows):
        p = table[n]
        bad += [f"{n}: {c} が半角数字ではありません（{p[c] or '空'}）" for c in DIGITS if not re.fullmatch(r"\d+", p[c])]
        bad += [f"{n}: {c} が空です" for c in NEED if not p[c]]
        try:
            p["口座名"].encode("cp932")
        except UnicodeEncodeError:
            bad.append(f"{n}: 口座名に Shift-JIS で書けない文字があります（{p['口座名']}）")
    if bad:
        stop("STOP", f"claude/settings/{SETTINGS.name} の「{TITLE}」の値が足りない・違う行があります\n  " + "\n  ".join(bad))

    prev_end = pay.replace(day=1) - dt.timedelta(days=1)  # 請求日が無いときの取引日（振込日の前月末）
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    # 楽天銀行 総合振込CSV（Shift-JIS・CRLF・見出しなし）
    bank = out_path(f"{DATE}_楽天銀行総合振込")
    with open(bank, "w", encoding="cp932", newline="") as f:
        w = csv.writer(f, lineterminator="\r\n")
        for i, r in enumerate(rows, 1):
            p = table[r["取得氏名"]]
            w.writerow([SERVICE, pay.strftime("%m%d"), p["銀行番号"], p["支店番号"], p["預金種目"], p["口座番号"],
                        p["口座名"], r["金額"], f"{i:04d}"])

    # MF仕訳帳インポートCSV
    with open(TEMPLATE, encoding="utf-8-sig", newline="") as f:
        header = next(csv.reader(f))
    mf = out_path(f"{DATE}_MF仕訳帳インポート_支払請求書")
    journal = []
    for i, r in enumerate(rows, 1):
        p = table[r["取得氏名"]]
        d = dt.datetime.strptime(r["請求日"], "%Y/%m/%d").date() if r["請求日"] else prev_end
        row = dict.fromkeys(header, "")
        row.update({
            "取引No": str(i), "取引日": f"{d.year}/{d.month}/{d.day}",
            "借方勘定科目": p["借方勘定科目"], "借方補助科目": p["借方補助科目"], "借方部門": p["借方部門"],
            "借方インボイス": p["借方インボイス"], "借方金額(円)": r["金額"],
            "貸方勘定科目": p["貸方勘定科目"], "貸方補助科目": p["貸方補助科目"], "貸方金額(円)": r["金額"],
            "摘要": f"{r['取得氏名']} {d.month}月分",
        })
        journal.append(row)
    with open(mf, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=header)
        w.writeheader()
        w.writerows(journal)

    # 保存した2つのファイルを読み直して検算する
    want = sum(int(r["金額"]) for r in rows)
    with open(bank, encoding="cp932", newline="") as f:
        raw = f.read()
    bank_rows = list(csv.reader(raw.splitlines()))
    with open(mf, encoding="utf-8-sig", newline="") as f:
        mf_rows = list(csv.DictReader(f))
    bank_sum = sum(int(b[7]) for b in bank_rows)
    dr = sum(int(m["借方金額(円)"]) for m in mf_rows)
    cr = sum(int(m["貸方金額(円)"]) for m in mf_rows)
    crlf = raw.count("\r\n") == len(bank_rows) and "\n" not in raw.replace("\r\n", "")
    print(f"振込日: {pay.year}/{pay.month}/{pay.day}（CSV の振込実行日 {pay:%m%d}）")
    print(f"保存: claude/out/{bank.name}（{len(bank_rows)}行・Shift-JIS・{'CRLF' if crlf else '⚠️ 改行が CRLF ではない'}・見出しなし）")
    print(f"保存: claude/out/{mf.name}（{len(mf_rows)}行）")
    print("No\t取得氏名\t金額の言葉\t請求書の金額\t振込CSV\t口座\t取引日\t借方\t貸方\t判定\tPDF")
    ok = len(bank_rows) == len(mf_rows) == len(rows) and crlf
    for i, (r, b, m) in enumerate(zip(rows, bank_rows, mf_rows), 1):
        p = table[r["取得氏名"]]
        row_ok = (b[0] == SERVICE and b[1] == pay.strftime("%m%d") and b[8] == f"{i:04d}"
                  and int(b[7]) == int(m["借方金額(円)"]) == int(m["貸方金額(円)"]) == int(r["金額"]))
        ok &= row_ok
        print(f"{i}\t{r['取得氏名']}\t{r['金額の言葉']}\t{int(r['金額']):,}\t{int(b[7]):,}"
              f"\t{p['銀行番号']}-{p['支店番号']} {p['預金種目']} {p['口座番号']} {p['口座名']}"
              f"\t{m['取引日']}{'（請求日なし→振込日の前月末）' if not r['請求日'] else ''}"
              f"\t{m['借方勘定科目']}{'/' + m['借方補助科目'] if m['借方補助科目'] else ''}"
              f"\t{m['貸方勘定科目']}{'/' + m['貸方補助科目'] if m['貸方補助科目'] else ''}"
              f"\t{'一致' if row_ok else '⚠️ 不一致'}\t{r['ファイル']}")
    ok &= bank_sum == dr == cr == want
    print(f"検算: 請求書の合計 {want:,} ／ 振込CSVの金額の合計 {bank_sum:,} ／ 仕訳の借方合計 {dr:,} ／ 貸方合計 {cr:,}"
          f"（{len(rows)}件）→ {'一致' if ok else '⚠️ 不一致'}")
    if not ok:
        bank.unlink()
        mf.unlink()
        stop("STOP", f"保存したCSVの件数・金額が請求書と合わないので、作った2つのファイル（{bank.name}・{mf.name}）を消しました")
    print(f"読み取りCSV（claude/tmp/{READ.name}）は残しています（直して作り直すときに使う。次の請求書を読むときは書き直す）")


def main():
    if not (ROOT / "claude").is_dir():
        stop("STOP", f"{ROOT} は業務フォルダではありません（claude/ がありません）。業務フォルダで起動するか、/cloud-acct:new-project で作ってください")
    if "--list" in argv:
        print("claude/in/ のPDF:")
        for i, p in enumerate(pdfs(), 1):
            print(f"  {i}. {os.path.basename(p)}")
    elif "--text" in argv:
        for p in pick(NAMES):
            print(f"===== {os.path.basename(p)} =====\n{text_of(p)}\n")
    elif "--dates" in argv:
        dates()
    elif "--clear" in argv:
        if READ.exists():
            READ.unlink()
        print("読み取りCSVを消しました")
    else:
        build()


if __name__ == "__main__":
    main()
