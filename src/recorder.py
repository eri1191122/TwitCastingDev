# C:\Users\81904\Desktop\TwitCastingDev\src\recorder.py
import subprocess, sys, time, threading
from pathlib import Path

OUT = Path("recordings"); OUT.mkdir(exist_ok=True)

REASONS = {
    "HTTP Error 403": "HTTP403",
    "403 Forbidden": "HTTP403",
    "HTTP Error 404": "HTTP404",
    "404 Not Found": "HTTP404",
    "No bytes": "NO_BYTES",
    "timed out": "RESOLVE_TIMEOUT",
}

def _map_reason(stderr_tail: str) -> str:
    s = (stderr_tail or "").lower()
    for k,v in REASONS.items():
        if k.lower() in s:
            return v
    return "UNKNOWN"

def _run_ytdlp(m3u8: str, cookie_path: str=None, duration: int=None) -> tuple[int,str]:
    ts = time.strftime("%Y%m%d_%H%M%S")
    out_tpl = str(OUT / f"%(title)s_{ts}.%(ext)s")
    cmd = ["yt-dlp", m3u8, "-o", out_tpl, "--remux-video", "mp4"]
    # ★watchdogで .part を見るから --no-part は付けない
    if cookie_path:
        cmd += ["--cookies", cookie_path]
    if duration and duration > 0:
        cmd += ["--download-sections", f"*0-{duration}"]

    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    tail = []

    # ★NO_BYTES watchdog（60秒間 .part サイズに変化ない → terminate）
    stop_flag = {"code": None}
    def watchdog():
        last_sz = 0
        last_t  = time.time()
        while p.poll() is None:
            time.sleep(10)
            part_size = 0
            try:
                for f in OUT.glob("*.part"):
                    part_size += f.stat().st_size
            except:
                part_size = 0
            if part_size > last_sz:
                last_sz = part_size
                last_t  = time.time()
            elif time.time() - last_t > 60:
                # 60秒進捗なし → kill
                try: p.terminate()
                except: pass
                stop_flag["code"] = "NO_BYTES"
                break

    th = threading.Thread(target=watchdog, daemon=True)
    th.start()

    while True:
        line = p.stdout.readline()
        if not line and p.poll() is not None:
            break
        if line:
            t = line.strip()
            tail.append(t)
            if len(tail) > 50:
                tail.pop(0)

    rc = p.poll() or 0
    tail_text = "\n".join(tail[-15:])
    if stop_flag["code"] == "NO_BYTES" and rc != 0:
        # watchdogが止めた形
        return (rc, "NO_BYTES")
    return (rc, _map_reason(tail_text) if rc != 0 else "OK")

def record(m3u8: str, cookie_path: str=None, duration: int=None) -> dict:
    """yt-dlp実行＋NO_BYTES監視。失敗時は1回だけ再試行。"""
    rc, code = _run_ytdlp(m3u8, cookie_path, duration)
    if rc == 0:
        return {"ok": True, "code": "OK", "stderr_tail": ""}

    # 失敗：NO_BYTESや403は1回だけ再試行
    if code in ("NO_BYTES", "HTTP403"):
        time.sleep(3)
        rc2, code2 = _run_ytdlp(m3u8, cookie_path, duration)
        return {"ok": rc2 == 0, "code": "OK" if rc2 == 0 else code2, "stderr_tail": code2}

    return {"ok": False, "code": code, "stderr_tail": code}

if __name__ == "__main__":
    # 例: python -m src.recorder "<m3u8>" [cookies.txt] [30]
    m3u8 = sys.argv[1]
    cookies = sys.argv[2] if len(sys.argv) >= 3 else None
    dur = int(sys.argv[3]) if len(sys.argv) >= 4 else None
    print(record(m3u8, cookies, dur))
