"""認証情報ローダー — ~/.claude/envs/{ENV_NAME}.env を読み書きする（値は画面に出さない）

使い方（業務スクリプト）:
    import env_loader
    user = env_loader.get("XXX_ID", "〇〇（サービス名）のログインID")
    pw = env_loader.get("XXX_PASSWORD", "〇〇（サービス名）のパスワード")
- 未登録の変数は、Mac の入力画面（ダイアログ）で本人に聞き、.env に保存してから返す
- 変数名に PASSWORD・PASS・SECRET・TOKEN を含むときは、入力文字を ●●● で隠す
- 値は print しない・エラーメッセージにも入れない
ENV_NAME は login-setup スキルが、ID・パスワードが要る業務を初めて行うときに置き換える。
"""
import os
import subprocess
from pathlib import Path

ENV_NAME = "__ENV_NAME__"
_ENV_FILE = Path.home() / '.claude' / 'envs' / (ENV_NAME + '.env')
_SECRET_WORDS = ("PASSWORD", "PASS", "SECRET", "TOKEN")
_TIMEOUT_SEC = 600  # 入力画面を閉じるまでの待ち時間（10分）


def _read():
    """.env の {変数名: 値}（ファイルが無ければ空）"""
    data = {}
    if _ENV_FILE.exists():
        for line in _ENV_FILE.read_text(encoding="utf-8").split("\n"):
            line = line.strip()
            if line and not line.startswith('#') and '=' in line:
                key, _, value = line.partition('=')
                data[key.strip()] = value.strip()
    return data


def _write(key, value):
    """.env の変数を書き換える（無ければ末尾に足す）。権限は 600。戻り値: "追加" / "更新\""""
    lines = _ENV_FILE.read_text(encoding="utf-8").split("\n") if _ENV_FILE.exists() else []
    hit = [i for i, l in enumerate(lines) if '=' in l and l.split('=', 1)[0].strip() == key]
    if len(hit) > 1:
        raise SystemExit(f"[STOP] {key} が .env に{len(hit)}行あります（本人に .env の整理を依頼する）")
    if hit:
        lines[hit[0]] = f"{key}={value}"
    else:
        while lines and lines[-1] == "":
            lines.pop()
        lines.append(f"{key}={value}")
    _ENV_FILE.parent.mkdir(mode=0o700, exist_ok=True)
    tmp = _ENV_FILE.with_suffix(".env.tmp")
    tmp.write_text("\n".join(lines) + "\n", encoding="utf-8")
    os.chmod(tmp, 0o600)
    os.replace(tmp, _ENV_FILE)
    return "更新" if hit else "追加"


def ask(key, label):
    """入力画面を出して値を受け取る（キャンセル・空欄・時間切れは [STOP]）"""
    secret = any(w in key.upper() for w in _SECRET_WORDS)
    prompt = (f"{label} を入力してください。\n\n"
              "入力した値はこのパソコンの中にだけ保存され、Claude には送られません。")
    script = [
        'on run argv',
        'activate',
        'set r to display dialog (item 1 of argv) default answer ""'
        + (' with hidden answer' if secret else '')
        + ' with title "ID・パスワードの登録" buttons {"キャンセル", "OK"}'
        + f' default button "OK" cancel button "キャンセル" giving up after {_TIMEOUT_SEC}',
        'if gave up of r then return ""',
        'return text returned of r',
        'end run',
    ]
    cmd = ["osascript"]
    for s in script:
        cmd += ["-e", s]
    r = subprocess.run(cmd + [prompt], capture_output=True, text=True)
    if r.returncode != 0:
        if "-128" in r.stderr:  # -128 = キャンセルボタン
            raise SystemExit(f"[STOP] {key}（{label}）の入力がキャンセルされました")
        raise SystemExit(f"[STOP] 入力画面を出せませんでした: {r.stderr.strip()}")
    value = r.stdout.rstrip("\n").strip()
    if not value or "\n" in value:
        raise SystemExit(f"[STOP] {key}（{label}）が入力されませんでした（空欄・時間切れ・複数行）")
    return value


def get(key, label):
    """変数の値を返す。未登録・空なら入力画面で聞いて保存する"""
    value = os.environ.get(key) or _read().get(key)
    if not value:
        value = ask(key, label)
        result = _write(key, value)
        print(f"{key} を .env に{result}しました（{len(value)}文字）")
    os.environ[key] = value
    return value


def load():
    """.env の全変数を os.environ にセットする（旧来の使い方。新しいスクリプトは get を使う）"""
    for key, value in _read().items():
        os.environ.setdefault(key, value)
