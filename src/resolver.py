# -*- coding: utf-8 -*-
"""
resolver.py - Browser-First m3u8 Resolver（グループ配信対応・JIT二段Cookie・persistent context）
2025-08-13 統合版

■ 目的
- TwitCasting の認証付き（グループ等）配信ページに “人間フロー”で入り、
  DevTools Network 監視で .m3u8 を捕捉
- 捕捉 “その瞬間” に Cookie を再ダンプ（JIT二段）し、403 耐性を高める
- /broadcaster へ寄せ、入場/同意/再生ボタンを自動クリックして HLS を流す

■ 主な仕様
- Playwright persistent context（.auth/playwright/chromium）で login_setup.py と同じログイン状態を使用
- m3u8 検出タイミングで Cookie を Netscape 形式（yt-dlp/streamlink互換）に保存
- JSON を標準出力に返す（ok, reason, m3u8, cookies_file, cookie_header, ua, debug_file）
- 画面表示の既定は “見える”（headless=False）。安定後に --headless を指定して無頭化可能
"""

import argparse
import asyncio
import json
import re
import time
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Any, Dict, List, Optional

from playwright.async_api import async_playwright, Page, TimeoutError as PWTimeout

# ===== 設定 =====
ROOT = Path(".").resolve()
AUTH_DIR = (ROOT / ".auth" / "playwright" / "chromium").resolve()
LOG_DIR = (ROOT / "logs").resolve()
LOG_DIR.mkdir(parents=True, exist_ok=True)

M3U8_PAT = re.compile(r"\.m3u8(\?.*)?$", re.I)
HLS_MIME = "application/vnd.apple.mpegurl"

# 入場・再生ボタン候補
GATE_CANDIDATES = [
    "text=入場する", "text=視聴する", "text=同意して入場",
    "button:has-text('入場')", "button:has-text('視聴')", "button:has-text('同意')",
    "[data-test='enter-button']", "[data-test='join-button']",
    "text=OK", "text=はい",
    "button:has-text('OK')", "button:has-text('はい')",
    "button[aria-label='再生']",
    "button:has-text('再生')",
    ".tw-player button",
    "div[role=button]:has-text('再生')",
    "video + button",
    # 英語UI保険
    "text=Enter", "text=Watch", "text=Agree",
    "button:has-text('Enter')", "button:has-text('Watch')", "button:has-text('Agree')",
    "button[aria-label='Play']", "button:has-text('Play')",
]
CLICK_WAIT_MS = 200

# ===== データクラス =====
@dataclass
class ResolveResult:
    ok: bool
    reason: str = "OK"
    m3u8: Optional[str] = None
    cookies_file: Optional[str] = None
    cookie_header: Optional[str] = None
    ua: Optional[str] = None
    debug_file: Optional[str] = None


# ===== 補助関数 =====
def _cookie_header(cookies: List[Dict[str, Any]]) -> str:
    return "; ".join(f"{c['name']}={c['value']}" for c in cookies if c.get("name") and c.get("value") is not None)

def _write_netscape(cookies: List[Dict[str, Any]], out_path: Path) -> None:
    lines = ["# Netscape HTTP Cookie File"]
    for c in cookies:
        domain = c.get("domain") or "twitcasting.tv"
        flag = "TRUE" if domain.startswith(".") else "FALSE"
        path = c.get("path") or "/"
        secure = "TRUE" if c.get("secure") else "FALSE"
        expires = int(c.get("expires") or 0)
        name = c.get("name") or ""
        value = c.get("value") or ""
        lines.append(f"{domain}\t{flag}\t{path}\t{secure}\t{expires}\t{name}\t{value}")
    out_path.write_text("\n".join(lines), encoding="utf-8")

async def _maybe_click(page: Page, sel: str, debug_log: List[str]):
    try:
        el = await page.query_selector(sel)
        if el:
            await el.click()
            debug_log.append(f"clicked:{sel}")
            await page.wait_for_timeout(CLICK_WAIT_MS)
    except Exception as e:
        debug_log.append(f"click_fail:{sel}:{type(e).__name__}")

