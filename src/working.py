# -*- coding: utf-8 -*-
"""
working.py  —  TwitCasting 認証付き/グループ配信を「まず録る」ための単一スクリプト
2025-08-13

✅ 趣旨
- レガシー成功パターンを踏襲して「persistent context + m3u8瞬間JIT Cookie」で確実に録る
- まず"動く一本"に集約。GUIや分割設計は後で合流できるよう I/O をシンプルに

✅ 主な仕様
- Playwright の永続プロファイル： ./.auth/playwright  （login_setup.py と同じ）
- ページ入場 → /broadcaster へ寄せ → 入場/同意/再生ボタンを順クリック
- DevTools Network の response で .m3u8 or HLS MIME を検出
- 検出"その瞬間"に cookies() を Netscape 形式で保存（JIT二段Cookie）
- yt-dlp で HLS を MP4 へ remux（録画先は ./recordings）
- 30秒テストなどの短時間録画は --duration で秒数指定（download-sections採用）

⚠ 注意
- 最初は headless=False（画面あり）でデバッグ推奨。通ったら --headless で無頭化。
- 無音/停止配信での"待ち続け"を避けるため、m3u8検出タイムアウトを設けている（--resolve-timeout）。
"""

import argparse
import asyncio
import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from playwright.async_api import async_playwright, Page, BrowserContext, TimeoutError as PWTimeout


# ====== パス類 ======
ROOT = Path(".").resolve()
AUTH_DIR = (ROOT / ".auth" / "playwright").resolve()   # ★ login_setup.py と同じ場所（/chromium は付けない）
LOG_DIR  = (ROOT / "logs").resolve()
OUT_DIR  = (ROOT / "recordings").resolve()
LOG_DIR.mkdir(parents=True, exist_ok=True)
OUT_DIR.mkdir(parents=True, exist_ok=True)


# ====== 検出条件／クリック候補 ======
M3U8_PAT  = re.compile(r"\.m3u8(\?.*)?$", re.I)
HLS_MIME  = "application/vnd.apple.mpegurl"
CLICK_MS  = 200

