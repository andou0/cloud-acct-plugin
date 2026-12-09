"""普通預金の明細（Claude が通帳の画像・PDFから書き起こした読み取りCSV）→ MF自動連携インポートCSV（1ファイル＝1CSV）
（cloud-acct プラグインの bank-statement スキルが使う）

業務フォルダ = 引数で渡したフォルダ（省略時は今のフォルダ）。

使い方:
    python3 bank_statement_csv.py {業務フォルダ} --list               # claude/in/ の画像・PDF（入力済_ 付きも）を表示する
    python3 bank_statement_csv.py {業務フォルダ} --text [ファイル名 …] # PDFの文字を表示する（pdfplumber が無ければ使わない）
    python3 bank_statement_csv.py {業務フォルダ} --check [ファイル名 …] # 読み取りCSVを検算し、取引の行を番号付きで表示する（CSVは作らない）
    python3 bank_statement_csv.py {業務フォルダ} [ファイル名=行 …]    # 検算し、ファイルごとに「行」番目の取引から後をCSVにする（=行 を省くと1行目から。=3-10 なら3〜10行目だけ）
    python3 bank_statement_csv.py {業務フォルダ} --done                # 設定が「付ける」なら、前回CSVにしたファイルに 入力済_ を付ける。読み取りCSV・前回の記録を消す
    python3 bank_statement_csv.py {業務フォルダ} --clear               # 読み取りCSV・前回の記録を消す（CSVを作らずに終わるとき）
止まるとき（CSVは作らない）: [ファイルなし] [読み取りなし] [残高] [STOP]

読み取りCSV（claude/tmp/bank_statement_読み取り.csv。UTF-8）の列: ファイル,日付,内容,出金額,入金額,残高
  - ファイルごとに古い順に書く。最初の行は「繰越」（日付・出金・入金は空、残高だけ。無ければ書かない）
  - 日付は西暦の yyyy/mm/dd。金額は数字だけ（, と * は書いてあってもよい）
"""
import csv
import re
import sys
import unicodedata
from datetime import date
from pathlib import Path

for _s in (sys.stdout, sys.stderr):  # Windows でも日本語が文字化けしないように
    _s.reconfigure(encoding="utf-8")

PLUGIN = Path(__file__).resolve().parent.parent  # プラグインのフォルダ
TEMPLATE = PLUGIN / "templates" / "project" / "claude" / "tmp" / "tmp_MF自動連携インポート用.csv"  # MF自動連携インポートの列

OPTIONS = ("--list", "--text", "--check", "--done", "--clear")
args = [a for a in sys.argv[1:] if a not in OPTIONS]
MODE = next((o for o in OPTIONS if o in sys.argv[1:]), "")
ROOT = Path(args[0] if args else ".").expanduser().resolve()  # 業務フォルダ
START = {}  # ファイル名(NFC) → 取り込む最初の行（取引の行の番号。繰越は数えない）
END = {}  # ファイル名(NFC) → 取り込む最後の行（=3-10 のとき。無ければ最後まで）
NAMES = []  # 通帳のファイルの名前（省略時は claude/in/ の画像・PDF全部）
for _a in args[1:]:
    _m = re.fullmatch(r"(.+)=(\d+)(?:-(\d+))?", _a)
    _n = _m[1] if _m else _a
    NAMES.append(_n)
    START[unicodedata.normalize("NFC", _n.strip())] = int(_m[2]) if _m else 1
    if _m and _m[3]:
        END[unicodedata.normalize("NFC", _n.strip())] = int(_m[3])
IN_DIR = ROOT / "claude" / "in"
OUT_DIR = ROOT / "claude" / "out"
SETTINGS = ROOT / "claude" / "settings" / "普通預金.md"
READ = ROOT / "claude" / "tmp" / "bank_statement_読み取り.csv"  # Claude が書く読み取りCSV
LAST = ROOT / "claude" / "tmp" / "bank_statement_前回.txt"  # 前回CSVにしたファイル（--done で使い、使ったら消す）
# 読み取りCSV（通帳の明細）・前回の記録（銀行名・支店名の入ったファイル名）は、作業が終わったら残さない（漏れのもとになるため）
DONE = "入力済_"
DONE_KEY = "ファイルに入力済_を付ける"  # 設定ファイルの行。値は 付ける・付けない・未設定
EXTS = {".pdf", ".png", ".jpg", ".jpeg", ".heic", ".tif", ".tiff"}
READ_COLS = ["ファイル", "日付", "内容", "出金額", "入金額", "残高"]
CARRY = "繰越"
SETTINGS_INIT = f"""# 普通預金 MF自動連携インポートCSV作成 の設定

> cloud-acct プラグインの `bank-statement` が読む。値は「付ける」か「付けない」（それ以外は「未設定」として、次回また聞かれる）

{DONE_KEY}: 未設定
"""