async def _open_gates(page: Page, debug_log: List[str]):
    for sel in GATE_CANDIDATES:
        await _maybe_click(page, sel, debug_log)


# ===== メイン処理 =====
async def resolve(url: str, timeout: int = 90, headless: bool = False, debug: bool = False) -> Dict[str, Any]:
    debug_log: List[str] = []
    if not AUTH_DIR.exists():
        return asdict(ResolveResult(ok=False, reason="LOGIN_REQUIRED"))

    cookies_file_path = LOG_DIR / f"cookies_{int(time.time())}.txt"
    debug_file_path = LOG_DIR / f"resolve_debug_{time.strftime('%Y%m%d_%H%M%S')}.json"

    m3u8_url: Optional[str] = None

    async with async_playwright() as pw:
        ctx = await pw.chromium.launch_persistent_context(
            user_data_dir=str(AUTH_DIR),
            headless=headless,
            args=[
                "--disable-dev-shm-usage",
                "--autoplay-policy=no-user-gesture-required",
                "--disable-blink-features=AutomationControlled"
            ]
        )
        page = await ctx.new_page()
        ua = await page.evaluate("() => navigator.userAgent")

        # m3u8検出イベント
        async def on_response(res):
            nonlocal m3u8_url
            try:
                u = res.url
                ct = res.headers.get("content-type", "")
                if (M3U8_PAT.search(u) or HLS_MIME in ct) and not m3u8_url:
                    m3u8_url = u
                    debug_log.append(f"res_m3u8:{u}")
                    # JIT Cookie保存
                    cookies = await ctx.cookies()
                    _write_netscape(cookies, cookies_file_path)
            except Exception as e:
                debug_log.append(f"on_response_err:{type(e).__name__}")

        page.on("response", lambda r: asyncio.create_task(on_response(r)))

        # ページ遷移
        await page.goto(url, wait_until="domcontentloaded")
        debug_log.append(f"goto:{url}")

        # /broadcaster へ寄せる
        if not url.rstrip("/").endswith("/broadcaster"):
            target = url.rstrip("/") + "/broadcaster"
            try:
                await page.goto(target, wait_until="domcontentloaded")
                debug_log.append(f"navigated:{target}")
            except Exception as e:
                debug_log.append(f"goto_broadcaster_fail:{type(e).__name__}")

        # タイムアウトまでループ
        start = time.time()
        while not m3u8_url and time.time() - start < timeout:
            await _open_gates(page, debug_log)
            try:
                await page.wait_for_load_state("networkidle", timeout=2000)
            except PWTimeout:
                pass
            await page.wait_for_timeout(500)

        await ctx.close()

    # デバッグログ保存
    if debug:
        debug_file_path.write_text(json.dumps(debug_log, ensure_ascii=False, indent=2), encoding="utf-8")

    if not m3u8_url:
        return asdict(ResolveResult(ok=False, reason="RESOLVE_TIMEOUT", debug_file=str(debug_file_path) if debug else None))

    return asdict(ResolveResult(
        ok=True,
        reason="OK",
        m3u8=m3u8_url,
        cookies_file=str(cookies_file_path),
        cookie_header=_cookie_header(json.loads(cookies_file_path.read_text(encoding="utf-8").splitlines()[1:])),
        ua=ua,
        debug_file=str(debug_file_path) if debug else None
    ))


# ===== CLIエントリポイント =====
if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("url", help="TwitCasting配信URL（グループ等）")
    parser.add_argument("--timeout", type=int, default=90, help="m3u8検出タイムアウト秒")
    parser.add_argument("--headless", action="store_true", help="ヘッドレスモード")
    parser.add_argument("--debug", action="store_true", help="デバッグログ保存")
    args = parser.parse_args()

    result = asyncio.run(resolve(args.url, timeout=args.timeout, headless=args.headless, debug=args.debug))
    print(json.dumps(result, ensure_ascii=False, indent=2))
