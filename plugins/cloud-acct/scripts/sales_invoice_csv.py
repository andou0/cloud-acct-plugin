"""売上請求書PDF → MF仕訳帳インポートCSV（cloud-acct プラグインの sales-invoice スキルが使う）

目印・科目は業務フォルダの claude/settings/売上請求書.md の表から読む（無ければ空の表で作る）。
業務フォルダ = 引数で渡したフォルダ（省略時は今のフォルダ）。

使い方:
    python3 sales_invoice_csv.py {業務フォルダ} --list               # claude/in/ のPDF（入力済_ 付きも）を表示する
    python3 sales_invoice_csv.py {業務フォルダ} [ファイル名 …]       # 指定したPDF（省略時は claude/in/ のPDF全部）を読み、CSVを作る（PDFの名前は変えない）
    python3 sales_invoice_csv.py {業務フォルダ} --done               # 前回CSVにしたPDFに 入力済_ を付ける
    python3 sales_invoice_csv.py {業務フォルダ} --text [ファイル名 …] # PDFの文字を表示する（目印を決めるとき用）
  ファイル名 = ユーザーが選んだPDF
止まるとき（CSVは作らない）: [pdfplumber] [PDFなし] [目印] [科目] [STOP]
"""
import csv
import glob
import os
import re
import sys
import unicodedata
from pathlib import Path

for _s in (sys.stdout, sys.stderr):  # Windows でも日本語・記号（⚠️ など）が文字化け・エラーにならないように
    _s.reconfigure(encoding="utf-8")

try:
    import pdfplumber
except ImportError:
    raise SystemExit("[pdfplumber] このパソコンには、PDFの文字を読み取るためのライブラリ（pdfplumber）が入っていません。入れるコマンド: python3 -m pip install pdfplumber")

PLUGIN = Path(__file__).resolve().parent.parent  # プラグインのフォルダ
TEMPLATE = PLUGIN / "templates" / "project" / "claude" / "tmp" / "tmp_MF仕訳帳インポート用.csv"  # MF仕訳帳インポートの列

OPTIONS = ("--text", "--done", "--list")
args = [a for a in sys.argv[1:] if a not in OPTIONS]
TEXT_ONLY = "--text" in sys.argv[1:]
MARK_DONE = "--done" in sys.argv[1:]
LIST_ONLY = "--list" in sys.argv[1:]
NAMES = args[1:]  # 読むPDFの名前（省略時は claude/in/ のPDF全部）
ROOT = Path(args[0] if args else ".").expanduser().resolve()  # 業務フォルダ
IN_DIR = str(ROOT / "claude" / "in")
OUT_DIR = str(ROOT / "claude" / "out")
SETTINGS = ROOT / "claude" / "settings" / "売上請求書.md"
LAST = ROOT / "claude" / "tmp" / "sales_invoice_前回のPDF.txt"  # 前回CSVにしたPDFの名前（--done で使い、使ったら消す）
DONE = "入力済_"
DONE_KEY = "PDFに入力済_を付ける"  # 設定ファイルの行。値は 付ける・付けない・未設定（行が無ければ 未設定）
ITEMS = ["請求日", "請求書番号", "請求先", "小計", "消費税", "合計"]
NOT_USED = "なし"  # 目印が「なし」の項目は読まない（請求書番号だけ指定できる）
JP = r"぀-ヿ一-鿿"
SETTINGS_INIT = """# 売上請求書 MF仕訳帳CSV作成 の設定

> この会社の売上請求書の読み取り方と科目。cloud-acct プラグインの `sales-invoice` が読み、Claude が質問しながら書き込む
> このファイルは直接直してもよい（次の実行から使われる）。直すときの注意:
> - 「PDFに入力済_を付ける」「読み取りの目印」「科目の対応表」の行は消さない・名前を変えない
> - 表は `|` 区切りのまま書き、表の途中に空行を入れない（セルの中に `|` は使えない）
> - 請求先は、PDFに書いてある名前と1文字も違わずに書く（違うと別の請求先として、もう一度質問される）
> - 摘要の `{請求先}`・`{請求月}`・`{請求書番号}` は `{}` ごと書く（CSVでは名前・月の数字・番号に置き換わる）。使わない補助科目は空にする
> - 「PDFに入力済_を付ける:」の値は「付ける」か「付けない」（それ以外は「未設定」として、次回また聞かれる）
> - 書き方が違うときは、CSVを作らずに止まる

PDFに入力済_を付ける: 未設定

読み取りの目印

| 項目 | 目印の文字 |
| ---- | ---------- |
""" + "".join(f"| {i} |  |\n" for i in ["請求日", "請求書番号", "請求先", "小計", "消費税", "合計"]) + """
科目の対応表

| 請求先 | 借方科目 | 借方補助科目 | 貸方科目 | 貸方補助科目 | 摘要 |
| ------ | -------- | ------------ | -------- | ------------ | ---- |
"""
MONTH = "{請求月}"  # 科目の対応表の摘要に書くと、請求日の月の数字に置き換える（「{請求月}月分」→「6月分」）
INV_NO = "{請求書番号}"  # 科目の対応表の摘要に書くと、請求書番号に置き換える（書かなければ付けない）
TO = "{請求先}"  # 科目の対応表の摘要に書くと、請求先の名前に置き換える（名前をそのまま書いてもよい）


