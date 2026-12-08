"""普通預金の明細（Claude が通帳の画像・PDFから書き起こした読み取りCSV）→ MF自動連携インポートCSV
（cloud-acct プラグインの bank-statement スキルが使う）

口座の一覧は業務フォルダの claude/settings/普通預金.md の表から読む（無ければ空の表で作る）。
業務フォルダ = 引数で渡したフォルダ（省略時は今のフォルダ）。

使い方:
    python3 bank_statement_csv.py {業務フォルダ} --list                   # claude/in/ の画像・PDF（入力済_ 付きも）と、登録済みの口座を表示する
    python3 bank_statement_csv.py {業務フォルダ} --text [ファイル名 …]     # PDFの文字を表示する（文字の入ったPDFを読むとき用。pdfplumber が無ければ使わない）
    python3 bank_statement_csv.py {業務フォルダ} [ファイル名 …]           # 読み取りCSVを検算し、MF自動連携インポートCSVを作る（ファイルの名前は変えない）
    python3 bank_statement_csv.py {業務フォルダ} [ファイル名 …] --allow-gap # 前回の最終残高と今回の繰越が違っても作る（ユーザーが確かめたときだけ）
  ファイル名 = ユーザーが選んだ通帳のファイル（省略時は claude/in/ の画像・PDF全部）。渡したファイルは全部、読み取りCSVに無いと止まる
    python3 bank_statement_csv.py {業務フォルダ} --done        # 前回CSVにした口座の最終日・最終残高を記録し、設定が「付ける」なら 入力済_ を付ける
止まるとき（CSVは作らない）: [ファイルなし] [読み取りなし] [口座] [残高] [つながり] [STOP]

読み取りCSV（claude/tmp/bank_statement_読み取り.csv。UTF-8）の列: ファイル,口座,日付,内容,出金額,入金額,残高
  - 1ファイル＝1口座。ファイルごとに古い順に書く。最初の行は「繰越」（日付・出金・入金は空、残高だけ）
  - 日付は西暦の yyyy/mm/dd（和暦は直してから書く）。金額は数字だけ（, と * は書いてあってもよい）
"""
import csv
import os
import re
import sys
from datetime import date
from pathlib import Path

for _s in (sys.stdout, sys.stderr):  # Windows でも日本語・記号（⚠️ など）が文字化け・エラーにならないように
    _s.reconfigure(encoding="utf-8")

PLUGIN = Path(__file__).resolve().parent.parent  # プラグインのフォルダ
TEMPLATE = PLUGIN / "templates" / "project" / "claude" / "tmp" / "tmp_MF自動連携インポート用.csv"  # MF自動連携インポートの列

OPTIONS = ("--list", "--text", "--done", "--allow-gap")
args = [a for a in sys.argv[1:] if a not in OPTIONS]
MODE = next((o for o in OPTIONS if o in sys.argv[1:]), "")
ALLOW_GAP = "--allow-gap" in sys.argv[1:]
ROOT = Path(args[0] if args else ".").expanduser().resolve()  # 業務フォルダ
NAMES = args[1:]  # 通帳のファイルの名前（省略時は claude/in/ の画像・PDF全部）
IN_DIR = ROOT / "claude" / "in"
OUT_DIR = ROOT / "claude" / "out"
SETTINGS = ROOT / "claude" / "settings" / "普通預金.md"
READ = ROOT / "claude" / "tmp" / "bank_statement_読み取り.csv"  # Claude が書く読み取りCSV
LAST = ROOT / "claude" / "tmp" / "bank_statement_前回.csv"  # 前回CSVにしたファイル・口座の最終日・最終残高（--done で使い、使ったら消す）
DONE = "入力済_"
DONE_KEY = "ファイルに入力済_を付ける"  # 設定ファイルの行。値は 付ける・付けない・未設定
EXTS = {".pdf", ".png", ".jpg", ".jpeg", ".heic", ".tif", ".tiff"}
READ_COLS = ["ファイル", "口座", "日付", "内容", "出金額", "入金額", "残高"]
ACC_COLS = ["口座", "銀行", "支店", "口座番号の下4桁", "最終日", "最終残高"]
CARRY = "繰越"
SETTINGS_INIT = """# 普通預金 MF自動連携インポートCSV作成 の設定

> この会社の口座と、前回取り込んだところまで。cloud-acct プラグインの `bank-statement` が読み、Claude とスクリプトが書き込む
> このファイルは直接直してもよい（次の実行から使われる）。直すときの注意:
> - 「ファイルに入力済_を付ける」「口座の一覧」の行は消さない・名前を変えない
> - 表は `|` 区切りのまま書き、表の途中に空行を入れない（セルの中に `|` は使えない）
> - 「口座」は出力するCSVの名前に使う呼び名（例: サンプル銀行本店営業部。銀行名＋支店名）。同じ呼び名を2行書かない
> - 「最終日」「最終残高」は前回取り込んだ最後の日と残高（CSVを確かめたあとスクリプトが書く。空なら前回とのつながりを確かめない）
> - 「ファイルに入力済_を付ける:」の値は「付ける」か「付けない」（それ以外は「未設定」として、次回また聞かれる）

ファイルに入力済_を付ける: 未設定

口座の一覧

| 口座 | 銀行 | 支店 | 口座番号の下4桁 | 最終日 | 最終残高 |
| ---- | ---- | ---- | --------------- | ------ | -------- |
"""


