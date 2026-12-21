"""MF の仕訳帳CSV → 縦持ちテーブル（journal_long_table.py）→ 銀行の書式の資金繰り表（Excel）の実績の列に書き込む
（cloud-acct プラグインの cash-management-table スキルが使う）

業務フォルダ = 引数で渡したフォルダ（省略時は今のフォルダ）。

使い方:
    python3 cash_management_table.py {業務フォルダ} --list
        # claude/in/ の仕訳帳CSV・書式の xlsx と、claude/settings/ の資金繰り表の設定を表示する
    python3 cash_management_table.py {業務フォルダ} --settings {書式.xlsx}
        # claude/settings/ の資金繰り表の設定（資金繰り表(yyyymmdd更新).md と、0.8.46 より前の 資金繰り表_yyyymmdd.md）を全部、先頭の引用の1行と、その書式と項目・行が同じか（[同じ]・[違う]）を付けて表示する。1つも無ければ [設定なし]
    python3 cash_management_table.py {業務フォルダ} --draft {書式.xlsx} --銀行 {銀行名} [--シート {名前}]
        # 書式から項目と書き込む行を読み、対応表の素案を入れた設定ファイルを claude/settings/資金繰り表_{銀行名}({今日 yyyymmdd}更新).md に作る（銀行名はユーザーに聞いた名前。同じ名前があれば _2 を付ける）
    python3 cash_management_table.py {業務フォルダ} --items {設定.md}
        # 設定の項目（入出金・書き込む行）を表示する（チャットで「どの項目に入れるか」を聞くとき）
    python3 cash_management_table.py {業務フォルダ} --add-rule {設定.md} {項目} {勘定科目} [{補助科目}]
        # 設定の対応表の「（ほか全部）」の行の上に1行足す（ユーザーがチャットで「〇〇は△△に」と言ったとき）。足したら設定の名前の日付を今日に変える（銀行名はそのまま）
    python3 cash_management_table.py {業務フォルダ} --months {仕訳帳.csv} {書式.xlsx} --設定 {設定.md} [--法人|--個人] [--start … --end …]
        # 年度・仕訳がある月と、書式に値が入っている月の列を表示する（書き込む月を聞く前に使う）
    python3 cash_management_table.py {業務フォルダ} {仕訳帳.csv} {書式.xlsx} --設定 {設定.md} --月 {月}-{月} [--法人|--個人] [--start yyyy/mm/dd --end yyyy/mm/dd] [--期首 金額]
        # 選んだ月（例: 4-3 は 4月〜3月。7 は 7月だけ）を、書式の実績の列に書き、claude/out/{作った日時 yyyymmddHHMM}_{書式のファイル名}.xlsx に保存する（同じ名前があれば _2 を付け、上書きしない。claude/in/ の書式は変えない）
        # 選んだ月の列は、書式に入っている値を上書きする。選んだ月の外の列は書式のまま
        # 保存した Excel を読み直して検算する（通らなければ [検算] で止まる）
止まるとき（Excel を作らない・使わない）:
    journal_long_table.py の [ファイルなし] [ヘッダ] [貸借] [期間] [法人個人]
    [書式] 書式の xlsx から実績・予定の見出しの行が見つからない・資金繰り表のシートが決まらない（--シート で渡す）
    [設定なし] 資金繰り表の設定ファイルが1つも無い（--draft で作る）
    [銀行] --draft に --銀行 が無い
    [設定] 設定ファイルの書き方が読めない（行の番号・入出金・単位など）・設定の項目と行が書式と合わない
    [期首] 開始仕訳が無い（--期首 で年度の最初の日の現預金の合計を渡す）
    [月] 年度の月の数が、書式の月の列の数より多い・--月 が読めない・選んだ月に仕訳が無い月がある
    [振り分け] 対応表のどの行にも当たらない入出金がある（「（ほか全部）」の行が無いとき）
    [検算] 相手の行の合計が現預金の増減と合わない・保存した Excel の数字が合わない
    [openpyxl] openpyxl が入っていない
"""
import re
import sys
import unicodedata
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import journal_long_table as jlt  # noqa: E402

CASH = "現金及び預金"  # 科目区分
ALL = "（ほか全部）"
SEP = "、"
IN, OUT = "入金", "出金"
TABLE_COLS = ["項目", "入出金", "書き込む行", "分類", "勘定科目", "補助科目", "備考"]
FORM_KEYS = ["書式のファイル", "シート", "見出しの行", "月の行", "最初の月の列", "月の列の数", "単位", "売上高の行", "前月繰越金の行"]


def stop(tag, msg):
    jlt.stop(tag, msg)


def need_openpyxl():
    try:
        import openpyxl  # noqa: F401
    except ImportError:
        stop("openpyxl", "Excel を読み書きするライブラリ（openpyxl）がありません。python3 -m pip install openpyxl で入れてください")
    import openpyxl
    return openpyxl


def flat(s):
    """見出しの文字: 全角・半角をそろえ、空白を消す（見分けるときに使う）"""
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", str(s or "")))


def label_of(s):
    """書式の見出しのまま（空白だけ消す）"""
    return re.sub(r"\s+", "", unicodedata.normalize("NFC", str(s or "")))


def is_formula(v):
    return isinstance(v, str) and v.startswith("=")


def col_letter(n):
    from openpyxl.utils import get_column_letter
    return get_column_letter(n)


def col_index(s):
    from openpyxl.utils import column_index_from_string
    return column_index_from_string(s)


# ---- 書式の xlsx を読む（素案を作るときだけ。書き込むときは設定ファイルの行の番号を使う）----

def find_header(ws):
    """実績・予定の見出しの行と、月の列（左から）"""
    for row in ws.iter_rows():
        cols = [c.column for c in row if isinstance(c.value, str) and ("実績" in c.value or "予定" in c.value)]
        if len(cols) >= 2:
            return row[0].row, cols
    return None, []


