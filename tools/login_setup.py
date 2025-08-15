# tools/login_setup.py
# 一度だけ手動でログインして、以後はPlaywrightの永続プロフィールを再利用するスクリプト
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
AUTH_DIR = ROOT / ".auth" / "playwright"   # プロフィール永続保存先
AUTH_DIR.mkdir(parents=True, exist_ok=True)

def main():
    print("🐵 一度だけログイン設定するで。ブラウザ開くからTwitCastingにログインしてな。")
    print("    ログインできたらこの黒い画面に戻って Enter を押してくれたら完了や。")
    with sync_playwright() as p:
        # 永続プロフィールで起動（以後、このディレクトリに認証が残る）
        ctx = p.chromium.launch_persistent_context(user_data_dir=str(AUTH_DIR), headless=False)
        page = ctx.new_page()
        page.goto("https://twitcasting.tv/", wait_until="domcontentloaded")
        input("✅ ログインが終わったら Enter を押してや…")
        # ここでCookieやLocalStorageなどがAUTH_DIRに保存される
        ctx.close()
    print("🎉 ログイン情報を保存したで。次回からは自動ログインで動くはずや！")

if __name__ == "__main__":
    main()