def stop(tag, msg):
    raise SystemExit(f"[{tag}] {msg}")


def nfc(s):
    """Mac のファイル名（濁点が別の文字）と、Claude が書いた名前を同じ形にそろえる"""
    return unicodedata.normalize("NFC", s.strip())


def done_setting():
    if not SETTINGS.exists():
        return "未設定"
    for l in SETTINGS.read_text(encoding="utf-8").split("\n"):
        m = re.match(rf"\s*{DONE_KEY}\s*[:：]\s*(\S*)", l)
        if m:
            return m[1] if m[1] in ("付ける", "付けない") else "未設定"
    return "未設定"


def files():
    if not IN_DIR.is_dir():
        return []
    found = sorted(p for p in IN_DIR.iterdir() if p.suffix.lower() in EXTS)
    if not NAMES or MODE == "--list":
        return found
    have = {nfc(p.name): p for p in found}
    gone = [n for n in NAMES if nfc(n) not in have]
    if gone:
        stop("STOP", f"claude/in/ に無いファイルを指定しました（画像とPDF以外は読みません）: {'、'.join(gone)}")
    return [have[nfc(n)] for n in dict.fromkeys(NAMES)]


def amount(s, where):
    s = (s or "").replace(",", "").replace("*", "").replace("¥", "").replace("￥", "").replace("円", "").strip()
    if not s:
        return 0
    if not re.fullmatch(r"\d+", s):
        stop("STOP", f"{where}: 金額が数字ではありません（{s}）")
    return int(s)


def parse_date(s, where):
    m = re.fullmatch(r"(\d{4})[/\-.](\d{1,2})[/\-.](\d{1,2})", (s or "").strip())
    if not m:
        stop("STOP", f"{where}: 日付は西暦の yyyy/mm/dd で書いてください（{s}）")
    try:
        return date(int(m[1]), int(m[2]), int(m[3]))
    except ValueError:
        stop("STOP", f"{where}: ありえない日付です（{s}）")