def pick_sheet(wb, sheet=None):
    if sheet:
        names = [n for n in wb.sheetnames if n.strip() == sheet.strip()]
        if not names:
            stop("書式", f"シート「{sheet}」がありません。シート: {'、'.join(wb.sheetnames)}")
        return wb[names[0]]
    found = [ws for ws in wb.worksheets if find_header(ws)[0]]
    if len(found) > 1:
        named = [ws for ws in found if "資金繰" in ws.title]
        found = named if len(named) == 1 else found
    if len(found) != 1:
        stop("書式", "資金繰り表のシートが決まりません。どのシートかを聞いて --シート で渡してください。シート: " + "・".join(wb.sheetnames))
    return found[0]


def strip_mark(s):
    """見出しの後ろの (A)・(B) などを消す"""
    return re.sub(r"[(（][A-ZＡ-Ｚ][)）]$", "", s)


def read_form(path, sheet=None):
    """書式 → 設定の「書式」と、項目の行のリスト [{項目, 入出金, 行, 種類}]"""
    openpyxl = need_openpyxl()
    wb = openpyxl.load_workbook(path)
    ws = pick_sheet(wb, sheet)
    header, cols = find_header(ws)
    if not header:
        stop("書式", f"{Path(path).name} に【実績】【予定】の見出しの行がありません。資金繰り表の書式か確かめてください")
    first, last = cols[0], cols[-1]
    if cols != list(range(first, last + 1)):
        stop("書式", f"{Path(path).name} の実績・予定の見出しの列がとびとびです（{'・'.join(col_letter(c) for c in cols)}）")
    month_row = header + 1 if "月" in str(ws.cell(header + 1, first).number_format) or is_formula(ws.cell(header + 1, first + 1).value) else None
    items, direction, special = [], None, {}
    for r in range(header + 1, ws.max_row + 1):
        if r == month_row:
            continue
        left = [flat(ws.cell(r, c).value) for c in range(1, first) if isinstance(ws.cell(r, c).value, str) and flat(ws.cell(r, c).value)]
        if any("翌月繰越" in x for x in left):
            break
        for x in left:  # 収入・支出の区切り（「経常外収入」などの見出しも）
            if "支出" in x:
                direction = OUT
            elif "収入" in x:
                direction = IN
        if is_formula(ws.cell(r, first).value):
            continue  # 計・差引の行（数式）
        raw = [label_of(ws.cell(r, c).value) for c in range(1, first) if isinstance(ws.cell(r, c).value, str) and flat(ws.cell(r, c).value)]
        label = raw[-1] if raw else ""
        if not label:  # 見出しが表の外（右の写し）にしか無い行（例: 公庫の「その他」）
            right = [label_of(ws.cell(r, c).value) for c in range(last + 1, ws.max_column + 1)
                     if isinstance(ws.cell(r, c).value, str) and not is_formula(ws.cell(r, c).value) and flat(ws.cell(r, c).value) not in ("―", "－", "-")]
            label = right[0] if right else ""
        if not label:
            continue
        label = strip_mark(label)
        key = flat(label)
        if direction is None:  # 収入・支出の前の行
            if "前月繰越" in key:
                special["前月繰越金の行"] = r
            elif "前年" in key:
                pass  # 前年同月の売上高は空白のまま
            elif key.startswith("売上高") or key == "売上":
                special["売上高の行"] = r
            else:
                items.append({"項目": label, "入出金": "", "行": r})
            continue
        if key == "その他":
            label = ("収入" if direction == IN else "支出") + "その他"
        items.append({"項目": label, "入出金": direction, "行": r})
    form = {"書式のファイル": Path(path).name, "シート": ws.title, "見出しの行": header, "月の行": month_row or "",
            "最初の月の列": col_letter(first), "月の列の数": len(cols), "単位": "千円",
            "売上高の行": special.get("売上高の行", ""), "前月繰越金の行": special.get("前月繰越金の行", "")}
    return form, items


# ---- 対応表の素案（記事の対応表をもとにした、項目の名前からの当てはめ。ユーザーが直す）----

LOANS = "短期借入金、長期借入金、役員借入金"


def draft_rules(items):
    """項目 → 対応表の行（並び順つき）。当てはまらない項目は条件を空にして、備考で知らせる"""
    rules = []
    names = {i["項目"] for i in items}

    def add(order, item, cat="", acc="", sub="", note=""):
        rules.append((order, len(rules), {"項目": item["項目"], "入出金": item["入出金"], "書き込む行": str(item["行"]),
                                          "分類": cat, "勘定科目": acc, "補助科目": sub, "備考": note}))

    for it in items:
        n, d = flat(it["項目"]), it["入出金"]
        if not d:
            add(50, it, note="入出金と条件を書いてください")
        elif "借入" in n and "返済" in n:
            if "長期" in n:
                add(10, it, acc="長期借入金")
            elif "短期" in n:
                add(11, it, acc="短期借入金、役員借入金")
            else:
                add(10, it, acc=LOANS)
        elif "借入" in n and d == IN:
            if "公庫" in n:
                add(1, it, acc=LOANS, sub="公庫")
            else:
                add(2, it, acc=LOANS)
        elif "手形" in n:
            add(20, it, acc="受取手形" if d == IN else "支払手形")
        elif "売掛" in n:
            add(21, it, cat="売上債権")
        elif "買掛" in n:
            add(21, it, cat="仕入債務")
        elif "外注" in n:
            add(22, it, acc="外注費、外注加工費(製)")
        elif "人件費" in n or "給" in n:
            add(23, it, acc="役員報酬、給料賃金、給料手当、雑給、賞与、法定福利費")
            add(24, it, acc="未払金", sub="役員/、社員/、パート/、賞与", note="給与・賞与を未払金に計上して払うとき")
        elif "利息" in n:
            add(26, it, acc="支払利息" if d == OUT else "受取利息")
        elif "仕入" in n and d == OUT:
            add(30, it, cat="当期仕入高")
        elif "売上" in n and d == IN:
            add(30, it, cat="売上高")
        elif "経常外" in n:
            other = "支出その他" if d == OUT else "収入その他"
            if other in names:
                o = next(i for i in items if i["項目"] == other)
                add(39, o, acc="長期前払費用", note=f"{it['項目']}に入れないため")
            add(41, it, cat="有形固定資産、無形固定資産、投資その他の資産、繰延資産")
            add(42, it, acc="短期貸付金、長期貸付金")
        elif "経費" in n and d == OUT:
            add(60, it, acc="未払費用", note="カードの支払い")
            add(61, it, acc="未払金", sub="経費", note="立替経費の精算")
            add(62, it, cat="販売費及び一般管理費")
        elif "その他" in n:
            add(99, it, acc=ALL, note="ほかの行に当たらない入出金すべて")
        else:
            add(50, it, note="条件を書いてください")
    rules.sort(key=lambda x: (x[0], x[1]))
    return [r for _, _, r in rules]