GATE_CANDIDATES: List[str] = [
    # 日本語UI：入場/視聴/同意
    "text=入場する", "text=視聴する", "text=同意して入場",
    "button:has-text('入場')", "button:has-text('視聴')", "button:has-text('同意')",
    "[data-test='enter-button']", "[data-test='join-button']",
    # 警告/年齢確認
    "text=OK", "text=はい",
    "button:has-text('OK')", "button:has-text('はい')",
    # 再生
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


# ====== 補助：Cookie出力（Netscape）と header組み立て ======
def write_netscape(cookies: List[Dict[str, Any]], out_path: Path) -> None:
    lines = ["# Netscape HTTP Cookie File"]
    for c in cookies:
        domain = c.get("domain") or "twitcasting.tv"
        flag   = "TRUE" if domain.startswith(".") else "FALSE"
        path   = c.get("path") or "/"
        secure = "TRUE" if c.get("secure") else "FALSE"
        expires = int(c.get("expires") or 0)
        name   = c.get("name") or ""
        value  = c.get("value") or ""
        lines.append(f"{domain}\t{flag}\t{path}\t{secure}\t{expires}\t{name}\t{value}")
    out_path.write_text("\n".join(lines), encoding="utf-8")


def cookie_header_str(cookies: List[Dict[str, Any]]) -> str:
    # ファイルを読まず、context.cookies() の結果から直接組み立て
    return "; ".join(f"{c['name']}={c['value']}" for c in cookies if c.get("name") and c.get("value") is not None)


# ====== 主要ロジック ======
async def click_gates(page: Page, debug_log: List[str]) -> None:
    for sel in GATE_CANDIDATES:
        try:
            el = await page.query_selector(sel)
            if el:
                await el.click()
                debug_log.append(f"clicked:{sel}")
                await page.wait_for_timeout(CLICK_MS)
        except Exception as e:
            debug_log.append(f"click_fail:{sel}:{type(e).__name__}")


async def resolve_m3u8(url: str, *, headless: bool, resolve_timeout: int, debug: bool) -> Dict[str, Any]:
    """ページ入場→/broadcaster寄せ→ゲート解除→.m3u8検出（JIT Cookie保存）"""
    debug_log: List[str] = []
    if not AUTH_DIR.exists():
        return {"ok": False, "reason": "LOGIN_REQUIRED"}

    cookies_path = LOG_DIR / f"cookies_{int(time.time())}.txt"
    debug_path   = LOG_DIR / f"resolve_debug_{time.strftime('%Y%m%d_%H%M%S')}.json"

    m3u8_url: Optional[str] = None
    ua_str: Optional[str]   = None
    cookie_header: Optional[str] = None

    async with async_playwright() as pw:
        ctx: BrowserContext = await pw.chromium.launch_persistent_context(
            user_data_dir=str(AUTH_DIR),
            headless=headless,
            args=[
                "--disable-dev-shm-usage",
                "--autoplay-policy=no-user-gesture-required",
                "--disable-blink-features=AutomationControlled",
            ],
        )
        page = await ctx.new_page()
        ua_str = await page.evaluate("() => navigator.userAgent")

        # .m3u8検出（responseの方が確度高い）
        async def on_response(res):
            nonlocal m3u8_url, cookie_header
            try:
                u  = res.url
                ct = res.headers.get("content-type", "")
                if (M3U8_PAT.search(u) or (HLS_MIME in ct)) and not m3u8_url:
                    m3u8_url = u
                    debug_log.append(f"res_m3u8:{u}")
                    cookies = await ctx.cookies()
                    write_netscape(cookies, cookies_path)        # ★ 検出"瞬間"にJIT Cookie保存
                    cookie_header = cookie_header_str(cookies)    #   直接ヘッダ組み立て
            except Exception as e:
                debug_log.append(f"on_response_err:{type(e).__name__}")

        page.on("response", lambda r: asyncio.create_task(on_response(r)))

        # 対象へ遷移 → まず素直に行く
        await page.goto(url, wait_until="domcontentloaded")
        debug_log.append(f"goto:{url}")

        # /broadcaster へ寄せる（軽量UIで発火しやすい）
        if not url.rstrip("/").endswith("/broadcaster"):
            target = url.rstrip("/") + "/broadcaster"
            try:
                await page.goto(target, wait_until="domcontentloaded")
                debug_log.append(f"goto:{target}")
            except Exception as e:
                debug_log.append(f"goto_broadcaster_fail:{type(e).__name__}")

        # タイムボックスで"ゲート解除→待機"を回す（無限ループ防止）
        start = time.time()
        while not m3u8_url and (time.time() - start) < resolve_timeout:
            await click_gates(page, debug_log)
            try:
                await page.wait_for_load_state("networkidle", timeout=2000)
            except PWTimeout:
                pass
            await page.wait_for_timeout(500)

        await ctx.close()

    if debug:
        debug_path.write_text(json.dumps(debug_log, ensure_ascii=False, indent=2), encoding="utf-8")

    if not m3u8_url:
        return {
            "ok": False,
            "reason": "RESOLVE_TIMEOUT",
            "debug_file": str(debug_path) if debug else None,
        }

    return {
        "ok": True,
        "reason": "OK",
        "m3u8": m3u8_url,
        "cookies_file": str(cookies_path),
        "cookie_header": cookie_header or "",
        "ua": ua_str or "",
        "debug_file": str(debug_path) if debug else None,
    }


async def run_record(m3u8: str, *, cookies_file: str, ua: str, duration: Optional[int]) -> Dict[str, Any]:
    """
    yt-dlp を使って HLS を MP4 へ remux。
    duration 指定がある場合は download-sections で切り出し（*0-<sec>）。
    """
    # 出力テンプレート（日時入りファイル名）
    # ★ 修正点：yt-dlp のテンプレート仕様に合わせて堅牢化
    out_tpl = str(OUT_DIR / "%(uploader)s_%(id)s_%(timestamp>%Y%m%d-%H%M%S)s.%(ext)s")

    cmd = [
        "yt-dlp",
        "--user-agent", ua,
        "--cookies", cookies_file,
        "--hls-use-mpegts",              # 途切れに強い（後でremux）
        "--remux-video", "mp4",          # 直接MP4へ
        "-o", out_tpl,
        m3u8,
    ]

    # 30秒テストなど：先頭からduration秒までを取得
    if duration and duration > 0:
        cmd += ["--download-sections", f"*0-{duration}", "--force-keyframes-at-cuts"]

    # プロセス実行
    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        cwd=str(ROOT),
    )
    stdout_b, stderr_b = await proc.communicate()
    rc = proc.returncode

    note = (stdout_b or b"").decode("utf-8", errors="ignore")[-1000:] + "\n" + \
           (stderr_b or b"").decode("utf-8", errors="ignore")[-2000:]

    # 代表出力の推定（yt-dlpは実行後の出力でしか確実に分からないことが多い）
    # ここでは recordings 配下の最新MP4を拾って返す
    latest_mp4 = None
    try:
        files = sorted(OUT_DIR.glob("*.mp4"), key=lambda p: p.stat().st_mtime, reverse=True)
        if files:
            latest_mp4 = str(files[0])
    except Exception:
        pass

    return {
        "ok": (rc == 0),
        "reason": "OK" if rc == 0 else f"YTDLP_EXIT_{rc}",
        "output_file": latest_mp4,
        "note_tail": note.strip(),
        "cmd": cmd,
    }


# ====== CLIエントリポイント ======
async def main():
    ap = argparse.ArgumentParser(description="TwitCasting 認証付き配信の単一スクリプト録画（まず録る版）")
    ap.add_argument("url", help="TwitCasting 配信URL（/g:XXXX または /g:XXXX/broadcaster 推奨）")
    ap.add_argument("--duration", type=int, default=None, help="秒数。指定すると先頭からその秒数だけ録画（30秒テスト等）")
    ap.add_argument("--resolve-timeout", type=int, default=90, help="m3u8検出のタイムアウト秒")
    ap.add_argument("--headless", action="store_true", help="ヘッドレスで実行（既定は可視＝False）")
    ap.add_argument("--debug", action="store_true", help="解決過程のクリック履歴などを logs/ に保存")
    args = ap.parse_args()

    # 1) m3u8解決（JIT Cookie保存）
    res = await resolve_m3u8(
        args.url,
        headless=args.headless,
        resolve_timeout=args.resolve_timeout,
        debug=args.debug,
    )
    print(json.dumps({"phase": "resolve", **res}, ensure_ascii=False, indent=2))
    if not res.get("ok"):
        sys.exit(2)

    # 2) 録画
    rec = await run_record(
        res["m3u8"],
        cookies_file=res["cookies_file"],
        ua=res.get("ua") or "",
        duration=args.duration,
    )
    print(json.dumps({"phase": "record", **rec}, ensure_ascii=False, indent=2))
    sys.exit(0 if rec.get("ok") else 3)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass