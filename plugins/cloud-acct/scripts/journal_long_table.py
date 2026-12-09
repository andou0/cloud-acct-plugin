"""MF の仕訳帳CSV（書き出し。27 列・CP932・1 ファイル＝1 年度）→ 縦持ちテーブル（借方・貸方を 1 行ずつ）と検算
（cloud-acct プラグインの journal-long-table スキルが使う。cash-flow-statement などほかのスキルも、このスクリプトを実行するか import して使う）

業務フォルダ = 引数で渡したフォルダ（省略時は今のフォルダ）。

使い方:
    python3 journal_long_table.py {業務フォルダ} --list            # claude/in/ の CSV と、仕訳帳CSVか（ヘッダが合うか）を表示する
    python3 journal_long_table.py {業務フォルダ} {ファイル名} [--法人|--個人] [--start yyyy/mm/dd --end yyyy/mm/dd]
        # 検算し、縦持ちテーブルを claude/out/{作成日 yyyymmdd}_縦持ち_{ファイル名}.csv（UTF-8）に書く（同じ日なら上書き。古い日のものは残す）
止まるとき（縦持ちテーブルは作らない）:
    [ファイルなし] [ヘッダ] ヘッダが 27 列の仕訳帳CSVと違う（推測で読まない）
    [貸借] 取引No ごとの借方と貸方の合計が合わない
    [期間] 年度の期間が開始仕訳・仕訳の日付から分からない（--start・--end で渡す）
    [法人個人] 法人か個人か分からない（--法人・--個人 で渡す）
警告（作る）: [重複?] 同じ日付・同じ行の仕訳が別の取引No にある（消すかはユーザーが決める）
    [標準に無い科目] MF の標準の科目に無い科目がある（科目区分が分からないので空にする。キャッシュフロー表では営業CF の「その他」）
"""
import csv
import sys
import unicodedata
from datetime import date, timedelta
from pathlib import Path

for _s in (sys.stdout, sys.stderr):  # Windows でも日本語が文字化けしないように
    _s.reconfigure(encoding="utf-8")

PLUGIN = Path(__file__).resolve().parent.parent  # プラグインのフォルダ
DATA = PLUGIN / "data"
CATEGORY_CSV = DATA / "科目区分.csv"  # 科目区分 → 区分（符号）・CF の行
STANDARD_CSV = DATA / "勘定科目_標準.csv"  # MF の標準の科目（法人・個人）→ 科目区分・CF の印の初期値

HEADER = ("取引No,取引日,借方勘定科目,借方補助科目,借方部門,借方取引先,借方税区分,借方インボイス,借方金額(円),借方税額,"
          "貸方勘定科目,貸方補助科目,貸方部門,貸方取引先,貸方税区分,貸方インボイス,貸方金額(円),貸方税額,"
          "摘要,仕訳メモ,タグ,MF仕訳タイプ,決算整理仕訳,作成日時,作成者,最終更新日時,最終更新者").split(",")
# MF仕訳タイプ: 開始仕訳だけ別に扱う（期首残高）。ほか（空・インポート・給与・家事按分・償却など）はふつうの仕訳。未実現もふつうの仕訳と同じに扱う
OPENING = "開始仕訳"
SIGN_PLUS_DEBIT = {"資産", "費用"}  # 増減額 = 借方 − 貸方。ほか（負債・純資産・収益）は 貸方 − 借方
# 縦持ちテーブルの列（作成者・最終更新者・作成日時は写さない。本物の書き出しでは人の名前が入るため）
LONG_COLS = ["取引No", "取引日", "会計月", "決算整理", "MF仕訳タイプ", "貸借", "勘定科目", "補助科目", "科目区分", "区分", "CFの印",
             "部門", "取引先", "税区分", "インボイス", "金額", "税額", "増減額", "摘要"]


def stop(tag, msg):
    print(f"[{tag}] {msg}")
    sys.exit(1)


def nfc(s):
    return unicodedata.normalize("NFC", (s or "").strip())