def settings_dir(root):
    return Path(root) / "claude" / "settings"


# 資金繰り表_{銀行名}(yyyymmdd更新).md（0.8.46 より前は 資金繰り表_yyyymmdd.md）。yyyymmdd は Claude が書き換えた日
SETTINGS_RE = re.compile(r"資金繰り表(?:_(?P<bank>[^()/\\]+?))?\(\d{8}更新\)(?:_\d+)?\.md|資金繰り表_\d{8}(?:_\d+)?\.md")
BAD_NAME = str.maketrans({"/": "／", "\\": "＼", ":": "：", "*": "＊", "?": "？", '"': "”", "<": "＜", ">": "＞", "|": "｜", "(": "（", ")": "）"})


def bank_of(path):
    """設定ファイルの名前の銀行名（無ければ空）"""
    m = SETTINGS_RE.fullmatch(jlt.nfc(Path(path).name))
    return (m.group("bank") or "") if m else ""


def new_settings_name(d, bank, keep=None):
    """Claude が書き換えた日の名前 資金繰り表_{銀行名}(yyyymmdd更新).md（同じ名前のほかのファイルがあれば _2 … を付ける。keep はそのファイル自身）"""
    stamp = f"{date.today():%Y%m%d}"
    head = f"資金繰り表_{bank}" if bank else "資金繰り表"
    dest, n = d / f"{head}({stamp}更新).md", 2
    while dest.exists() and (keep is None or dest.resolve() != Path(keep).resolve()):
        dest, n = d / f"{head}({stamp}更新)_{n}.md", n + 1
    return dest


def write_settings(root, form, rules, bank):
    d = settings_dir(root)
    d.mkdir(parents=True, exist_ok=True)
    dest = new_settings_name(d, bank)
    lines = [
        "# 資金繰り表の設定", "",
        f"> {bank} に出す書式「{form['書式のファイル']}」から {date.today():%Y/%m/%d} に Claude が作成", "",
        "cash-management-table（資金繰り表）が読む設定。違う所を直して保存する。上の引用の1行は、設定を選ぶ画面の説明に出る（書き換えてよい）", "",
        "## 書式", "",
        "> 書式の xlsx のどこに書くか。行は書式の行の番号、列は Excel の列の文字。単位は「円」か「千円」（千円は四捨五入）", "",
    ]
    lines += [f"- {k}: {form[k]}" for k in FORM_KEYS]
    lines += [
        "", "## 対応表", "",
        "> 現預金が動いた仕訳の相手の行を、上の行から順に見て、最初に当たった行の項目に入れる（並び順が大事）",
        ">",
        "> - 入出金: 「入金」の行は入金だけ、「出金」の行は出金だけに当たる",
        "> - 分類（MF の科目区分。例: 売上債権）・勘定科目・補助科目（この語を含めば当たる）に書いた条件が、全部合えば当たる。いくつか書くときは「、」で区切る（どれかに合えばよい）",
        f"> - 勘定科目に「{ALL}」と書いた行は、ほかの行に当たらなかった入出金すべてが当たる。条件が全部空の行は何にも当たらない",
        "> - 同じ項目の行は何行あってもよい。備考はメモ（スクリプトは読まない）",
        "> - 項目・書き込む行は書式から読んだもの。作るたびに書式の同じ行の項目と比べ、違えば止まる（別の書式・版の違う書式に書かないため）",
        "",
        "| " + " | ".join(TABLE_COLS) + " |",
        "| " + " | ".join("--" for _ in TABLE_COLS) + " |",
    ]
    lines += ["| " + " | ".join(r[c] for c in TABLE_COLS) + " |" for r in rules]
    dest.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return dest


def read_settings(path):
    text = Path(path).read_text(encoding="utf-8")
    form = {}
    for k in FORM_KEYS:
        m = re.search(rf"^- {k}: ?(.*)$", text, re.M)
        if not m:
            stop("設定", f"{Path(path).name} の「## 書式」に「- {k}:」の行がありません")
        form[k] = jlt.nfc(m.group(1))
    try:
        for k in ("見出しの行", "月の列の数"):
            form[k] = int(form[k])
        for k in ("月の行", "売上高の行", "前月繰越金の行"):
            form[k] = int(form[k]) if form[k] else None
        form["最初の月の列"] = col_index(form["最初の月の列"].upper())
    except ValueError as e:
        stop("設定", f"{Path(path).name} の「## 書式」の行の番号・列が読めません（{e}）")
    if form["単位"] not in ("円", "千円"):
        stop("設定", f"{Path(path).name} の単位は「円」か「千円」にしてください（今: {form['単位']}）")
    rules, header = [], None
    for line in text.splitlines():
        if not line.startswith("|"):
            continue
        cells = [jlt.nfc(c) for c in line.strip().strip("|").split("|")]
        if header is None:
            if cells[:3] == TABLE_COLS[:3]:
                header = cells
            continue
        if all(set(c) <= {"-", ":"} for c in cells):
            continue
        r = dict(zip(header, cells + [""] * (len(header) - len(cells))))
        if r["入出金"] not in (IN, OUT):
            stop("設定", f"{Path(path).name} の対応表の「{r['項目']}」の入出金を「入金」か「出金」にしてください（今: {r['入出金'] or '空'}）")
        if not r["書き込む行"].isdigit():
            stop("設定", f"{Path(path).name} の対応表の「{r['項目']}」の書き込む行が数字ではありません（今: {r['書き込む行'] or '空'}）")
        r["行"] = int(r["書き込む行"])
        for k in ("分類", "勘定科目", "補助科目"):
            r[k + "_set"] = [x.strip() for x in r[k].split(SEP) if x.strip()]
        rules.append(r)
    if header is None:
        stop("設定", f"{Path(path).name} に対応表（| 項目 | 入出金 | 書き込む行 | … の表）がありません")
    rows = {}
    for r in rules:
        if rows.setdefault(r["行"], r["項目"]) != r["項目"]:
            stop("設定", f"{Path(path).name} の対応表で、{r['行']} 行目に「{rows[r['行']]}」と「{r['項目']}」の2つの項目があります")
    return form, rules


