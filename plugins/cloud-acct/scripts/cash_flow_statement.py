"""MF の仕訳帳CSV → 縦持ちテーブル（journal_long_table.py）→ 科目内訳付きキャッシュフロー表（Excel・グラフ付き）
（cloud-acct プラグインの cash-flow-statement スキルが使う）

業務フォルダ = 引数で渡したフォルダ（省略時は今のフォルダ）。

使い方:
    python3 cash_flow_statement.py {業務フォルダ} {ファイル名} [--法人|--個人] [--start yyyy/mm/dd --end yyyy/mm/dd] [--期首 科目=金額 …]
        # claude/in/{ファイル名} から claude/out/{作成日 yyyymmdd}_キャッシュフロー_{ファイル名}.xlsx を作る（同じ日なら上書き。古い日のものは残す）（縦持ちテーブルも claude/out/ に書く）
止まるとき: journal_long_table.py と同じ。ほかに
    [openpyxl] Excel を書くライブラリが無い
    [期首] 開始仕訳が無い（最初の年度など）。現預金の科目ごとの期首残高をユーザーに聞き、--期首 現金=100000 普通預金=2000000 のように渡す
    [検算] 相手の行と消費税の合計が、現預金の増減と合わない仕訳がある
    [検算] 保存した Excel を読み直して、月ごとの 営業＋投資＋財務＝増減額・期首残高＋増減額＝期末残高・入金額＋出金額＝増減額・
           区分の項目の合計＝区分の合計・科目（補助科目）の合計＝項目の行・合計の列＝月の列の合計・期末残高＝仕訳帳の現預金の残高、のどれかが合わない。または表に出ない項目がある

集計の決まり（mf-app のキャッシュフローのページと同じ）:
    直接法。現預金（科目区分「現金及び預金」）の動いた仕訳の相手の行を、按分せずそれぞれの金額で入金（貸方）・出金（借方）にする
    相手の行は「金額 − 税額」を科目の行に、税額と仮払・仮受消費税の行は「その他」の「消費税」の行に入れる
    現預金どうしの振替は入金額・出金額にだけ入れる。未実現の仕訳も含む（MF のキャッシュフローレポートと同じ）。決算整理の仕訳は年度の最後の月
    期首残高は開始仕訳の現預金（借方 − 貸方）。開始仕訳は入金・出金・相手の行に入れない
    CF の印は科目区分の決まりより優先する（cf_financing は入金なら負債の借入、出金なら負債の返済）
"""
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import journal_long_table as jlt  # noqa: E402

CASH = "現金及び預金"
TAX_ACCOUNTS = {"仮払消費税", "仮受消費税"}
TAX_ROW = "消費税"
MARK_ITEM = {"cf_fixed_assets": "固定資産購入売却", "cf_investing": "その他の投資", "cf_other_financing": "その他の財務"}
SECTIONS = [
    ("営業キャッシュフロー", ["現預金での売上", "売掛金等の回収", "現預金での仕入", "買掛金等の支払", "販管費等の支払", "その他"]),
    ("投資キャッシュフロー", ["固定資産購入売却", "その他の投資"]),
    ("財務キャッシュフロー", ["負債の借入", "負債の返済", "資本の調達", "事業主貸借", "その他の財務"]),
]


def months_of(start, end):
    out, y, m = [], start.year, start.month
    while (y, m) <= (end.year, end.month):
        out.append(f"{y:04d}/{m:02d}")
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def item_of(line, cats, entity, inflow):
    """相手の行の CF の項目"""
    mark = line["CFの印"]
    if mark == "cf_financing":
        return "負債の借入" if inflow else "負債の返済"
    if mark in MARK_ITEM and not (mark == "cf_other_financing" and entity == "個人"):
        return MARK_ITEM[mark]
    return cats.get(line["科目区分"], {}).get("CFの行") or "その他"  # 標準に無い科目（科目区分が空）は「その他」


