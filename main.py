# -*- coding: utf-8 -*-
\"\"\"ポチ禄 録画エントリ（雛形）
今は動作確認用。後で GPT が本実装に差し替える。
\"\"\"
import os, sys, time
from dotenv import load_dotenv
load_dotenv()

SCREEN_ID = os.getenv("SCREEN_ID", "")
SAVE_DIR  = os.getenv("SAVE_DIR", "recordings")

def main():
    if not SCREEN_ID:
        print("[ERROR] SCREEN_ID が未設定。.env を確認してね。"); return 1
    os.makedirs(SAVE_DIR, exist_ok=True)
    print("🐶 ポチ禄（雛形）: ここから録画ロジックを差し替える予定。")
    print(f"- SCREEN_ID={SCREEN_ID}")
    print(f"- SAVE_DIR={SAVE_DIR}")
    print("OKなら、Thunderの current_live レスポンスをGPTに貼って、本実装へ進むで。")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())