def settings_files(root):
    return sorted(f for f in settings_dir(root).glob("資金繰り表*.md") if SETTINGS_RE.fullmatch(jlt.nfc(f.name)))


def quote_line(path):
    """設定ファイルの先頭の引用の1行（作成日・書式のファイル名。設定を選ぶ画面の説明に出す）"""
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if line.startswith(">"):
            return line.lstrip(">").strip()
    return ""


def quiet(fn, *a):
    """stop() で止まる関数を、止めずに呼ぶ。戻り値: (結果, 止まったときの表示)"""
    import contextlib
    import io
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            return fn(*a), None
    except SystemExit:
        return None, buf.getvalue().strip() or "読めません"


def compare(form_path, form, rules):
    """設定の書式の行・項目が、書式の xlsx と同じか。戻り値: 違いのリスト（空なら同じ）"""
    res, err = quiet(read_form, form_path, form["シート"])
    if err:
        return [err]
    got, items = res
    diffs = []
    for k in ("見出しの行", "月の行", "最初の月の列", "月の列の数", "売上高の行", "前月繰越金の行"):
        a = got[k] if got[k] != "" else None
        if k == "最初の月の列":
            a = col_index(a)
        if a != form[k]:
            show = (lambda v: col_letter(v) if v else "空") if k == "最初の月の列" else (lambda v: v if v is not None else "空")
            diffs.append(f"{k}: 書式 {show(a)}・設定 {show(form[k])}")
    by_row = {i["行"]: i["項目"] for i in items}
    named = {}
    for r in rules:
        named.setdefault(r["行"], r["項目"])
    for row, name in sorted(named.items()):
        if row not in by_row:
            diffs.append(f"{row} 行: 書式では項目の行ではない（設定「{name}」）")
        elif flat(by_row[row]) != flat(name):
            diffs.append(f"{row} 行: 書式「{by_row[row]}」・設定「{name}」")
    return diffs


def fy_months_active(lines, info):
    s, e = info["期間"]
    months = months_of(s, e)
    active = sorted({x["会計月"] for x in lines if x["MF仕訳タイプ"] != jlt.OPENING and x["会計月"] in months},
                    key=months.index)
    return months, active


def ym(m):
    """2025/04 → 2025.4月"""
    return f"{m[:4]}.{int(m[5:])}月"


def ym_range(a, b):
    """2025/04・2026/03 → 2025.4月〜2026.3月（同じ年なら 2025.4月〜9月）"""
    if a == b:
        return ym(a)
    return f"{ym(a)}〜{int(b[5:])}月" if a[:4] == b[:4] else f"{ym(a)}〜{ym(b)}"


def pick_months(spec, months, active):
    """--月 4-3（4月〜3月）・7（7月だけ）・2025.12-2026.1 → 年度の中の月のリスト"""
    t = jlt.nfc(spec).translate(str.maketrans("０１２３４５６７８９－．／", "0123456789-./"))
    m = re.fullmatch(r"(?:(\d{4})[./年])?(\d{1,2})月?(?:[-〜~](?:(\d{4})[./年])?(\d{1,2})月?)?", t)
    if not m:
        stop("月", f"--月 は「4-3」（4月〜3月）・「7」（7月だけ）・「2025.12-2026.1」の形で渡してください（今: {spec}）")

    def find(y, mm):
        hits = [i for i, x in enumerate(months) if int(x[5:]) == int(mm) and (y is None or x[:4] == y)]
        if not hits:
            stop("月", f"--月 の月が年度（{ym_range(months[0], months[-1])}）にありません（今: {spec}）")
        return hits[0]

    ia = find(m.group(1), m.group(2))
    ib = find(m.group(3) or (m.group(1) if m.group(4) is None else None), m.group(4) or m.group(2))
    if ia > ib:
        stop("月", f"--月 の始めの月が終わりの月より後です（年度は {ym(months[0])}から。今: {spec}）")
    rng = months[ia:ib + 1]
    missing = [x for x in rng if x not in active]
    if missing:
        stop("月", f"選んだ月のうち、仕訳が無い月があります: {'・'.join(ym(x) for x in missing)}（仕訳がある月: {'・'.join(ym(x) for x in active)}）")
    return rng


def filled_columns(form_path, form, rules, months):
    """書式に値が入っている月の列（項目・売上高・前月繰越金の行。数式は除く）"""
    openpyxl = need_openpyxl()
    ws = pick_sheet(openpyxl.load_workbook(form_path), form["シート"])
    rows = {r["行"] for r in rules} | {x for x in (form["売上高の行"],) if x}
    out = []
    for i, m in enumerate(months):
        c = form["最初の月の列"] + i
        rs = rows | ({form["前月繰越金の行"]} if i == 0 and form["前月繰越金の行"] else set())
        if any(ws.cell(r, c).value not in (None, "") and not is_formula(ws.cell(r, c).value) for r in rs):
            out.append(f"{col_letter(c)}列（{ym(m)}）")
    return out


# ---- 集計 ----

def match(rule, line, d):
    if rule["入出金"] != d:
        return False
    conds = [rule["分類_set"], rule["勘定科目_set"], rule["補助科目_set"]]
    if not any(conds):
        return False
    if ALL in rule["勘定科目_set"]:
        return True
    if rule["分類_set"] and line["科目区分"] not in rule["分類_set"]:
        return False
    if rule["勘定科目_set"] and line["勘定科目"] not in rule["勘定科目_set"]:
        return False
    if rule["補助科目_set"] and not any(w in line["補助科目"] for w in rule["補助科目_set"]):
        return False
    return True