def stop(tag, msg):
    raise SystemExit(f"[{tag}] {msg}")


def ensure_settings():
    if not SETTINGS.exists():
        SETTINGS.parent.mkdir(parents=True, exist_ok=True)
        SETTINGS.write_text(SETTINGS_INIT, encoding="utf-8")
        print(f"設定ファイルを作りました: claude/settings/{SETTINGS.name}")


def table_pos(lines, title):
    """設定ファイルで title で始まる行の後の表の、データ行の行番号の範囲（見出し行の番号, 終わりの次の番号）"""
    pos = [i for i, l in enumerate(lines) if l.strip().startswith(title)]
    if len(pos) != 1:
        stop("STOP", f"claude/settings/{SETTINGS.name} に「{title}」の行が{'見つかりません' if not pos else f'{len(pos)}行あります'}")
    i = pos[0] + 1
    while i < len(lines) and not lines[i].strip():
        i += 1
    head = i
    while i < len(lines) and lines[i].strip().startswith("|"):
        i += 1
    if i - head < 2:
        stop("STOP", f"claude/settings/{SETTINGS.name} の「{title}」の後に表がありません")
    return head, i


def accounts():
    """口座の一覧を {口座: {列: 値}} で返す"""
    lines = SETTINGS.read_text(encoding="utf-8").split("\n")
    head, end = table_pos(lines, "口座の一覧")
    out = {}
    for l in lines[head + 2:end]:
        cells = [c.strip() for c in l.strip().strip("|").split("|")]
        row = dict(zip(ACC_COLS, cells + [""] * len(ACC_COLS)))
        if not row["口座"]:
            continue
        if row["口座"] in out:
            stop("STOP", f"口座の一覧に「{row['口座']}」が2行あります")
        out[row["口座"]] = row
    return out


def save_last_balance(updates):
    """口座の一覧の 最終日・最終残高 を書き換える（updates = {口座: (日付, 残高)}）"""
    lines = SETTINGS.read_text(encoding="utf-8").split("\n")
    head, end = table_pos(lines, "口座の一覧")
    for i in range(head + 2, end):
        cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
        cells += [""] * (len(ACC_COLS) - len(cells))
        if cells[0] in updates:
            d, bal = updates[cells[0]]
            cells[4], cells[5] = d, f"{bal:,}"
            lines[i] = "| " + " | ".join(cells) + " |"
    SETTINGS.write_text("\n".join(lines), encoding="utf-8")


def done_setting():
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
    have = {p.name: p for p in found}
    gone = [n for n in NAMES if n not in have]
    if gone:
        stop("STOP", f"claude/in/ に無いファイルを指定しました（画像とPDF以外は読みません）: {'、'.join(gone)}")
    return [have[n] for n in dict.fromkeys(NAMES)]


def need_files():
    fs = files()
    if not fs:
        stop("ファイルなし", "claude/in/ に画像・PDFがありません")
    return fs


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
    """読み取りCSVを {ファイル: {"口座", "rows": [...]} } にする（ファイルの順は書いた順）"""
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
        name, acc = (r["ファイル"] or "").strip(), (r["口座"] or "").strip()
        if not name or not acc:
            stop("STOP", f"{where}: ファイル・口座が空です")
        g = by_file.setdefault(name, {"口座": acc, "rows": []})
        if g["口座"] != acc:
            stop("STOP", f"{where}: 1つのファイルに口座が2つあります（{g['口座']}・{acc}）")
        memo = (r["内容"] or "").strip()
        out_amt, in_amt = amount(r["出金額"], where), amount(r["入金額"], where)
        bal_s = (r["残高"] or "").strip()
        bal = amount(bal_s, where) if bal_s else None
        if memo == CARRY and not out_amt and not in_amt:
            if bal is None:
                stop("STOP", f"{where}: 繰越の行に残高がありません")
            g["rows"].append({"carry": True, "bal": bal, "line": n})
            continue
        if out_amt and in_amt:
            stop("STOP", f"{where}: 出金と入金の両方に金額があります")
        if not out_amt and not in_amt:
            stop("STOP", f"{where}: 出金・入金のどちらにも金額がありません")
        if bal is None:
            stop("STOP", f"{where}: 残高がありません（検算に使うので書いてください）")
        g["rows"].append({"carry": False, "date": parse_date(r["日付"], where), "memo": memo,
                          "out": out_amt, "in": in_amt, "bal": bal, "line": n})
    if not by_file:
        stop("読み取りなし", f"読み取りCSV（claude/tmp/{READ.name}）に行がありません")
    return by_file


def check(by_file, accs):
    """残高の連続・日付の順・前回とのつながりを確かめる。口座ごとの明細を返す"""
    have = {p.name for p in files()}
    unknown_files = [n for n in by_file if n not in have]
    if unknown_files:
        stop("STOP", f"読み取りCSVに、読むファイル（claude/in/ の画像・PDF・指定したファイル）に無いファイルがあります: {'、'.join(unknown_files)}")
    unread = sorted(have - set(by_file))
    if unread:
        stop("STOP", f"読み取りCSVに無いファイルがあります（まだ読んでいない）: {'、'.join(unread)}")
    new_acc = sorted({g["口座"] for g in by_file.values() if g["口座"] not in accs})
    if new_acc:
        stop("口座", "口座の一覧に無い口座があります\n  " + "\n  ".join(
            f"{a}（{'、'.join(n for n, g in by_file.items() if g['口座'] == a)}）" for a in new_acc))

    errors, gaps, result = [], [], {}
    for name, g in by_file.items():  # ファイルを書いた順につなげる（同じ口座の2ファイル目は、1ファイル目の続き）
        acc = g["口座"]
        st = result.setdefault(acc, {"start": None, "start_known": True, "rows": [], "bal": None, "files": []})
        st["files"].append(name)
        for r in g["rows"]:
            if r["carry"]:
                if st["bal"] is None:
                    st["start"], st["bal"] = r["bal"], r["bal"]
                elif r["bal"] != st["bal"]:
                    errors.append(f"{name}（読み取りCSVの{r['line']}行目）: 繰越 {r['bal']:,} が、前の行の残高 {st['bal']:,} と違います")
                    st["bal"] = r["bal"]
                continue
            if st["bal"] is None:  # 繰越が無い: 1行目は検算できない
                st["start"] = r["bal"] + r["out"] - r["in"]
                st["start_known"] = False
                st["bal"] = st["start"]
            want = st["bal"] + r["in"] - r["out"]
            if want != r["bal"]:
                errors.append(f"{name}（読み取りCSVの{r['line']}行目 {r['date']:%Y/%m/%d} {r['memo']}）: "
                              f"前の残高 {st['bal']:,} ＋ 入金 {r['in']:,} − 出金 {r['out']:,} ＝ {want:,} ですが、残高は {r['bal']:,}")
            if st["rows"] and r["date"] < st["rows"][-1]["date"]:
                errors.append(f"{name}（読み取りCSVの{r['line']}行目）: 日付 {r['date']:%Y/%m/%d} が前の行より前です（古い順に書く）")
            st["rows"].append(r)
            st["bal"] = r["bal"]
    if errors:
        stop("残高", "残高が合わない行があります（読み間違いの可能性）\n  " + "\n  ".join(errors))

    for acc, st in result.items():
        if not st["rows"]:
            stop("STOP", f"{acc}: 取引の行がありません（繰越だけ）")
        last_bal = accs[acc]["最終残高"].replace(",", "")
        last_day = accs[acc]["最終日"]
        if last_bal and re.fullmatch(r"\d+", last_bal):
            if int(last_bal) != st["start"]:
                gaps.append(f"{acc}: 前回の最終残高 {int(last_bal):,}（{last_day}）と、今回の繰越 {st['start']:,} が違います（間の明細が抜けている可能性）")
            if last_day and st["rows"][0]["date"] <= parse_date(last_day, f"口座の一覧（{acc}）の最終日"):
                gaps.append(f"{acc}: 今回の最初の日 {st['rows'][0]['date']:%Y/%m/%d} が、前回の最終日 {last_day} 以前です（二重に取り込むおそれ）")
    if gaps and not ALLOW_GAP:
        stop("つながり", "前回取り込んだところとつながりません\n  " + "\n  ".join(gaps))
    for g in gaps:
        print(f"注意（--allow-gap で作成）: {g}")
    return result


def out_path(yyyymm, acc):
    """同じ名前のCSVがあれば _2・_3 … を付ける（前のCSVを消さない）"""
    safe = re.sub(r'[\\/:*?"<>|\s]', "", acc)
    base = OUT_DIR / f"{yyyymm}_MF自動連携インポート_{safe}"
    path, n = base.with_suffix(".csv"), 1
    while path.exists():
        n += 1
        path = OUT_DIR / f"{base.name}_{n}.csv"
    return path


def write_csvs(result):
    with open(TEMPLATE, encoding="utf-8-sig", newline="") as f:
        header = next(csv.reader(f))
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    ok_all, last = True, []
    for acc, st in result.items():
        months = sorted({r["date"].strftime("%Y%m") for r in st["rows"]})
        bal = st["start"]
        tot = {"outs": [], "n_book": 0, "n_csv": 0, "in_book": 0, "in_csv": 0, "out_book": 0, "out_csv": 0}
        for ym in months:
            rows = [r for r in st["rows"] if r["date"].strftime("%Y%m") == ym]
            out = out_path(ym, acc)
            with open(out, "w", encoding="utf-8-sig", newline="") as f:
                w = csv.DictWriter(f, fieldnames=header, lineterminator="\r\n")
                w.writeheader()
                for r in rows:
                    w.writerow({"日付": r["date"].strftime("%Y/%m/%d"), "内容": r["memo"],
                                "出金額": str(r["out"]) if r["out"] else "", "入金額": str(r["in"]) if r["in"] else ""})
            # 保存したファイルを読み直して、件数・入金・出金の合計を確かめる
            with open(out, encoding="utf-8-sig", newline="") as f:
                saved = list(csv.DictReader(f))
            s_in = sum(int(r["入金額"] or 0) for r in saved)
            s_out = sum(int(r["出金額"] or 0) for r in saved)
            w_in, w_out = sum(r["in"] for r in rows), sum(r["out"] for r in rows)
            end = rows[-1]["bal"]
            ok = len(saved) == len(rows) and s_in == w_in and s_out == w_out and bal + s_in - s_out == end
            ok_all &= ok
            tot["outs"].append(out.name)
            for k, v in (("n_book", len(rows)), ("n_csv", len(saved)), ("in_book", w_in), ("in_csv", s_in),
                         ("out_book", w_out), ("out_csv", s_out)):
                tot[k] += v
            print(f"保存: claude/out/{out.name}（{ym[:4]}/{ym[4:]} {len(saved)}件）")
            bal = end
        # 口座ごとに、通帳（読み取り）とCSVを比べる（月をまたいでも1つの表）
        end_book = st["rows"][-1]["bal"]
        end_csv = st["start"] + tot["in_csv"] - tot["out_csv"]
        mark = lambda x, y: "一致" if x == y else "⚠️ 不一致"
        start_note = "" if st["start_known"] else "（繰越の行が無いので1行目から逆算）"
        print(f"\n口座: {acc}（通帳: {'、'.join(st['files'])} → CSV: {'、'.join(tot['outs'])}）")
        print(f"繰越: {st['start']:,}{start_note}")
        print("項目\t通帳\tCSV\t判定")
        print(f"件数\t{tot['n_book']}\t{tot['n_csv']}\t{mark(tot['n_book'], tot['n_csv'])}")
        print(f"入金合計\t{tot['in_book']:,}\t{tot['in_csv']:,}\t{mark(tot['in_book'], tot['in_csv'])}")
        print(f"出金合計\t{tot['out_book']:,}\t{tot['out_csv']:,}\t{mark(tot['out_book'], tot['out_csv'])}")
        print(f"最終残高\t{end_book:,}\t{end_csv:,}\t{mark(end_book, end_csv)}（CSVは 繰越＋入金合計−出金合計）")
        ok_all &= end_book == end_csv
        last.append((acc, st["rows"][-1]["date"].strftime("%Y/%m/%d"), st["rows"][-1]["bal"], st["files"]))
    if not ok_all:
        stop("STOP", "保存したCSVの件数・金額が読み取りと合いません")
    return last


def mark_done():
    if not LAST.exists():
        stop("STOP", "前回CSVにした記録がありません（先にCSVを作ってください）")
    with open(LAST, encoding="utf-8", newline="") as f:
        rows = list(csv.reader(f))
    updates, names = {}, []
    for acc, d, bal, *fs in rows:
        updates[acc] = (d, int(bal))
        names += [n for n in fs if n]
    save_last_balance(updates)
    for acc, (d, bal) in updates.items():
        print(f"記録: {acc} の最終日 {d}・最終残高 {bal:,}（claude/settings/{SETTINGS.name}）")
    if done_setting() == "付ける":
        gone = [n for n in names if not (IN_DIR / n).exists()]
        if gone:
            stop("STOP", f"claude/in/ に見当たらないファイルがあります（名前を変えていません）: {'、'.join(gone)}")
        for n in names:
            if n.startswith(DONE):
                continue
            (IN_DIR / n).rename(IN_DIR / (DONE + n))
            print(f"入力済: claude/in/{DONE + n}")
    LAST.unlink()


def main():
    if not (ROOT / "claude").is_dir():
        stop("STOP", f"{ROOT} は業務フォルダではありません（claude/ がありません）。業務フォルダで起動するか、/cloud-acct:new-project で作ってください")
    ensure_settings()
    if MODE == "--done":
        mark_done()
        return
    fs = need_files()
    if MODE == "--list":
        print("claude/in/ の画像・PDF:")
        for i, p in enumerate(fs, 1):
            print(f"  {i}. {p.name}")
        accs = accounts()
        print("登録済みの口座:" + ("" if accs else " まだありません"))
        for a in accs.values():
            print(f"  {a['口座']}\t{a['銀行']}\t{a['支店']}\t下4桁 {a['口座番号の下4桁']}\t最終日 {a['最終日'] or '-'}\t最終残高 {a['最終残高'] or '-'}")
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

    accs = accounts()
    result = check(read_rows(), accs)
    last = write_csvs(result)
    print("スキップ0件")
    LAST.parent.mkdir(parents=True, exist_ok=True)
    with open(LAST, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        for acc, d, bal, fs_ in last:
            w.writerow([acc, d, bal, *fs_])
    print(f"{DONE_KEY}: {done_setting()}（ファイルの名前はまだ変えていません）")


if __name__ == "__main__":
    main()