def pattern(item, mark):
    """目印の文字から、値を取り出す正規表現を作る"""
    m = r"\s*".join(re.escape(c) for c in mark if not c.isspace())  # 「発 行 日」のように字の間に空白があっても読む
    if item == "請求先":  # 「〇〇 御中」のように、値が目印の前にある
        return rf"(?m)^\s*(.+?)\s*{m}"
    head = rf"(?<![{JP}]){m}\s*[:：]?\s*"  # 「税込合計」の中の「合計」などは拾わない
    if item == "請求日":
        return head + r"(\d{4})\s*[年/.\-]\s*(\d{1,2})\s*[月/.\-]\s*(\d{1,2})"
    if item == "請求書番号":
        return head + r"(\S+)"
    return head + r"(?:[（(][^）)\n]*[）)]\s*)?[:：]?\s*[¥￥]?\s*([\d,]+)"  # 「消費税（10%） ¥ 1,300」のかっこ書きは読み飛ばす


def table_after(title):
    """設定ファイルで title で始まる行の後の表の、見出し・区切り行を除いたデータ行を [[列1, 列2, …], …] で返す"""
    lines = SETTINGS.read_text(encoding="utf-8").split("\n")
    pos = [i for i, l in enumerate(lines) if l.strip().startswith(title)]
    if len(pos) != 1:
        raise SystemExit(f"[STOP] claude/settings/{SETTINGS.name} に「{title}」の行が{'見つかりません' if not pos else f'{len(pos)}行あります'}")
    table = []
    for l in lines[pos[0] + 1:]:
        if not l.strip():
            if table:
                break
            continue
        if not l.strip().startswith("|"):
            break
        table.append([c.strip() for c in l.strip().strip("|").split("|")])
    if len(table) < 2:
        raise SystemExit(f"[STOP] claude/settings/{SETTINGS.name} の「{title}」の後に表がありません")
    return table[2:]


def done_setting():
    """設定ファイルの「PDFに入力済_を付ける」の値（付ける・付けない・未設定）"""
    for l in SETTINGS.read_text(encoding="utf-8").split("\n"):
        m = re.match(rf"\s*{DONE_KEY}\s*[:：]\s*(\S*)", l)
        if m:
            return m[1] if m[1] in ("付ける", "付けない") else "未設定"
    return "未設定"


def mark_done():
    """前回CSVにしたPDFに 入力済_ を付ける"""
    if not LAST.exists():
        raise SystemExit("[STOP] 前回CSVにしたPDFの記録がありません（先にCSVを作ってください）")
    names = [n for n in LAST.read_text(encoding="utf-8").split("\n") if n.strip()]
    gone = [n for n in names if not os.path.exists(os.path.join(IN_DIR, n))]
    if gone:
        raise SystemExit(f"[STOP] claude/in/ に見当たらないPDFがあります（名前を変えていません）: {'、'.join(gone)}")
    for n in names:
        if n.startswith(DONE):
            continue
        os.rename(os.path.join(IN_DIR, n), os.path.join(IN_DIR, DONE + n))
        print(f"入力済: claude/in/{DONE + n}")
    LAST.unlink()