def read_data(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return [{k: nfc(v) for k, v in r.items()} for r in csv.DictReader(f)]


def categories():
    """科目区分 → {区分, CFの行, ...}"""
    return {r["科目区分"]: r for r in read_data(CATEGORY_CSV)}


def account_map(entity):
    """科目 → (科目区分, CF の印)。MF の標準の科目（entity の分）だけ。無い科目は呼ぶ側で「その他」にする"""
    m = {}
    for r in read_data(STANDARD_CSV):
        if r["法人個人"] in (entity, "共通"):
            m[r["勘定科目"]] = (r["科目区分"], r.get("CFの印", ""))
    return m


def read_journal(path):
    """仕訳帳CSV → 行（dict）のリスト。ヘッダが違えば止める"""
    raw = Path(path).read_bytes()
    try:
        text = raw.decode("cp932")
    except UnicodeDecodeError:
        stop("ヘッダ", f"{Path(path).name} は CP932（Shift_JIS）で読めません。MF の仕訳帳から書き出した CSV をそのまま渡してください")
    rows = list(csv.reader(text.splitlines()))
    if not rows or [nfc(c) for c in rows[0]] != HEADER:
        got = len(rows[0]) if rows else 0
        stop("ヘッダ", f"{Path(path).name} のヘッダが MF の仕訳帳CSV（27 列）と違います（{got} 列）。推測では読みません")
    return [dict(zip(HEADER, [nfc(c) for c in r])) for r in rows[1:] if any(c.strip() for c in r)]


def to_int(s):
    s = (s or "").replace(",", "")
    return int(s) if s not in ("", "-") else 0


def to_date(s):
    y, m, d = (int(x) for x in s.split("/"))
    return date(y, m, d)


def period(path, rows, start=None, end=None):
    """年度の期間: 引数 → 開始仕訳の日付（期首日）から 1 年 → 仕訳の日付の最初の月の初日〜最後の月の末日
    （ファイル名は使わない。ユーザーが名前を変えることがあるため）"""
    if start and end:
        return to_date(start), to_date(end)
    op = [r for r in rows if r["MF仕訳タイプ"] == OPENING]
    if op:
        s = to_date(op[0]["取引日"])
        e = date(s.year + 1, s.month, s.day) - timedelta(days=1)
        return s, e
    ds = [to_date(r["取引日"]) for r in rows if r["取引日"]]
    if ds:
        lo, hi = min(ds), max(ds)
        nxt = date(hi.year + (hi.month == 12), hi.month % 12 + 1, 1)
        return date(lo.year, lo.month, 1), nxt - timedelta(days=1)
    stop("期間", "年度の期間が開始仕訳・仕訳の日付から分かりません。年度の最初の日と最後の日を聞いて --start yyyy/mm/dd --end yyyy/mm/dd で渡してください")


def entity_of(rows, entity=None):
    """法人か個人か: 引数 → 個人だけの科目（事業主貸・事業主借・元入金）があれば個人、資本金・繰越利益剰余金があれば法人"""
    if entity:
        return entity
    accs = {r[s + "勘定科目"] for r in rows for s in ("借方", "貸方")}
    if accs & {"事業主貸", "事業主借", "元入金"}:
        return "個人"
    if accs & {"資本金", "繰越利益剰余金"}:
        return "法人"
    stop("法人個人", "法人か個人か、科目から分かりません。ユーザーに聞いて --法人 か --個人 を付けてください")


def month_of(d, adjusting, end):
    """会計月（yyyy/mm）。決算整理は年度の最後の月"""
    return f"{end:%Y/%m}" if adjusting else f"{d:%Y/%m}"


def build(root, path, entity=None, start=None, end=None):
    """縦持ちテーブルを作る。戻り値: (行のリスト, 情報 dict)。止める誤りは stop() する"""
    rows = read_journal(path)
    s, e = period(path, rows, start, end)
    ent = entity_of(rows, entity)
    amap = account_map(ent)
    cats = categories()

    # 取引No ごとの貸借
    sums = {}
    for r in rows:
        d, c = sums.setdefault(r["取引No"], [0, 0])
        sums[r["取引No"]] = [d + to_int(r["借方金額(円)"]), c + to_int(r["貸方金額(円)"])]
    bad = [no for no, (d, c) in sums.items() if d != c]
    if bad:
        stop("貸借", f"借方と貸方の合計が合わない取引No: {'・'.join(bad[:20])}")

    missing = set()
    out = []
    for r in rows:
        d = to_date(r["取引日"])
        adj = r["決算整理仕訳"] == "1"
        for side in ("借方", "貸方"):
            acc, sub = r[side + "勘定科目"], r[side + "補助科目"]
            amt, tax = to_int(r[side + "金額(円)"]), to_int(r[side + "税額"])
            if not acc and amt == 0:
                continue  # 空いている側（開始仕訳・複合仕訳）
            if acc in amap:
                cat, mark = amap[acc]
                kubun = cats[cat]["区分"]
                change = (1 if (kubun in SIGN_PLUS_DEBIT) == (side == "借方") else -1) * amt
            else:  # 標準に無い科目: 科目区分が分からないので空（増減の向きも分からないので増減額も空）
                missing.add(acc)
                cat = mark = kubun = change = ""
            out.append({
                "取引No": r["取引No"], "取引日": r["取引日"], "会計月": month_of(d, adj, e), "決算整理": "1" if adj else "",
                "MF仕訳タイプ": r["MF仕訳タイプ"], "貸借": side, "勘定科目": acc, "補助科目": sub, "科目区分": cat, "区分": kubun,
                "CFの印": mark, "部門": r[side + "部門"], "取引先": r[side + "取引先"], "税区分": r[side + "税区分"],
                "インボイス": r[side + "インボイス"], "金額": amt, "税額": tax, "増減額": change, "摘要": r["摘要"],
            })
    # 重複?（同じ日付・同じ行の仕訳が別の取引No）
    groups, dates = {}, {}
    for x in out:
        groups.setdefault(x["取引No"], []).append((x["貸借"], x["勘定科目"], x["補助科目"], x["金額"]))
        dates.setdefault(x["取引No"], x["取引日"])
    seen, dups = {}, []
    for no, lines in groups.items():
        key = (dates[no], tuple(sorted(lines)))
        if key in seen:
            dups.append(f"{seen[key]} と {no}（{key[0]}）")
        else:
            seen[key] = no

    outside = sorted({x["取引日"] for x in out if not (s <= to_date(x["取引日"]) <= e)})
    ds = [to_date(r["取引日"]) for r in rows if r["取引日"]]
    info = {"期間": (s, e), "仕訳の日付": (min(ds), max(ds)) if ds else (s, e), "法人個人": ent, "仕訳帳の行": len(rows), "縦持ちの行": len(out), "仕訳": len(sums),
            "借方合計": sum(x["金額"] for x in out if x["貸借"] == "借方"),
            "貸方合計": sum(x["金額"] for x in out if x["貸借"] == "貸方"),
            "未実現": len({x["取引No"] for x in out if x["MF仕訳タイプ"] == "未実現"}),
            "開始仕訳": len({x["取引No"] for x in out if x["MF仕訳タイプ"] == OPENING}),
            "決算整理": len({x["取引No"] for x in out if x["決算整理"]}),
            "重複?": dups, "期間外": outside, "標準に無い科目": sorted(missing)}
    return out, info


def write_long(root, path, out):
    dest = Path(root) / "claude" / "out" / f"{date.today():%Y%m%d}_縦持ち_{Path(path).stem}.csv"
    dest.parent.mkdir(parents=True, exist_ok=True)
    with dest.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, LONG_COLS)
        w.writeheader()
        w.writerows(out)
    return dest