def months_of(start, end):
    out, y, m = [], start.year, start.month
    while (y, m) <= (end.year, end.month):
        out.append(f"{y:04d}/{m:02d}")
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def aggregate(lines, info, rules, opening_arg=None):
    s, e = info["期間"]
    months = months_of(s, e)
    item_rows = {}  # 書き込む行 → 項目
    for r in rules:
        item_rows.setdefault(r["行"], r["項目"])
    amounts = {row: {m: 0 for m in months} for row in item_rows}  # 行 → 月 → 円（入金・出金とも＋）
    detail = {}  # 行 → (科目, 補助, 入出金) → 円
    sales = {m: 0 for m in months}
    cash_net = {m: 0 for m in months}
    opening, unmatched, bad = 0, [], []
    active = set()

    by_no = {}
    for x in lines:
        by_no.setdefault(x["取引No"], []).append(x)
    for no, group in by_no.items():
        if group[0]["MF仕訳タイプ"] == jlt.OPENING:
            opening += sum(x["金額"] if x["貸借"] == "借方" else -x["金額"] for x in group if x["科目区分"] == CASH)
            continue
        month = group[0]["会計月"]
        if month not in sales:
            continue  # 年度の外（journal_long_table が [期間外] で知らせる）
        active.add(month)
        for x in group:
            if x["科目区分"] == "売上高":
                sales[month] += x["金額"] if x["貸借"] == "貸方" else -x["金額"]
        cash = [x for x in group if x["科目区分"] == CASH]
        if not cash:
            continue
        net = sum(x["金額"] if x["貸借"] == "借方" else -x["金額"] for x in cash)
        cash_net[month] += net
        total = 0
        for x in group:
            if x["科目区分"] == CASH:
                continue
            d = IN if x["貸借"] == "貸方" else OUT
            rule = next((r for r in rules if match(r, x, d)), None)
            if rule is None:
                unmatched.append((x["勘定科目"], x["補助科目"], d, x["金額"], no))
                continue
            amounts[rule["行"]][month] += x["金額"]
            key = (x["勘定科目"], x["補助科目"], d)
            detail.setdefault(rule["行"], {}).setdefault(key, 0)
            detail[rule["行"]][key] += x["金額"]
            total += x["金額"] if d == IN else -x["金額"]
        if total != net:
            bad.append(no)
    if unmatched:
        rows = "\n".join(f"  {a}{'／' + b if b else ''}（{d}）{v:,} 円 取引No {no}" for a, b, d, v, no in unmatched[:30])
        stop("振り分け", f"対応表のどの行にも当たらない入出金が {len(unmatched)} 件あります（設定ファイルに行を足してください）:\n{rows}")
    if bad:
        stop("検算", f"相手の行の合計が、現預金の増減と合わない取引No: {'・'.join(bad[:20])}")
    if not info["開始仕訳"]:
        if opening_arg is None:
            stop("期首", "開始仕訳がありません（最初の年度など）。年度の最初の日の現預金の合計を聞いて --期首 金額 で渡してください")
        opening = opening_arg
    # 月末の現預金の残高（対応表を通さず、縦持ちの現預金の行だけから別に足す）
    balance, run = {}, opening
    for m in months:
        run += cash_net[m]
        balance[m] = run
    return {"months": months, "active": [m for m in months if m in active], "amounts": amounts, "detail": detail,
            "item_rows": item_rows, "sales": sales, "cash_net": cash_net, "opening": opening, "balance": balance}