def pdfs():
    found = sorted(p for p in glob.glob(os.path.join(IN_DIR, "*")) if p.lower().endswith(".pdf"))
    if not NAMES:
        return found
    nfc = lambda s: unicodedata.normalize("NFC", s.strip())  # Mac のファイル名（濁点が別の文字）と指定した名前をそろえる
    have = {nfc(os.path.basename(p)): p for p in found}
    gone = [n for n in NAMES if nfc(n) not in have]
    if gone:
        raise SystemExit(f"[STOP] claude/in/ に無いPDFを指定しました（PDF以外は読みません）: {'、'.join(gone)}")
    return [have[nfc(n)] for n in dict.fromkeys(NAMES)]


def text_of(path):
    with pdfplumber.open(path) as pdf:
        return "\n".join(page.extract_text() or "" for page in pdf.pages)


def read_marks():
    marks = {r[0]: (r[1] if len(r) > 1 else "") for r in table_after("読み取りの目印")}
    unset = [i for i in ITEMS if not marks.get(i) or (marks[i] == NOT_USED and i != "請求書番号")]
    if unset:
        raise SystemExit(f"[目印] 「読み取りの目印」の表が未設定です: {'・'.join(unset)}")
    return marks


def read_invoice(path, marks):
    """請求書1枚を読む。読めない項目があれば (None, [項目…])"""
    text = text_of(path)
    if not text.strip():
        raise SystemExit(f"[STOP] {os.path.basename(path)} は文字を読み取れないPDFです（紙をスキャンした画像など）")
    found, missing = {}, []
    for item in ITEMS:
        if marks[item] == NOT_USED:
            continue
        hit = re.search(pattern(item, marks[item]), text)
        if hit:
            found[item] = hit
        else:
            missing.append(item)
    if missing:
        return None, missing
    y, mo, d = (int(x) for x in found["請求日"].groups())
    num = lambda item: int(found[item][1].replace(",", ""))
    return {
        "file": path, "date": f"{y}/{mo:02d}/{d:02d}", "yyyymm": f"{y}{mo:02d}", "month": mo,
        "no": found["請求書番号"][1] if "請求書番号" in found else "",
        "to": found["請求先"][1].strip(),
        "subtotal": num("小計"), "tax": num("消費税"), "total": num("合計"),
    }, []


def out_path(yyyymm):
    """同じ名前のCSVがあれば _2・_3 … を付ける（前のCSVを消さない）"""
    base = os.path.join(OUT_DIR, f"{yyyymm}_MF仕訳帳インポート_売上請求書")
    path, n = base + ".csv", 1
    while os.path.exists(path):
        n += 1
        path = f"{base}_{n}.csv"
    return path


