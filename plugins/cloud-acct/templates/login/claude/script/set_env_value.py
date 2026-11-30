"""{ENV_NAME}.env の変数を、入力画面（ダイアログ）で書き換える・追加する（値は画面に出さない）

使い方:
    python3 set_env_value.py {変数名} "{何のIDか}"   # 例: python3 set_env_value.py XXX_PASSWORD "〇〇のパスワード"
    python3 set_env_value.py --list                   # 登録済みの変数名と文字数（値は出さない）
- パスワードを変えたとき・ログインに失敗したときに使う
- Claude から実行するときは Bash の timeout を 600000 にする（本人の入力を待つため）
"""
import sys

import env_loader


def main():
    if sys.argv[1:] == ["--list"]:
        data = env_loader._read()
        if not data:
            print("登録済みの変数はありません")
        for key, value in data.items():
            print(f"{key}（{len(value)}文字）" if value else f"{key}（空欄）")
        return
    if len(sys.argv) != 3:
        raise SystemExit('[STOP] 使い方: python3 set_env_value.py {変数名} "{何のIDか}"  /  --list')
    key, label = sys.argv[1], sys.argv[2]
    value = env_loader.ask(key, label)
    result = env_loader._write(key, value)
    print(f"{key} を .env に{result}しました（{len(value)}文字。値は表示しません）")


if __name__ == "__main__":
    main()
