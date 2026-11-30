"""プロジェクト共通設定（テンプレート: cloud-acct プラグインの templates/project）

シート・パス・URL などの設定値は CLAUDE.md・各スキルの SKILL.md の各章の先頭（「- 種類: 値」の行）に書き、
実行時にここで読み込む。スクリプトはこのファイルをインポートして使用する。
見出しは同じプロジェクトの CLAUDE.md と全 SKILL.md を通して探すため、ここで読む見出し（設定値を書いた見出し）は重複させない（重複すると [STOP]）。
"""

import glob
import os
import re
import textwrap

_BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # claude/

# ── 出力先 ──────────────────────────────────────────
OUT_DIR = os.path.join(_BASE, "out")

# ── CLAUDE.md・SKILL.md からの読み込み ──────────────────
_ROOT = os.path.dirname(_BASE)  # 業務フォルダ（Claude Code の起動フォルダ）
CLAUDE_MD = os.path.join(_ROOT, "CLAUDE.md")  # {業務フォルダ}/CLAUDE.md
SKILLS_DIR = os.path.join(_ROOT, ".claude", "skills")  # {業務フォルダ}/.claude/skills/


def _stop(msg):
    raise SystemExit(f"[STOP] CLAUDE.md/SKILL.md: {msg}")


def _md_files():
    return [CLAUDE_MD] + sorted(glob.glob(os.path.join(SKILLS_DIR, "*", "SKILL.md")))


def _md_lines(path):
    with open(path, encoding="utf-8") as f:
        return f.read().split("\n")


def md_section(section):
    """見出しに section を含む章の (行リスト, 先頭部分の終わり) を返す。

    章 = その見出しから、同じか上位の次の見出しまで（ファイルの終わりまで）
    先頭部分 = その見出しから、次の見出し（下位を含む）まで
    見出しは CLAUDE.md と全 SKILL.md を通して1件だけであること
    """
    hits = []
    for path in _md_files():
        lines = _md_lines(path)
        heads, fence = [], False
        for i, l in enumerate(lines):
            if l.lstrip().startswith("```"):
                fence = not fence
            elif not fence and re.match(r"#{1,6} ", l):
                heads.append((i, len(l) - len(l.lstrip("#"))))
        hits += [(path, lines, heads, i, lv) for i, lv in heads if section in lines[i]]
    if len(hits) != 1:
        where = "、".join(sorted({os.path.relpath(h[0], _ROOT) for h in hits}))
        _stop(f"見出し「{section}」が{'見つかりません' if not hits else f'{len(hits)}件あります（{where}）'}")
    path, lines, heads, start, level = hits[0]
    later = [(i, lv) for i, lv in heads if i > start]
    end = next((i for i, lv in later if lv <= level), len(lines))
    head_end = later[0][0] if later else len(lines)
    return lines[start:end], head_end - start


def md_item(section, kind):
    """章の先頭部分の「- {kind}: 値」行を解析し (URL, [バッククォート内の値...]) を返す"""
    sec, head_end = md_section(section)
    hit = [l for l in sec[:head_end] if l.startswith(f"- {kind}: ")]
    if len(hit) != 1:
        _stop(f"「{section}」の先頭に「- {kind}: 」が{'見つかりません' if not hit else f'{len(hit)}行あります'}")
    value = hit[0][len(f"- {kind}: "):]
    link = re.search(r"\]\((https?://[^)\s]+)\)", value)
    url = link.group(1) if link else (value.strip() if value.startswith("http") else None)
    ticks = re.findall(r"`([^`]+)`", value[link.end():] if link else value)
    return url, ticks


def md_url(section, kind):
    url, _ = md_item(section, kind)
    if not url:
        _stop(f"「{section}」の「{kind}」にURLがありません")
    return url


def md_text(section, kind):
    _, ticks = md_item(section, kind)
    if not ticks:
        _stop(f"「{section}」の「{kind}」に `値` がありません")
    return ticks[0]


def md_path(section, kind):
    """`claude/out/...` など相対パスは業務フォルダ基準、`~` はホーム基準で解決する"""
    path = os.path.expanduser(md_text(section, kind).rstrip("/"))
    return path if os.path.isabs(path) else os.path.join(_ROOT, path)


def md_sheet(section, kind):
    """「- 種類: [名前](URL) `タブ名`シート」から (スプレッドシートID, タブ名 or None) を返す"""
    url, ticks = md_item(section, kind)
    m = re.match(r"https://docs\.google\.com/spreadsheets/d/([A-Za-z0-9_-]+)", url or "")
    if not m:
        _stop(f"「{section}」の「{kind}」にスプレッドシートのリンクがありません")
    return m.group(1), (ticks[0] if ticks else None)