def report(info, dest=None):
    s, e = info["期間"]
    print(f"年度: {s:%Y/%m/%d}〜{e:%Y/%m/%d}（{info['法人個人']}）")
    print(f"仕訳: {info['仕訳']} 件（開始仕訳 {info['開始仕訳']}・決算整理 {info['決算整理']}・未実現 {info['未実現']}）")
    print(f"行: 仕訳帳 {info['仕訳帳の行']} 行 → 縦持ち {info['縦持ちの行']} 行（空いている側を除く）")
    ok = "一致" if info["借方合計"] == info["貸方合計"] else "不一致"
    print(f"検算: 借方合計 {info['借方合計']:,} ・貸方合計 {info['貸方合計']:,}（{ok}）")
    if info["期間外"]:
        print(f"[期間外] 年度の外の日付: {'・'.join(info['期間外'][:10])}")
    for d in info["重複?"]:
        print(f"[重複?] 同じ日付・同じ行の仕訳: 取引No {d}")
    if info["標準に無い科目"]:
        print(f"[標準に無い科目] {'・'.join(info['標準に無い科目'])}（科目区分が分からないため、キャッシュフロー表では営業CF の「その他」に入れる）")
    if dest:
        print(f"縦持ちテーブル: {dest}")


def list_csv(root):
    in_dir = Path(root) / "claude" / "in"
    files = sorted(in_dir.glob("*.csv")) if in_dir.exists() else []
    if not files:
        stop("ファイルなし", f"{in_dir} に CSV がありません")
    for p in files:
        try:
            head = next(csv.reader(p.read_bytes().decode("cp932").splitlines()), [])
            ok = [nfc(c) for c in head] == HEADER
        except UnicodeDecodeError:
            ok = False
        print(f"{p.name}\t{'仕訳帳CSV' if ok else 'ヘッダが違う'}")


def main():
    opts = {"--list", "--法人", "--個人"}
    argv = sys.argv[1:]
    kv = {}
    for k in ("--start", "--end"):
        if k in argv:
            i = argv.index(k)
            kv[k] = argv[i + 1]
            del argv[i:i + 2]
    args = [a for a in argv if a not in opts]
    root = Path(args[0] if args else ".").expanduser().resolve()
    if "--list" in argv:
        list_csv(root)
        return
    if len(args) < 2:
        stop("ファイルなし", "仕訳帳CSVのファイル名を渡してください（--list で一覧）")
    path = root / "claude" / "in" / args[1]
    if not path.exists():
        stop("ファイルなし", f"{path} がありません")
    entity = "法人" if "--法人" in argv else "個人" if "--個人" in argv else None
    out, info = build(root, path, entity, kv.get("--start"), kv.get("--end"))
    dest = write_long(root, path, out)
    report(info, dest)


if __name__ == "__main__":
    main()