def aggregate(lines, info, opening_arg=None):
    """縦持ちテーブル → 集計。戻り値 dict"""
    cats = jlt.categories()
    entity = info["法人個人"]
    s, e = info["期間"]
    months = months_of(s, e)
    opening = {}  # (科目, 補助) → 期首残高
    cash_in, cash_out = {}, {}  # (科目, 補助) → {月: 金額}
    items = {}  # 項目 → {(科目, 補助): {月: 金額}}
    bad = []

    def add(d, key, month, v):
        d.setdefault(key, {}).setdefault(month, 0)
        d[key][month] += v

    by_no = {}
    for x in lines:
        by_no.setdefault(x["取引No"], []).append(x)
    for no, group in by_no.items():
        kind = group[0]["MF仕訳タイプ"]
        cash = [x for x in group if x["科目区分"] == CASH]
        if kind == jlt.OPENING:
            for x in cash:
                key = (x["勘定科目"], x["補助科目"])
                opening[key] = opening.get(key, 0) + (x["金額"] if x["貸借"] == "借方" else -x["金額"])
            continue
        if not cash:
            continue
        month = group[0]["会計月"]
        net = 0
        for x in cash:
            key = (x["勘定科目"], x["補助科目"])
            if x["貸借"] == "借方":
                add(cash_in, key, month, x["金額"])
                net += x["金額"]
            else:
                add(cash_out, key, month, -x["金額"])
                net -= x["金額"]
        total = 0
        for x in group:
            if x["科目区分"] == CASH:
                continue
            inflow = x["貸借"] == "貸方"
            v = x["金額"] if inflow else -x["金額"]
            tax = x["税額"] if inflow else -x["税額"]
            if x["勘定科目"] in TAX_ACCOUNTS:
                add(items.setdefault("その他", {}), (TAX_ROW, ""), month, v)
            else:
                add(items.setdefault(item_of(x, cats, entity, inflow), {}), (x["勘定科目"], x["補助科目"]), month, v - tax)
                if tax:
                    add(items.setdefault("その他", {}), (TAX_ROW, ""), month, tax)
            total += v
        if total != net:
            bad.append(no)
    if bad:
        jlt.stop("検算", f"相手の行と消費税の合計が、現預金の増減と合わない取引No: {'・'.join(bad[:20])}")

    if not info["開始仕訳"]:
        if opening_arg is None:
            accs = sorted({(x["勘定科目"]) for x in lines if x["科目区分"] == CASH})
            jlt.stop("期首", "開始仕訳がありません（最初の年度など）。現預金の科目ごとの期首残高を聞いて --期首 科目=金額 で渡してください。現預金の科目: "
                     + "・".join(accs))
        opening = {(k, ""): v for k, v in opening_arg.items()}
    return {"months": months, "opening": opening, "in": cash_in, "out": cash_out, "items": items, "entity": entity, "period": (s, e)}


def section_items(entity):
    out = []
    for title, names in SECTIONS:
        names = [n for n in names if not (entity == "法人" and n == "事業主貸借") and not (entity == "個人" and n == "その他の財務")]
        out.append((title, names))
    return out


def label(name, entity):
    return "経費等の支払" if (entity == "個人" and name == "販管費等の支払") else name


def write_excel(agg, dest, dates, company=""):
    try:
        from openpyxl import Workbook
        from openpyxl.chart import BarChart, LineChart, Reference
        from openpyxl.chart.axis import ChartLines
        from openpyxl.chart.data_source import AxDataSource, StrRef
        from openpyxl.chart.label import DataLabelList
        from openpyxl.chart.layout import Layout, ManualLayout
        from openpyxl.chart.shapes import GraphicalProperties
        from openpyxl.drawing.spreadsheet_drawing import AnchorMarker, TwoCellAnchor
        from openpyxl.drawing.line import LineProperties
        from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
        from openpyxl.utils import get_column_letter
    except ImportError:
        jlt.stop("openpyxl", "Excel を書くライブラリ（openpyxl）が入っていません")

    months, entity = agg["months"], agg["entity"]
    n = len(months)
    wb = Workbook()
    ws = wb.active
    ws.title = "キャッシュフロー"
    ws.sheet_view.showGridLines = False
    NUM = '#,##0;-#,##0;'  # 0 は空白にする
    # 色は mf-app のキャッシュフローのページに合わせる（見出し・合計の行は薄いグレー、区分の名前は灰青の文字、科目の行は白）
    INK, SECTION_INK, GRAY, LINE = "222222", "64748B", "F1F5F9", "E2E8F0"
    total_font = Font(bold=True, color=INK)
    section_font = Font(bold=True, color=SECTION_INK)
    plain_font = Font(color=INK)
    gray = PatternFill("solid", fgColor=GRAY)
    thin = Side(style="thin", color=LINE)
    # 列: A 余白、B 区分、C 項目、D 科目、E 補助科目、F から月・合計・平均。字下げは空白でなく列で取る（B〜D は狭く、名前は右の列へはみ出して見える。ユーザーが直した Excel の幅）
    NAME, SUB, FIRST = 2, 5, 6
    LAST = FIRST + n + 1  # 平均の列

    s, e = agg["period"]
    ws.cell(1, NAME, "キャッシュフロー表").font = Font(bold=True, size=13, color=INK)
    ws.cell(2, NAME, f"期間: {s:%Y/%m}〜{e:%Y/%m}").font = plain_font
    # 右上の 1 行目に会社名、2 行目に仕訳帳CSVの最初と最後の取引日（例: 「仕訳データ: 2026-01-01_2026-12-31」。ファイル名は使わない。ユーザーが名前を変えることがあるため）（ユーザーが直した Excel の位置・大きさ）
    if company:
        co = ws.cell(1, LAST, company)
        co.font, co.alignment = Font(bold=True, size=11, color=INK), Alignment(horizontal="right", vertical="center")
    src = ws.cell(2, LAST, f"仕訳データ: {dates[0]:%Y-%m-%d}_{dates[1]:%Y-%m-%d}")
    src.font, src.alignment = Font(size=10, color=INK), Alignment(horizontal="right")
    ws.row_dimensions[1].height = 16
    HEAD = 21  # 3〜19 行目はグラフ
    heads = [f"{int(m[:4])}.{int(m[5:])}" for m in months] + ["合計", "平均"]
    ws.cell(HEAD, NAME, "科目")
    ws.merge_cells(start_row=HEAD, start_column=NAME, end_row=HEAD, end_column=SUB)
    for c, h in enumerate(heads, start=FIRST):
        ws.cell(HEAD, c, h).alignment = Alignment(horizontal="right")
    for c in range(NAME, LAST + 1):
        cell = ws.cell(HEAD, c)
        cell.font, cell.fill, cell.border = total_font, gray, Border(bottom=thin)
    r = HEAD + 1

    def put(name, values, level=0, font=plain_font, fill=None, dash=False, sub=False):
        """1 行書く。区分（level 0）は B、項目（1）は C、科目（2）は D、補助科目（sub=True）は E 列に書く（空白で字下げしない）"""
        nonlocal r
        ws.cell(r, SUB if sub else NAME + level, name)
        for i, m in enumerate(months if values is not None else []):
            ws.cell(r, FIRST + i, values.get(m, 0)).number_format = NUM
        if values is None:
            pass  # 区分の名前の行（数字なし）
        elif dash:
            ws.cell(r, FIRST + n, "—").alignment = Alignment(horizontal="right")
            ws.cell(r, FIRST + n + 1, "—").alignment = Alignment(horizontal="right")
        else:
            tot = sum(values.get(m, 0) for m in months)
            ws.cell(r, FIRST + n, tot).number_format = NUM
            ws.cell(r, FIRST + n + 1, round(tot / n) if n else 0).number_format = NUM
        for c in range(NAME, LAST + 1):
            cell = ws.cell(r, c)
            cell.border = Border(bottom=thin)
            cell.font = font
            if fill:
                cell.fill = fill
        r += 1

    def sum_months(dicts):
        out = {}
        for d in dicts:
            for m, v in d.items():
                out[m] = out.get(m, 0) + v
        return out

    def put_accounts(table, level):
        """科目の行（補助科目があれば、その下に E 列で補助科目の行）"""
        accs = {}
        for (acc, sub), vals in table.items():
            accs.setdefault(acc, {})[sub] = vals
        for acc in sorted(accs, key=lambda a: -abs(sum(sum(v.values()) for v in accs[a].values()))):
            subs = accs[acc]
            put(acc, sum_months(subs.values()), level)
            if any(subs) and not (len(subs) == 1 and "" in subs):
                for sub in sorted(subs):
                    put(sub or "補助科目なし", subs[sub], sub=True)

    # 現預金増減
    put("現預金増減", None, font=section_font)
    in_tot = sum_months(agg["in"].values())
    out_tot = sum_months(agg["out"].values())
    open_bal, close_bal, bal = {}, {}, sum(agg["opening"].values())
    for m in months:
        open_bal[m] = bal
        bal += in_tot.get(m, 0) + out_tot.get(m, 0)
        close_bal[m] = bal
    put("期首残高", open_bal, 1, font=total_font, fill=gray, dash=True)
    put_accounts(agg["in"], 2)
    put("入金額", in_tot, 1, font=total_font, fill=gray)
    put_accounts(agg["out"], 2)
    put("出金額", out_tot, 1, font=total_font, fill=gray)
    put("増減額", sum_months([in_tot, out_tot]), 1, font=total_font, fill=gray)
    put("期末残高", close_bal, 1, font=total_font, fill=gray, dash=True)

    # 営業・投資・財務
    for title_, names in section_items(entity):
        put(title_, None, font=section_font)
        totals = []
        for name in names:
            table = agg["items"].get(name, {})
            vals = sum_months(table.values())
            put(label(name, entity), vals, 1, font=total_font, fill=gray)
            put_accounts(table, 2)
            totals.append(vals)
        put(title_ + "合計", sum_months(totals), 1, font=total_font, fill=gray)
    table_end = r - 1

    for c in range(1, SUB):  # A〜C は 1、D は 1.67（10 ピクセル。Mac の Excel で開いて測った値。ユーザーの指示）
        ws.column_dimensions[get_column_letter(c)].width = 1.67 if c == SUB - 1 else 1
    ws.column_dimensions[get_column_letter(SUB)].width = 19.33
    for c in range(FIRST, LAST + 1):
        ws.column_dimensions[get_column_letter(c)].width = 13
    ws.freeze_panes = ws.cell(HEAD + 1, FIRST)

    # グラフのデータ: 表の下に置く（印刷の範囲の外）。出金は絶対値。数字の書式（k）がグラフのラベルにも出る
    K = '#,##0,"k"'
    r += 1
    ws.cell(r, NAME, "グラフのデータ（印刷しない）").font = Font(color=SECTION_INK)
    data = [("月", heads[:n], None), ("入金", [in_tot.get(m, 0) for m in months], K),
            ("出金", [abs(out_tot.get(m, 0)) for m in months], '"-"' + K), ("現預金の月末残高", [close_bal[m] for m in months], K)]
    data_row = {}
    for name, vals, fmt in data:
        r += 1
        ws.cell(r, SUB, name).font = Font(color=SECTION_INK)
        for i, v in enumerate(vals):
            cell = ws.cell(r, FIRST + i, v)
            cell.font = Font(color=SECTION_INK)
            if fmt:
                cell.number_format = fmt
            else:
                cell.alignment = Alignment(horizontal="right")
        data_row[name] = r

    # グラフ: 入金と出金（絶対値）の棒を月ごとに 2 本並べ、現預金の月末残高の線を重ねる（mf-app と同じ色。形はユーザーが直した Excel）
    def series_of(chart, name):
        chart.add_data(Reference(ws, min_col=SUB, max_col=FIRST + n - 1, min_row=data_row[name]), from_rows=True, titles_from_data=True)

    def labels(ser, pos):
        ser.dLbls = DataLabelList()
        ser.dLbls.showVal, ser.dLbls.position = True, pos
        ser.dLbls.spPr = GraphicalProperties(noFill=True, ln=LineProperties(noFill=True))
        for k in ("showSerName", "showCatName", "showLegendKey", "showPercent"):
            setattr(ser.dLbls, k, False)

    months_ref = f"'{ws.title}'!${get_column_letter(FIRST)}${data_row['月']}:${get_column_letter(FIRST + n - 1)}${data_row['月']}"
    bar = BarChart()
    bar.type, bar.grouping, bar.gapWidth, bar.overlap = "col", "clustered", 60, 0
    series_of(bar, "入金")
    series_of(bar, "出金")
    for ser, color in zip(bar.series, ("36A2EB", "FF6384")):
        ser.graphicalProperties.solidFill = color
        ser.graphicalProperties.line.solidFill = color
        ser.cat = AxDataSource(strRef=StrRef(f=months_ref))  # 月は文字なので文字として渡す（数字で渡すと横軸に出ない）
        labels(ser, "outEnd")
    bar.y_axis.numFmt = K
    bar.y_axis.majorGridlines = ChartLines(spPr=GraphicalProperties(ln=LineProperties(solidFill="F2F2F2")))
    line = LineChart()
    series_of(line, "現預金の月末残高")
    ls = line.series[0]
    ls.cat = AxDataSource(strRef=StrRef(f=months_ref))
    ls.graphicalProperties.line.solidFill = "9966FF"
    ls.graphicalProperties.line.width = 22000
    ls.marker.symbol, ls.marker.size = "circle", 5
    ls.marker.graphicalProperties = GraphicalProperties(solidFill="9966FF", ln=LineProperties(solidFill="9966FF"))
    ls.smooth = False
    labels(ls, "t")
    # 縦軸は左の 1 本だけ。線も棒と同じ目盛りで描く（mf-app のキャッシュフローのグラフと同じ）
    line.y_axis = bar.y_axis
    line.x_axis = bar.x_axis
    # openpyxl は軸を消す設定が初めから入っているので、横軸（月）・縦軸を出す
    bar.x_axis.delete = False
    bar.y_axis.delete = False
    bar += line
    bar.legend.position = "t"
    bar.legend.overlay = False  # 凡例をグラフに重ねない
    # 描く範囲を凡例の下から始める（自動の配置だと、上の点のラベルが凡例に重なるため）。値はユーザーが直した Excel（右に空きを残さない）
    bar.layout = Layout(manualLayout=ManualLayout(layoutTarget="inner", xMode="edge", yMode="edge", x=0.0454, y=0.1406, w=0.9454, h=0.7514))
    bar.graphical_properties = GraphicalProperties(ln=LineProperties(solidFill="F2F2F2"))  # 枠線は薄いグレー（ユーザーが直した Excel。白・背景1 の 5% 暗い色）
    bar.roundedCorners = False  # 角は丸くしない
    # 大きさは cm で決めず、セルに合わせる: E3 の右寄り（縦軸の数字を E 列に出す）から平均の列の右端・表の見出しの 1 行上まで（位置はユーザーが直した Excel。単位は EMU）
    ws.add_chart(bar, TwoCellAnchor(_from=AnchorMarker(col=SUB - 1, colOff=850900, row=2, rowOff=38100), to=AnchorMarker(col=LAST - 1, colOff=952500, row=HEAD - 2)))

    # 印刷: A4・横向き・横幅を 1 ページに収める（縦は何ページでも）。表の見出しの行を各ページにくり返す
    ws.print_area = f"B1:{get_column_letter(LAST)}{table_end}"
    ws.print_title_rows = f"{HEAD}:{HEAD}"
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.print_options.horizontalCentered = True
    ws.page_margins.left = ws.page_margins.right = 0.4
    ws.page_margins.top = ws.page_margins.bottom = 0.6

    dest.parent.mkdir(parents=True, exist_ok=True)
    wb.save(dest)