def read_rows():
    """読み取りCSVを {ファイル名(NFC): [行, …]} にする"""
    if not READ.exists():
        stop("読み取りなし", f"読み取りCSV（claude/tmp/{READ.name}）がありません。通帳を読み取って書いてから実行してください")
    with open(READ, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        miss = [c for c in READ_COLS if c not in (reader.fieldnames or [])]
        if miss:
            stop("STOP", f"読み取りCSVに列がありません: {'・'.join(miss)}（列: {','.join(READ_COLS)}）")
        raw = list(reader)
    by_file = {}
    for n, r in enumerate(raw, start=2):
        where = f"読み取りCSVの{n}行目（{r['ファイル']}）"
        name = nfc(r["ファイル"] or "")
        if not name:
            stop("STOP", f"{where}: ファイルが空です")
        memo = (r["内容"] or "").strip()
        out_amt, in_amt = amount(r["出金額"], where), amount(r["入金額"], where)
        bal_s = (r["残高"] or "").strip()
        bal = amount(bal_s, where) if bal_s else None
        if bal is None:
            stop("STOP", f"{where}: 残高がありません（検算に使うので書いてください）")
        rows = by_file.setdefault(name, [])
        if memo == CARRY and not out_amt and not in_amt:
            rows.append({"carry": True, "bal": bal, "line": n})
            continue
        if out_amt and in_amt:
            stop("STOP", f"{where}: 出金と入金の両方に金額があります")
        if not out_amt and not in_amt:
            stop("STOP", f"{where}: 出金・入金のどちらにも金額がありません")
        rows.append({"carry": False, "date": parse_date(r["日付"], where), "memo": memo,
                     "out": out_amt, "in": in_amt, "bal": bal, "line": n})
    if not by_file:
        stop("読み取りなし", f"読み取りCSV（claude/tmp/{READ.name}）に行がありません")
    return by_file


def check(by_file, fs):
    """選んだファイルと読み取りCSVが合っているか、ファイルの中で「前の残高＋入金−出金＝残高」かを確かめる"""
    have = {nfc(p.name) for p in fs}
    extra = [n for n in by_file if n not in have]
    if extra:
        stop("STOP", f"読み取りCSVに、選んだファイルに無いファイルがあります: {'、'.join(extra)}")
    unread = sorted(have - set(by_file))
    if unread:
        stop("STOP", f"読み取りCSVに無いファイルがあります（まだ読んでいない）: {'、'.join(unread)}")
    errors = []
    for name, rows in by_file.items():
        bal = None
        for r in rows:
            if r["carry"]:
                bal = r["bal"]
                continue
            if bal is not None and bal + r["in"] - r["out"] != r["bal"]:
                errors.append(f"{name}（読み取りCSVの{r['line']}行目 {r['date']:%Y/%m/%d} {r['memo']}）: "
                              f"前の残高 {bal:,} ＋ 入金 {r['in']:,} − 出金 {r['out']:,} ＝ {bal + r['in'] - r['out']:,} ですが、残高は {r['bal']:,}")
            bal = r["bal"]
        if not any(not r["carry"] for r in rows):
            stop("STOP", f"{name}: 取引の行がありません（繰越だけ）")
    if errors:
        stop("残高", "残高が合わない行があります（読み間違いの可能性）\n  " + "\n  ".join(errors))


def show_rows(by_file):
    for name, rows in by_file.items():
        rows = [r for r in rows if not r["carry"]]
        print(f"\n**{name}**（{len(rows)}行）\n")
        print("| 行 | 日付 | 内容 | 出金 | 入金 | 残高 |")
        print("| --: | -- | -- | --: | --: | --: |")
        for i, r in enumerate(rows, 1):
            o = f"{r['out']:,}" if r["out"] else ""
            n = f"{r['in']:,}" if r["in"] else ""
            print(f"| {i} | {r['date']:%Y/%m/%d} | {r['memo'].replace('|', '｜')} | {o} | {n} | {r['bal']:,} |")
    print("\n何行目から取り込みますか？ ファイルごとに番号で書いてください（全部なら 1。途中からなら、MF に最後に入っている取引の次の行の番号。途中までなら「3-10」のように。CSVにしないファイルは「やめる」）")
    # この表示はユーザーに見えないため、Claude に表を書かせてから聞かせる（ファイルが1つ・画像だけのときに表を飛ばしたため）
    # 選ぶ画面（AskUserQuestion）を使うと、表を書かずに選ぶ画面を出したため、チャットで聞く（0.8.34）
    print("\n[次にすること] ユーザーにはこの表示が見えません。上の表（ファイル名の行から表の最後まで。全ファイル分）と最後の問いを、"
          "そのままチャットに書いて返信を終えてください。表を書かずに聞かないでください。選ぶ画面（AskUserQuestion）は使わないでください")


def write_csvs(by_file):
    with open(TEMPLATE, encoding="utf-8-sig", newline="") as f:
        header = next(csv.reader(f))
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for name, rows in by_file.items():
        rows = [r for r in rows if not r["carry"]]
        start = START.get(name, 1)
        if not 1 <= start <= len(rows):
            stop("STOP", f"{name}: 取り込む最初の行 {start} がありません（取引は {len(rows)}行）")
        end = END.get(name, len(rows))
        if not start <= end <= len(rows):
            stop("STOP", f"{name}: 取り込む最後の行 {end} がありません（{start}行目から・取引は {len(rows)}行）")
        span = f"{start}〜{end}行目" if name in END else f"{start}行目から"
        rows = rows[start - 1:end]
        stem = Path(name).stem.removeprefix(DONE)
        out = OUT_DIR / f"{stem}_MF自動連携.csv"  # 同じ名前があれば上書き
        with open(out, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=header, lineterminator="\r\n")
            w.writeheader()
            for r in rows:
                w.writerow({"日付": r["date"].strftime("%Y/%m/%d"), "内容": r["memo"],
                            "出金額": str(r["out"]) if r["out"] else "", "入金額": str(r["in"]) if r["in"] else ""})
        with open(out, encoding="utf-8-sig", newline="") as f:  # 保存したCSVを読み直して確かめる
            saved = list(csv.DictReader(f))
        s_in = sum(int(r["入金額"] or 0) for r in saved)
        s_out = sum(int(r["出金額"] or 0) for r in saved)
        if (len(saved), s_in, s_out) != (len(rows), sum(r["in"] for r in rows), sum(r["out"] for r in rows)):
            stop("STOP", f"保存したCSV（claude/out/{out.name}）の件数・金額が読み取りと合いません")
        print(f"保存: claude/out/{out.name}（{name}・{span} {len(saved)}件・入金合計 {s_in:,}・出金合計 {s_out:,}・最終残高 {rows[-1]['bal']:,}）")


def mark_done():
    if not LAST.exists():
        stop("STOP", "前回CSVにした記録がありません（先にCSVを作ってください）")
    names = [n for n in LAST.read_text(encoding="utf-8").split("\n") if n]
    if done_setting() == "付ける":
        have = {nfc(p.name): p for p in IN_DIR.iterdir()} if IN_DIR.is_dir() else {}
        gone = [n for n in names if n not in have]
        if gone:
            stop("STOP", f"claude/in/ に見当たらないファイルがあります（名前を変えていません）: {'、'.join(gone)}")
        for n in names:
            if n.startswith(DONE):
                continue
            have[n].rename(IN_DIR / (DONE + have[n].name))
            print(f"入力済: claude/in/{DONE + n}")
    clear()


def clear():
    """読み取りCSV・前回の記録を消す"""
    for p in (READ, LAST):
        if p.exists():
            p.unlink()
            print(f"消した: claude/tmp/{p.name}")


def main():
    if not (ROOT / "claude").is_dir():
        stop("STOP", f"{ROOT} は業務フォルダではありません（claude/ がありません）。業務フォルダで起動するか、/cloud-acct:new-project で作ってください")
    if not SETTINGS.exists():
        SETTINGS.parent.mkdir(parents=True, exist_ok=True)
        SETTINGS.write_text(SETTINGS_INIT, encoding="utf-8")
    elif "口座の一覧" in SETTINGS.read_text(encoding="utf-8"):
        # 0.8.25 までの設定（口座の一覧・最終残高）は使わないので、今の形に書き直す（入力済_の答えは残す）
        SETTINGS.write_text(SETTINGS_INIT.replace(": 未設定", f": {done_setting()}"), encoding="utf-8")
        print("claude/settings/普通預金.md を今の形に書き直しました（口座の一覧・残高は使わなくなったため）")
    old_last = ROOT / "claude" / "tmp" / "bank_statement_前回.csv"  # 0.8.25 までの記録
    if old_last.exists():
        old_last.unlink()
    if MODE == "--done":
        mark_done()
        return
    if MODE == "--clear":
        clear()
        return
    fs = files()
    if not fs:
        stop("ファイルなし", "claude/in/ に画像・PDFがありません")
    if MODE == "--list":
        print("claude/in/ の画像・PDF:")
        for i, p in enumerate(fs, 1):
            print(f"  {i}. {p.name}")
        return
    if MODE == "--text":
        try:
            import pdfplumber
        except ImportError:
            print("pdfplumber が無いので、PDFの文字は表示できません（画像として読んでください）")
            return
        for p in fs:
            if p.suffix.lower() != ".pdf":
                continue
            with pdfplumber.open(p) as pdf:
                text = "\n".join(page.extract_text() or "" for page in pdf.pages)
            print(f"===== {p.name} =====\n{text if text.strip() else '（文字なし: 画像のPDF。画像として読む）'}\n")
        return

    by_file = read_rows()
    check(by_file, fs)
    if MODE == "--check":
        show_rows(by_file)
        return
    write_csvs(by_file)
    LAST.parent.mkdir(parents=True, exist_ok=True)
    LAST.write_text("\n".join(by_file), encoding="utf-8")
    print(f"{DONE_KEY}: {done_setting()}（ファイルの名前はまだ変えていません）")


if __name__ == "__main__":
    main()
