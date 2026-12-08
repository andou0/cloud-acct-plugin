"""ファイルを既定のアプリで開く（Mac・Windows どちらでも。cloud-acct プラグインのスキルが使う）

使い方:
    python3 open_files.py {ファイル} [{ファイル} …]
"""
import os
import subprocess
import sys
from pathlib import Path

for _s in (sys.stdout, sys.stderr):  # Windows でも日本語が文字化け・エラーにならないように
    _s.reconfigure(encoding="utf-8")

missing = []
for a in sys.argv[1:]:
    p = Path(a).expanduser()
    if not p.exists():
        missing.append(str(p))
        continue
    if sys.platform == "win32":
        os.startfile(p)  # Windows の既定のアプリで開く
    elif sys.platform == "darwin":
        subprocess.run(["open", str(p)], check=False)
    else:
        subprocess.run(["xdg-open", str(p)], check=False)
    print(f"開きました: {p}")
if missing:
    raise SystemExit("[STOP] ファイルがありません: " + "、".join(missing))