def verify_excel(dest, agg, lines):
    """保存した Excel を読み直して検算する。合わなければ [検算] で止まる。合えば報告の 1 行を返す"""
    from openpyxl import load_workbook
    months, entity = agg["months"], agg["entity"]
    n = len(months)
    NAME, SUB, FIRST, HEAD = 2, 5, 6, 21
    names = [x for _, ns in section_items(entity) for x in ns]
    extra = sorted(set(agg["items"]) - set(names))
    if extra:
        jlt.stop("検算", f"表に出ない項目があります: {'・'.join(extra)}")
    ws = load_workbook(dest).active
    rows, level1 = {}, []  # 名前 → 行の値（月ごと）。字下げ 1 段の行（区分の項目・合計）
    end = HEAD + 1
    def label_of(r):  # (列, 名前)。B 区分・C 項目・D 科目・E 補助科目
        for c in range(NAME, SUB + 1):
            if ws.cell(r, c).value not in (None, ""):
                return c, str(ws.cell(r, c).value)
        return None, ""
    while label_of(end)[0]:
        end += 1
    bad, parsed, rows_top = [], [], {}
    for r in range(HEAD + 1, end):
        col, name = label_of(r)
        vals = [ws.cell(r, FIRST + i).value or 0 for i in range(n)]
        tot = ws.cell(r, FIRST + n).value
        if isinstance(tot, (int, float)) and tot != sum(vals):  # 合計の列＝月の列の合計（期首・期末の「—」は除く）
            bad.append(f"{r} 行目の合計の列")
        if col == NAME + 1:
            level1.append((name, vals))
            rows.setdefault(name, vals)
        parsed.append(("sub" if col == SUB else "acc" if col == NAME + 2 else "top", name, vals))
    # 補助科目の行の合計＝科目の行、科目の行の合計＝項目の行（入金額・出金額は科目の行が上、区分の項目は下）
    def add(a, b):
        return [x + y for x, y in zip(a, b)]
    zero = [0] * n
    acc_sum, acc_name, acc_vals, sub_sum, has_sub, top = zero, None, None, zero, False, None
    def close_acc():
        if acc_name and has_sub and sub_sum != acc_vals:
            bad.append(f"{acc_name}（補助科目の合計と合わない）")
    for kind, name, vals in parsed:
        if kind == "sub":
            sub_sum, has_sub = add(sub_sum, vals), True
            continue
        close_acc()
        if kind == "acc":
            acc_sum, acc_name, acc_vals, sub_sum, has_sub = add(acc_sum, vals), name, vals, zero, False
            continue
        acc_name = None
        if name in ("入金額", "出金額"):
            if acc_sum != vals:
                bad.append(f"{name}（科目の合計と合わない）")
        elif top in {label(x, entity) for x in names} and acc_sum != rows_top[top]:
            bad.append(f"{top}（科目の合計と合わない）")
        top, acc_sum = name, zero
        rows_top[name] = vals
    close_acc()
    if top in {label(x, entity) for x in names} and acc_sum != rows_top[top]:
        bad.append(f"{top}（科目の合計と合わない）")
    need = ["期首残高", "入金額", "出金額", "増減額", "期末残高"] + [t + "合計" for t, _ in SECTIONS]
    missing = [x for x in need if x not in rows]
    if missing:
        jlt.stop("検算", f"Excel に {'・'.join(missing)} の行がありません")
    # 区分の項目の合計＝区分の合計
    cur = []
    for name, vals in level1:
        if name.endswith("キャッシュフロー合計"):
            if [sum(v[i] for v in cur) for i in range(n)] != vals:
                bad.append(f"{name}（項目の合計と合わない）")
            cur = []
        elif name in {label(x, entity) for x in names}:
            cur.append(vals)
    cf = [sum(rows[t + "合計"][i] for t, _ in SECTIONS) for i in range(n)]
    for i, m in enumerate(months):
        if cf[i] != rows["増減額"][i]:
            bad.append(f"{m} 営業＋投資＋財務 {cf[i]:,} ≠ 増減額 {rows['増減額'][i]:,}")
        if rows["期首残高"][i] + rows["増減額"][i] != rows["期末残高"][i]:
            bad.append(f"{m} 期首残高＋増減額 ≠ 期末残高")
        if rows["入金額"][i] + rows["出金額"][i] != rows["増減額"][i]:
            bad.append(f"{m} 入金額＋出金額 ≠ 増減額")
        if i and rows["期首残高"][i] != rows["期末残高"][i - 1]:
            bad.append(f"{m} 期首残高 ≠ 前の月の期末残高")
    # 期末残高＝縦持ちテーブルから現預金の科目ごとに足した残高（開始仕訳か --期首 の値から）
    bal = {}
    for (acc, _), v in agg["opening"].items():
        bal[acc] = bal.get(acc, 0) + v
    for x in lines:
        if x["科目区分"] == CASH and x["MF仕訳タイプ"] != jlt.OPENING:
            bal[x["勘定科目"]] = bal.get(x["勘定科目"], 0) + (x["金額"] if x["貸借"] == "借方" else -x["金額"])
    closing = sum(bal.values())
    if rows["期末残高"][-1] != closing:
        bad.append(f"期末残高 {rows['期末残高'][-1]:,} ≠ 仕訳帳の現預金の残高 {closing:,}（"
                   + "・".join(f"{k} {v:,}" for k, v in sorted(bal.items())) + "）")
    if bad:
        jlt.stop("検算", f"保存した Excel（{dest.name}）の数字が合いません。この Excel は使わないでください: " + "／".join(bad[:10]))
    return f"検算: 営業＋投資＋財務＝増減額（{n}か月一致）・期首残高＋増減額＝期末残高・入金額＋出金額＝増減額・科目の合計＝項目・合計の列 一致・期末残高 {closing:,}（仕訳帳の現預金と一致）"