def to_unit(v, unit):
    if unit == "円":
        return v
    return int((Decimal(v) / 1000).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


# ---- 書き込み・検算 ----

def write_form(root, csv_path, form_path, form, rules, agg):
    openpyxl = need_openpyxl()
    wb = openpyxl.load_workbook(form_path)
    ws = pick_sheet(wb, form["シート"])
    n = form["月の列の数"]
    if len(agg["months"]) > n:
        stop("月", f"年度の月の数（{len(agg['months'])}）が、書式の月の列の数（{n}）より多いです")
    first = form["最初の月の列"]
    unit = form["単位"]
    col = {m: first + i for i, m in enumerate(agg["months"])}
    written = {}  # (行, 列) → 値

    def put(r, c, v):
        cell = ws.cell(r, c)
        if is_formula(cell.value):
            return  # 数式のセル（計・前月繰越金の2か月目から）は書かない
        cell.value = v
        written[(r, c)] = v

    month_row_changed = None
    if form["月の行"] and ws.cell(form["月の行"], first).value != int(agg["months"][0][5:]):
        month_row_changed = ws.cell(form["月の行"], first).value
        put(form["月の行"], first, int(agg["months"][0][5:]))
    for m in agg["active"]:
        c = col[m]
        ws.cell(form["見出しの行"], c).value = f"【実績】{int(m[5:])}月"
        for row in agg["item_rows"]:
            put(row, c, to_unit(agg["amounts"][row][m], unit))
        if form["売上高の行"]:
            put(form["売上高の行"], c, to_unit(agg["sales"][m], unit))
    if form["前月繰越金の行"] and agg["active"] and agg["active"][0] == agg["months"][0]:
        put(form["前月繰越金の行"], first, to_unit(agg["opening"], unit))
    wb.calculation.fullCalcOnLoad = True  # 開いたときに計・差引の数式を計算し直す
    from datetime import datetime
    out_dir = Path(root) / "claude" / "out"
    stamp = f"{datetime.now():%Y%m%d%H%M}_{Path(form_path).stem}"
    dest, n = out_dir / f"{stamp}.xlsx", 2
    while dest.exists():  # 前に作った資金繰り表は上書きしない
        dest, n = out_dir / f"{stamp}_{n}.xlsx", n + 1
    dest.parent.mkdir(parents=True, exist_ok=True)
    wb.save(dest)
    return dest, col, month_row_changed


def verify(dest, form_path, form, rules, agg, col):
    """保存した Excel を読み直して検算する。合わなければ止める（Excel は使わない）"""
    openpyxl = need_openpyxl()
    out_ws = pick_sheet(openpyxl.load_workbook(dest), form["シート"])
    src_ws = pick_sheet(openpyxl.load_workbook(form_path), form["シート"])
    unit = form["単位"]
    errs, msgs = [], []

    def val(r, c):
        v = out_ws.cell(r, c).value
        return 0 if v in (None, "") else v

    # 1. 書式の数式を1つも消していない
    for row in src_ws.iter_rows():
        for c in row:
            if is_formula(c.value) and out_ws.cell(c.row, c.column).value != c.value:
                errs.append(f"書式の数式が変わった: {c.coordinate}")
    def num(r, c):
        v = out_ws.cell(r, c).value
        return v if isinstance(v, (int, float)) else 0

    dirs = {r["行"]: r["入出金"] for r in rules}
    nrows = len(dirs)
    tol_one = 0 if unit == "円" else (nrows + 1) // 2
    run = base_excel = base_book = None
    warns = []
    if form["前月繰越金の行"] and agg["active"]:
        start = agg["months"].index(agg["active"][0])
        base_book = to_unit(agg["opening"] if start == 0 else agg["balance"][agg["months"][start - 1]], unit)
        if start == 0:
            base_excel = val(form["前月繰越金の行"], form["最初の月の列"])
            if base_excel != base_book:
                errs.append(f"前月繰越金: Excel {base_excel:,} ・開始仕訳の現預金 {base_book:,}")
        else:
            # 選んだ最初の月の前月繰越金は、書式の数式（前の列の翌月繰越金）。前の列（書式のまま）の値から計算する
            base_excel = num(form["前月繰越金の行"], form["最初の月の列"]) + sum(
                num(r, col[x]) * (1 if dirs[r] == IN else -1) for x in agg["months"][:start] for r in dirs)
            if abs(base_excel - base_book) > tol_one * start + 1:
                warns.append(f"[繰越] {int(agg['active'][0][5:])}月の前月繰越金（書式の前の列の値から計算）{base_excel:,} と、"
                             f"仕訳帳の{int(agg['months'][start - 1][5:])}月末の現預金の残高 {base_book:,} が違います（{unit}。前の列は書式のまま）")
        run = base_excel
    written = 0
    for i, m in enumerate(agg["months"]):
        c = col[m]
        if m not in agg["active"]:
            continue
        # 2. 項目ごとの値＝その月の集計（円を単位にしたもの）
        for r in dirs:
            if val(r, c) != to_unit(agg["amounts"][r][m], unit):
                errs.append(f"{m}: {agg['item_rows'][r]}（{r} 行）Excel {val(r, c):,} ・集計 {to_unit(agg['amounts'][r][m], unit):,}")
        # 2. 項目の合計（円）＝現預金の増減（円）
        yen = sum(agg["amounts"][r][m] * (1 if dirs[r] == IN else -1) for r in dirs)
        if yen != agg["cash_net"][m]:
            errs.append(f"{m}: 項目の合計 {yen:,} 円・現預金の増減 {agg['cash_net'][m]:,} 円")
        # 3. Excel に書いた値の収入−支出＝現預金の増減（千円は四捨五入のずれを許す）
        got = sum(val(r, c) * (1 if dirs[r] == IN else -1) for r in dirs)
        want = to_unit(agg["cash_net"][m], unit)
        if abs(got - want) > tol_one:
            errs.append(f"{m}: Excel の収入−支出 {got:,} ・現預金の増減 {want:,}（{unit}）")
        # 4. 前月繰越金＋収入−支出＝月末の現預金の残高（縦持ちの現預金の行から別に足したもの）
        if run is not None:
            written += 1
            run += got
            # 前月繰越金＋増減＝月末の残高（前の列が書式のままのときは、選んだ最初の月の前月繰越金からの増減で比べる）
            want_bal = base_excel + to_unit(agg["balance"][m], unit) - base_book
            tol_bal = 0 if unit == "円" else (nrows * written + 1) // 2 + 1
            if abs(run - want_bal) > tol_bal:
                errs.append(f"{m}: 翌月繰越金 {run:,} ・前月繰越金＋月末までの現預金の増減 {want_bal:,}（{unit}）")
            msgs.append((m, got, run, to_unit(agg["balance"][m], unit)))
        # 5. 見出し・売上高
        if out_ws.cell(form["見出しの行"], c).value != f"【実績】{int(m[5:])}月":
            errs.append(f"{m}: 見出しが【実績】{int(m[5:])}月 になっていない")
        if form["売上高の行"] and val(form["売上高の行"], c) != to_unit(agg["sales"][m], unit):
            errs.append(f"{m}: 売上高 Excel {val(form['売上高の行'], c):,} ・仕訳帳 {to_unit(agg['sales'][m], unit):,}")
    # 6. 選んだ月の外の列は書式のまま
    for m in agg["months"]:
        if m in agg["active"]:
            continue
        keep = [x for x in (form["売上高の行"], form["見出しの行"]) if x]
        if m == agg["months"][0] and form["前月繰越金の行"]:
            keep.append(form["前月繰越金の行"])
        for r in list(dirs) + keep:
            if out_ws.cell(r, col[m]).value != src_ws.cell(r, col[m]).value:
                errs.append(f"{m}: 選んだ月の外の列が書式と変わった（{r} 行）")
    if errs:
        stop("検算", "保存した Excel の数字が合いません。この Excel は使わないでください:\n  " + "\n  ".join(errs[:30]))
    return msgs, warns


def report(dest, form_path, form, settings, agg, msgs, warns, month_row_changed):
    unit = form["単位"]
    act = agg["active"]
    print(f"書式: {form_path.name}（設定: {settings.name}・単位: {unit}）")
    print(f"書いた月: {ym_range(act[0], act[-1])}（{len(act)} か月。選んだ月の外の列は書式のまま）")
    if form["前月繰越金の行"] and act and act[0] == agg["months"][0]:
        print(f"前月繰越金: 期首の前月繰越金（{col_letter(form['最初の月の列'])}{form['前月繰越金の行']} のセル）には、現金及び預金の期首の残高 {to_unit(agg['opening'], unit):,}（{unit}）を入力しています")
    if month_row_changed is not None:
        print(f"[月の行] 書式の {col_letter(form['最初の月の列'])}{form['月の行']}（最初の月）を {month_row_changed} から {int(agg['months'][0][5:])} に書き換えた（年度の最初の月に合わせるため）")
    print(f"検算: 項目ごとの値＝集計・項目の合計（円）＝現預金の増減（円）・Excel の収入−支出＝現預金の増減・前月繰越金＋増減＝月末の現預金の残高（{len(act)} か月とも一致。"
          + ("千円の四捨五入のずれの分は許す" if unit == "千円" else "円で一致") + "）")
    if msgs:
        m, _, run, bal = msgs[-1]
        diff = ""
        if run != bal:
            diff = f"。差 {run - bal:,} は" + ("、下の [繰越] の前月繰越金の違いと" if warns else "") + "千円の四捨五入のずれ"
        print(f"検算: {int(m[5:])}月末の現預金の残高 Excel {run:,} ・仕訳帳 {bal:,}（{unit}{diff}）")
    for w in warns:
        print(w)
    others = [r for r, name in agg["item_rows"].items() if "その他" in name]
    for r in others:
        d = agg["detail"].get(r, {})
        if not d:
            continue
        print(f"[その他] {agg['item_rows'][r]}（{r} 行）に入った科目（年度の合計・円）:")
        for (a, b, io), v in sorted(d.items(), key=lambda kv: -kv[1]):
            print(f"  {a}{'／' + b if b else ''}（{io}）{v:,}")
    print(f"資金繰り表: {dest}")


def report_info(info):
    """journal_long_table の表示のうち、資金繰り表に要るもの（標準に無い科目の説明は資金繰り表向き）"""
    st, en = info["期間"]
    print(f"年度: {st:%Y/%m/%d}〜{en:%Y/%m/%d}（{info['法人個人']}）")
    print(f"仕訳: {info['仕訳']} 件（開始仕訳 {info['開始仕訳']}・決算整理 {info['決算整理']}・未実現 {info['未実現']}）")
    ok = "一致" if info["借方合計"] == info["貸方合計"] else "不一致"
    print(f"検算: 借方合計 {info['借方合計']:,} ・貸方合計 {info['貸方合計']:,}（{ok}）")
    if info["期間外"]:
        print(f"[期間外] 年度の外の日付: {'・'.join(info['期間外'][:10])}")
    for d in info["重複?"]:
        print(f"[重複?] 同じ日付・同じ行の仕訳: 取引No {d}")
    if info["標準に無い科目"]:
        print(f"[標準に無い科目] {'、'.join(info['標準に無い科目'])}（科目区分が空なので、対応表の「分類」では当たらない。「勘定科目」で当てる）")


def check_names(rules, lines):
    """対応表の科目・分類のうち、仕訳帳にも MF の標準にも無い名前（書き間違いかもしれない）"""
    accs = set(jlt.account_map("法人")) | set(jlt.account_map("個人")) | {x["勘定科目"] for x in lines}
    cats = set(jlt.categories())
    odd = sorted({a for r in rules for a in r["勘定科目_set"] if a != ALL and a not in accs}
                 | {f"分類「{c}」" for r in rules for c in r["分類_set"] if c not in cats})
    if odd:
        print(f"[確認] 対応表にあって、仕訳帳にも MF の標準の科目にも無い名前: {'、'.join(odd)}（書き間違いでなければそのままでよい）")
    empty = [r["項目"] for r in rules if not (r["分類_set"] or r["勘定科目_set"] or r["補助科目_set"])]
    if empty:
        print(f"[確認] 条件が空で何にも当たらない行: {'、'.join(empty)}")


def list_files(root):
    in_dir = Path(root) / "claude" / "in"
    print("仕訳帳CSV:")
    try:
        jlt.list_csv(root)
    except SystemExit:
        pass
    xs = sorted(in_dir.glob("*.xlsx")) if in_dir.exists() else []
    print("書式の xlsx:")
    for p in xs:
        if not p.name.startswith("~$"):
            print(f"{p.name}")
    if not xs:
        print("[ファイルなし] claude/in/ に xlsx がありません")
    print("設定:")
    for p in settings_files(root):
        print(f"{p.name}\t{quote_line(p)}")


def load_settings(root, name, form_path):
    """--設定 の設定ファイルを読み、書式と項目・行が同じかを確かめる（違えば止める）"""
    if not name:
        stop("設定", "使う設定ファイルを --設定 で渡してください（--settings で一覧）")
    path = settings_dir(root) / name
    if not path.exists():
        stop("ファイルなし", f"{path} がありません")
    form, rules = read_settings(path)
    diffs = compare(form_path, form, rules)
    if diffs:
        stop("設定", f"{path.name} の項目・行が、書式「{form_path.name}」と合いません（別の書式・版の違う書式の設定かもしれません）:\n  " + "\n  ".join(diffs[:20]))
    return path, form, rules


def list_items(path):
    _, rules = read_settings(path)
    seen = {}
    for r in rules:
        seen.setdefault(r["項目"], r)
    for name, r in seen.items():
        print(f"項目: {name}\t{r['入出金']}\t{r['行']} 行")


def add_rule(path, item, account, sub=""):
    """対応表の「（ほか全部）」の最初の行の上に、項目・勘定科目（・補助科目）の行を1行足す"""
    _, rules = read_settings(path)
    hit = next((r for r in rules if flat(r["項目"]) == flat(item)), None)
    if hit is None:
        stop("設定", f"{Path(path).name} に項目「{item}」がありません（--items で一覧）")
    row = f"| {hit['項目']} | {hit['入出金']} | {hit['行']} |  | {jlt.nfc(account)} | {jlt.nfc(sub)} | チャットで指示（{date.today():%Y/%m/%d}） |"
    lines = Path(path).read_text(encoding="utf-8").split("\n")
    at = next((i for i, x in enumerate(lines) if x.startswith("|") and ALL in x), None)
    if at is None:
        at = max(i for i, x in enumerate(lines) if x.startswith("|")) + 1
    lines.insert(at, row)
    Path(path).write_text("\n".join(lines), encoding="utf-8")
    read_settings(path)  # 書いたあとも読めるか
    new = new_settings_name(Path(path).parent, bank_of(path), keep=path)
    if Path(path).resolve() != new.resolve():
        Path(path).rename(new)
        print(f"設定ファイルの名前を変えました: {Path(path).name} → {new.name}（このあとの --設定 には新しい名前を渡す）")
    print(f"足した行: {row}")
    print(f"（{hit['項目']} は {hit['入出金']} の項目。{'入金' if hit['入出金'] == IN else '出金'}の {account}{'／' + sub if sub else ''} だけが当たる）")


def main():
    argv = sys.argv[1:]
    kv = {}
    for k in ("--start", "--end", "--期首", "--シート", "--settings", "--draft", "--設定", "--月", "--items", "--銀行"):
        if k in argv:
            i = argv.index(k)
            kv[k] = argv[i + 1]
            del argv[i:i + 2]
    flags = {"--list", "--法人", "--個人", "--months"}
    args = [a for a in argv if a not in flags]
    root = Path(args[0] if args else ".").expanduser().resolve()
    in_dir = root / "claude" / "in"
    if "--list" in argv:
        list_files(root)
        return
    if "--items" in kv:
        list_items(settings_dir(root) / kv["--items"])
        return
    if "--add-rule" in argv:
        i = argv.index("--add-rule")
        rest = argv[i + 1:i + 5]
        if len(rest) < 3:
            stop("設定", "--add-rule {設定.md} {項目} {勘定科目} [{補助科目}] の形で渡してください")
        path = settings_dir(root) / rest[0]
        if not path.exists():
            stop("ファイルなし", f"{path} がありません")
        add_rule(path, rest[1], rest[2], rest[3] if len(rest) > 3 else "")
        return
    if "--settings" in kv:
        form_path = in_dir / kv["--settings"]
        if not form_path.exists():
            stop("ファイルなし", f"{form_path} がありません")
        files = settings_files(root)
        if not files:
            stop("設定なし", "資金繰り表の設定ファイルがありません（--draft で素案を作る）")
        for p in files:
            res, err = quiet(read_settings, p)
            diffs = [err] if err else compare(form_path, *res)
            mark = "[同じ]" if not diffs else f"[違う] {diffs[0]}" + (f" ほか {len(diffs) - 1} か所" if len(diffs) > 1 else "")
            print(f"設定: {p.name}\t{quote_line(p)}\t{mark}")
        return
    if "--draft" in kv:
        path = in_dir / kv["--draft"]
        if not path.exists():
            stop("ファイルなし", f"{path} がありません")
        bank = jlt.nfc(kv.get("--銀行", "")).translate(BAD_NAME).strip()
        if not bank:
            stop("銀行", "どの銀行に出す書式かを --銀行 {銀行名} で渡してください（ユーザーに聞いた名前。設定ファイルの名前に入る）")
        form, items = read_form(path, kv.get("--シート"))
        dest = write_settings(root, form, draft_rules(items), bank)
        print(f"項目: {len(items)} 行（{'、'.join(i['項目'] for i in items)}）")
        print(f"設定: {dest}")
        return
    if len(args) < 3:
        stop("ファイルなし", "仕訳帳CSVと書式の xlsx のファイル名を渡してください（--list で一覧）")
    csv_path, form_path = in_dir / args[1], in_dir / args[2]
    for p in (csv_path, form_path):
        if not p.exists():
            stop("ファイルなし", f"{p} がありません")
    settings, form, rules = load_settings(root, kv.get("--設定"), form_path)
    entity = "法人" if "--法人" in argv else "個人" if "--個人" in argv else None
    lines, info = jlt.build(root, csv_path, entity, kv.get("--start"), kv.get("--end"))
    months, active = fy_months_active(lines, info)
    if len(months) > form["月の列の数"]:
        stop("月", f"年度の月の数（{len(months)}）が、書式の月の列の数（{form['月の列の数']}）より多いです")
    if "--months" in argv:
        st, en = info["期間"]
        print(f"年度: {st:%Y/%m/%d}〜{en:%Y/%m/%d}（{info['法人個人']}）")
        if not active:
            stop("月", "年度の中に仕訳がある月がありません")
        i0, i1 = months.index(active[0]), months.index(active[-1])
        whole = months[i0:i1 + 1] == active  # 仕訳がある月がつながっているか
        print(f"仕訳がある月: {ym_range(active[0], active[-1]) if whole else '・'.join(ym(m) for m in active)}（{len(active)} か月）")
        # 月の質問の選択肢（名前\t説明\t--月 に渡す値）
        if whole and len(active) > 1:
            print(f"選択肢: {ym_range(active[0], active[-1])}（仕訳がある月すべて）\t{len(active)} か月を書き込む\t{int(active[0][5:])}-{int(active[-1][5:])}")
        print(f"選択肢: {ym(active[-1])}だけ\t最後の月の 1 か月だけを書き込む\t{int(active[-1][5:])}")
        filled = filled_columns(form_path, form, rules, months)
        print(f"書式に値が入っている月の列: {'・'.join(filled) if filled else 'なし'}")
        return
    if "--月" not in kv:
        stop("月", "書き込む月を --月 で渡してください（例: 4-3）")
    rng = pick_months(kv["--月"], months, active)
    opening_arg = None
    if "--期首" in kv:
        try:
            opening_arg = int(kv["--期首"].replace(",", ""))
        except ValueError:
            stop("期首", f"--期首 は金額（円）で渡してください（今: {kv['--期首']}）")
    agg = aggregate(lines, info, rules, opening_arg)
    agg["active"] = rng
    report_info(info)
    check_names(rules, lines)
    dest, col, month_row_changed = write_form(root, csv_path, form_path, form, rules, agg)
    msgs, warns = verify(dest, form_path, form, rules, agg, col)
    report(dest, form_path, form, settings, agg, msgs, warns, month_row_changed)


if __name__ == "__main__":
    main()