def md_codeblock(section, after):
    """章の中で after を含む行より後にある最初のコードブロックの中身（インデント除去）"""
    sec, _ = md_section(section)
    pos = next((i for i, l in enumerate(sec) if after in l), None)
    if pos is None:
        _stop(f"「{section}」に「{after}」がありません")
    start = next((i for i in range(pos + 1, len(sec)) if sec[i].lstrip().startswith("```")), None)
    end = next((i for i in range(start + 1, len(sec)) if sec[i].lstrip().startswith("```")), None) if start is not None else None
    if end is None:
        _stop(f"「{section}」の「{after}」の後にコードブロックがありません")
    return textwrap.dedent("\n".join(sec[start + 1:end]))


def md_line_ticks(section, prefix):
    """章の中で prefix で始まる行（インデント可）の `値` 一覧"""
    sec, _ = md_section(section)
    hit = [l for l in sec if l.lstrip().startswith(prefix)]
    if len(hit) != 1:
        _stop(f"「{section}」に「{prefix}」の行が{'見つかりません' if not hit else f'{len(hit)}行あります'}")
    ticks = re.findall(r"`([^`]+)`", hit[0])
    if not ticks:
        _stop(f"「{section}」の「{prefix}」の行に `値` がありません")
    return ticks


def md_list_after(section, after):
    """章の中で after と一致する行（前後の空白は無視）の直後に続く番号付き/箇条書きリストの `値` 一覧"""
    sec, _ = md_section(section)
    pos = [i for i, l in enumerate(sec) if l.strip() == after]
    if len(pos) != 1:
        _stop(f"「{section}」に「{after}」の行が{'見つかりません' if not pos else f'{len(pos)}行あります'}")
    values = []
    for l in sec[pos[0] + 1:]:
        if not l.strip():
            continue
        m = re.match(r"\s*(?:\d+\.|-)\s+`([^`]+)`\s*$", l)
        if not m:
            break
        values.append(m.group(1))
    if not values:
        _stop(f"「{section}」の「{after}」の後にリストがありません")
    return values


def md_table_after(section, after):
    """章の中で after で始まる行の直後に続く表の、見出し・区切り行を除いたデータ行を [[列1, 列2, …], …] で返す（データ行が無ければ []）"""
    sec, _ = md_section(section)
    pos = [i for i, l in enumerate(sec) if l.strip().startswith(after)]
    if len(pos) != 1:
        _stop(f"「{section}」に「{after}」の行が{'見つかりません' if not pos else f'{len(pos)}行あります'}")
    table = []
    for l in sec[pos[0] + 1:]:
        if not l.strip():
            if table:
                break
            continue
        if not l.strip().startswith("|"):
            break
        table.append([c.strip() for c in l.strip().strip("|").split("|")])
    if len(table) < 2:
        _stop(f"「{section}」の「{after}」の後に表がありません")
    return table[2:]


def md_table_value(section, key):
    """章の中の表で1列目が key の行の2列目"""
    sec, _ = md_section(section)
    hit = [l for l in sec if l.startswith("|") and l.split("|")[1].strip() == key]
    if len(hit) != 1:
        _stop(f"「{section}」の表に「{key}」の行が{'見つかりません' if not hit else f'{len(hit)}行あります'}")
    return hit[0].split("|")[2].strip()


def md_dept_map(section):
    """表の「部門マッピング」行（1→サンプル部門 / 2→…）を {"1": "サンプル部門", …} にする"""
    pairs = re.findall(r"(\d+)→([^/（(|]+)", md_table_value(section, "部門マッピング"))
    if not pairs:
        _stop(f"「{section}」の「部門マッピング」を読めません")
    return {k: v.strip() for k, v in pairs}


# 変数名 → CLAUDE.md・SKILL.md の読み込み先（from config import XXX の時点で読む）
# 例: "SPREADSHEET_ID_XXX": lambda: md_sheet("{見出し}", "参照シート")[0],
_MD_VALUES = {
}


def __getattr__(name):
    if name in _MD_VALUES:
        return _MD_VALUES[name]()
    raise AttributeError(name)


# ── Google 認証 ─────────────────────────────────────
TOKEN_PATH = os.path.expanduser("~/.config/gspread/token.json")
SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive",
]

# ── Gmail 認証（下書き作成用・別スコープ） ──────────
GMAIL_CREDENTIALS_PATH = os.path.expanduser("~/.config/gspread/credentials.json")
GMAIL_TOKEN_PATH = os.path.expanduser("~/.config/gspread/gmail_token.json")
GMAIL_SCOPES = ["https://www.googleapis.com/auth/gmail.compose"]
