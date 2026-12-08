"""業務フォルダの中身をテンプレートから作る（cloud-acct プラグインの new-project スキルが使う）

使い方:
    python3 new_project.py {業務フォルダ}
  {業務フォルダ} に CLAUDE.md・.claude/skills・claude のどれかが既にあれば、何も作らず [STOP] で止まる
  それ以外は templates/project/ の中身をコピーする（既にあるファイルは上書きせず残す。例: Claude Code が作った .claude/settings.local.json）
"""
import shutil
import sys
from pathlib import Path

for _s in (sys.stdout, sys.stderr):  # Windows でも日本語・記号が文字化け・エラーにならないように
    _s.reconfigure(encoding="utf-8")

TEMPLATE = Path(__file__).resolve().parent.parent / "templates" / "project"
STOP_IF_EXISTS = ("CLAUDE.md", Path(".claude") / "skills", "claude")

if len(sys.argv) != 2:
    raise SystemExit("[STOP] 業務フォルダを1つ指定してください: python3 new_project.py {業務フォルダ}")
root = Path(sys.argv[1]).expanduser().resolve()
if not root.is_dir():
    raise SystemExit(f"[STOP] フォルダがありません: {root}")

found = [str(p) for p in STOP_IF_EXISTS if (root / p).exists()]
if found:
    raise SystemExit("[STOP] 既にあるため何も作りませんでした: " + "、".join(found))

kept = []
for src in sorted(TEMPLATE.rglob("*")):
    rel = src.relative_to(TEMPLATE)
    dst = root / rel
    if src.is_dir():
        dst.mkdir(parents=True, exist_ok=True)
    elif dst.exists():
        kept.append(rel.as_posix())
    else:
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)

print(f"作成しました: {root}")
for k in kept:
    print(f"残した（もとからあった）: {k}")