def main():
    if not (ROOT / "claude").is_dir():
        raise SystemExit(f"[STOP] {ROOT} は業務フォルダではありません（claude/ がありません）。業務フォルダで起動するか、/cloud-acct:new-project で作ってください")
    if MARK_DONE:
        mark_done()
        return
    files = pdfs()
    if not files:
        raise SystemExit("[PDFなし] claude/in/ にPDFがありません")
    if LIST_ONLY:
        print("claude/in/ のPDF:")
        for i, p in enumerate(files, 1):
            print(f"  {i}. {os.path.basename(p)}")
        return
    if TEXT_ONLY:
        for p in files:
            print(f"===== {os.path.basename(p)} =====\n{text_of(p)}\n")
        return

    if not SETTINGS.exists():
        SETTINGS.parent.mkdir(parents=True, exist_ok=True)
        SETTINGS.write_text(SETTINGS_INIT, encoding="utf-8")
        print(f"設定ファイルを作りました: claude/settings/{SETTINGS.name}")
    marks = read_marks()
    invoices, missing = [], []
    for p in files:
        inv, miss = read_invoice(p, marks)
        if miss:
            missing.append(f"{os.path.basename(p)}: {'・'.join(miss)}")
        else:
            invoices.append(inv)
    if missing:
        raise SystemExit("[目印] 目印の文字が見つからない項目があります\n  " + "\n  ".join(missing))

    bad = [i for i in invoices if i["subtotal"] + i["tax"] != i["total"]]
    if bad:
        raise SystemExit("[STOP] 小計＋消費税＝合計になりません\n  " + "\n  ".join(
            f"{os.path.basename(i['file'])}: 小計 {i['subtotal']:,} ＋ 消費税 {i['tax']:,} ≠ 合計 {i['total']:,}" for i in bad))

    accounts = {r[0]: r for r in table_after("科目の対応表")}
    new = sorted({i["to"] for i in invoices if i["to"] not in accounts})
    if new:
        raise SystemExit("[科目] 科目の対応表に無い請求先があります\n  " + "\n  ".join(
            f"{t}（{'、'.join(os.path.basename(i['file']) for i in invoices if i['to'] == t)}）" for t in new))

    with open(TEMPLATE, encoding="utf-8-sig", newline="") as f:
        header = next(csv.reader(f))

    ok_all = True
    for yyyymm in sorted({i["yyyymm"] for i in invoices}):
        month = sorted((i for i in invoices if i["yyyymm"] == yyyymm), key=lambda i: (i["date"], i["file"]))
        rows = []
        for n, inv in enumerate(month, start=1):
            _, dr, dr_sub, cr, cr_sub, memo = (accounts[inv["to"]] + [""] * 6)[:6]
            row = dict.fromkeys(header, "")
            row.update({
                "取引No": str(n), "取引日": inv["date"],
                "借方勘定科目": dr, "借方補助科目": dr_sub, "借方金額(円)": str(inv["total"]),
                "貸方勘定科目": cr, "貸方補助科目": cr_sub, "貸方金額(円)": str(inv["total"]),
                "摘要": " ".join(memo.replace(TO, inv["to"]).replace(MONTH, str(inv["month"])).replace(INV_NO, inv["no"]).split()),
            })
            rows.append(row)
        out = out_path(yyyymm)
        with open(out, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=header)
            w.writeheader()
            w.writerows(rows)

        # 保存したファイルを読み直して、件数・金額を確かめる
        with open(out, encoding="utf-8-sig", newline="") as f:
            saved = list(csv.DictReader(f))
        dr_sum = sum(int(r["借方金額(円)"] or 0) for r in saved)
        cr_sum = sum(int(r["貸方金額(円)"] or 0) for r in saved)
        want = sum(i["total"] for i in month)
        ok = len(saved) == len(month) and dr_sum == cr_sum == want
        print(f"保存: claude/out/{os.path.basename(out)}（請求書 {len(month)}件 → {len(saved)}行）")
        print("請求日\t請求先\t請求書番号\tPDFの合計\tCSVの金額\t判定\tPDF")
        for inv, r in zip(month, saved):  # 1枚ずつ、PDFの合計とCSVの借方・貸方の金額を比べる
            row_ok = int(r["借方金額(円)"] or 0) == int(r["貸方金額(円)"] or 0) == inv["total"]
            ok &= row_ok
            print(f"{inv['date']}\t{inv['to']}\t{inv['no']}\t{inv['total']:,}\t{int(r['借方金額(円)'] or 0):,}"
                  f"\t{'一致' if row_ok else '⚠️ 不一致'}\t{os.path.basename(inv['file'])}")
        print(f"確認: PDFの合計金額 {want:,} ／ CSVの借方合計 {dr_sum:,} ／ 貸方合計 {cr_sum:,} → {'一致' if ok else '⚠️ 不一致'}")
        ok_all &= ok
    if not ok_all:
        raise SystemExit("[STOP] 保存したCSVの件数・金額が請求書と合いません")

    print("スキップ0件")
    LAST.parent.mkdir(parents=True, exist_ok=True)
    LAST.write_text("\n".join(os.path.basename(i["file"]) for i in invoices) + "\n", encoding="utf-8")
    print(f"{DONE_KEY}: {done_setting()}（PDFの名前はまだ変えていません）")


if __name__ == "__main__":
    main()