def main():
    argv = sys.argv[1:]
    opening = None
    if "--期首" in argv:
        i = argv.index("--期首")
        vals = []
        for a in argv[i + 1:]:
            if a.startswith("--"):
                break
            vals.append(a)
        del argv[i:i + 1 + len(vals)]
        opening = {}
        for v in vals:
            k, _, amt = v.partition("=")
            opening[jlt.nfc(k)] = jlt.to_int(amt)
    kv = {}
    for k in ("--start", "--end", "--会社名"):
        if k in argv:
            i = argv.index(k)
            kv[k] = argv[i + 1]
            del argv[i:i + 2]
    args = [a for a in argv if a not in ("--法人", "--個人")]
    root = Path(args[0] if args else ".").expanduser().resolve()
    if len(args) < 2:
        jlt.stop("ファイルなし", "仕訳帳CSVのファイル名を渡してください")
    path = root / "claude" / "in" / args[1]
    if not path.exists():
        jlt.stop("ファイルなし", f"{path} がありません")
    entity = "法人" if "--法人" in argv else "個人" if "--個人" in argv else None
    lines, info = jlt.build(root, path, entity, kv.get("--start"), kv.get("--end"))
    long_path = jlt.write_long(root, path, lines)
    jlt.report(info, long_path)
    agg = aggregate(lines, info, opening)
    dest = root / "claude" / "out" / f"{date.today():%Y%m%d}_キャッシュフロー_{path.stem}.xlsx"
    write_excel(agg, dest, info["仕訳の日付"], kv.get("--会社名", ""))
    print(verify_excel(dest, agg, lines))
    print(f"キャッシュフロー表: {dest}")


if __name__ == "__main__":
    main()
