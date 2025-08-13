# -*- coding: utf-8 -*-
\"\"\"TwitCasting current_live を1回叩いて結果を表示するだけの雛形。
.env または環境変数から TWITCAST_TOKEN / SCREEN_ID / BASE_URL を読む。
\"\"\"
import os, sys, json, time
from pathlib import Path
from typing import Dict
import requests
from dotenv import load_dotenv

load_dotenv()
TOKEN = os.getenv("TWITCAST_TOKEN", "")
SCREEN_ID = os.getenv("SCREEN_ID", "")
BASE_URL = os.getenv("BASE_URL", "https://apiv2.twitcasting.tv")

def fail(msg: str, code: int = 1):
    print(f"[ERROR] {msg}", file=sys.stderr); sys.exit(code)

def main():
    if not TOKEN or not TOKEN.lower().startswith("bearer "):
        fail("TWITCAST_TOKEN を 'Bearer xxxxx' 形式で .env に入れてください。")
    if not SCREEN_ID:
        fail("SCREEN_ID を .env に入れてください。")
    url = f"{BASE_URL.rstrip('/')}/users/{SCREEN_ID}/current_live"
    headers = {"Authorization": TOKEN, "Accept": "application/json"}
    try:
        resp = requests.get(url, headers=headers, timeout=10)
    except requests.exceptions.RequestException as e:
        fail(f"ネットワークエラー: {e}")
    print(f"[HTTP] {resp.status_code}")
    try:
        data = resp.json()
    except Exception:
        print(resp.text); sys.exit(0)
    print(json.dumps(data, ensure_ascii=False, indent=2))

if __name__ == "__main__":
    main()