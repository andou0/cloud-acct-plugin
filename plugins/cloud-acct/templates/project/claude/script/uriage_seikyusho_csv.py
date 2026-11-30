"""売上請求書PDF → MF仕訳帳インポートCSV（目印・科目は SKILL.md「売上請求書 MF仕訳帳CSV作成」の表から読む）

使い方:
    python3 uriage_seikyusho_csv.py          # claude/in/ のPDF（入力済_ 以外）を全部読み、CSVを作り、PDFに 入力済_ を付ける
    python3 uriage_seikyusho_csv.py --text   # 各PDFの文字を表示する（目印を決めるとき用）
止まるとき（CSVは作らない）: [PDFなし] [目印] [科目] [STOP]
"""
import csv
import glob
import os
import re
import sys

import pdfplumber

import config

SECTION = "売上請求書 MF仕訳帳CSV作成"
IN_DIR = os.path.join(os.path.dirname(config.OUT_DIR), "in")
DONE = "入力済_"
ITEMS = ["請求日", "請求書番号", "請求先", "小計", "消費税", "合計"]
NOT_USED = "なし"  # 目印が「なし」の項目は読まない（請求書番号だけ指定できる）
JP = r"぀-ヿ一-鿿"
MONTH = "{請求月}"  # 科目の対応表の摘要に書くと、請求日の月の数字に置き換える（「{請求月}月分」→「6月分」）
INV_NO = "{請求書番号}"  # 科目の対応表の摘要に書くと、請求書番号に置き換える（書かなければ付けない）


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


def pdfs():
    return sorted(p for p in glob.glob(os.path.join(IN_DIR, "*")) if p.lower().endswith(".pdf")
                  and not os.path.basename(p).startswith(DONE))


def text_of(path):
    with pdfplumber.open(path) as pdf:
        return "\n".join(page.extract_text() or "" for page in pdf.pages)


def read_marks():
    marks = {r[0]: (r[1] if len(r) > 1 else "") for r in config.md_table_after(SECTION, "読み取りの目印")}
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
    base = os.path.join(config.OUT_DIR, f"{yyyymm}_MF仕訳帳インポート_売上請求書")
    path, n = base + ".csv", 1
    while os.path.exists(path):
        n += 1
        path = f"{base}_{n}.csv"
    return path


def main():
    files = pdfs()
    if not files:
        raise SystemExit(f"[PDFなし] claude/in/ に読むPDFがありません（{DONE} で始まるものは読みません）")
    if sys.argv[1:] == ["--text"]:
        for p in files:
            print(f"===== {os.path.basename(p)} =====\n{text_of(p)}\n")
        return

    dup = [os.path.basename(p) for p in files if os.path.exists(os.path.join(IN_DIR, DONE + os.path.basename(p)))]
    if dup:
        raise SystemExit(f"[STOP] 同じ名前の {DONE} 付きPDFが既にあります（二重に取り込むおそれ）: {'、'.join(dup)}")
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

    accounts = {r[0]: r for r in config.md_table_after(SECTION, "科目の対応表")}
    new = sorted({i["to"] for i in invoices if i["to"] not in accounts})
    if new:
        raise SystemExit("[科目] 科目の対応表に無い請求先があります\n  " + "\n  ".join(
            f"{t}（{'、'.join(os.path.basename(i['file']) for i in invoices if i['to'] == t)}）" for t in new))

    with open(config.md_path(SECTION, "テンプレート"), encoding="utf-8-sig", newline="") as f:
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
                "摘要": " ".join(memo.replace(MONTH, str(inv["month"])).replace(INV_NO, inv["no"]).split()),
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
        raise SystemExit("[STOP] 保存したCSVの件数・金額が請求書と合いません（PDFに 入力済_ は付けていません）")

    print("スキップ0件")
    for inv in invoices:
        dst = os.path.join(IN_DIR, DONE + os.path.basename(inv["file"]))
        os.rename(inv["file"], dst)
        print(f"入力済: claude/in/{os.path.basename(dst)}")


if __name__ == "__main__":
    main()
