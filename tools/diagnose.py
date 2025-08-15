# tools/diagnose.py
import shutil, sys, platform, subprocess, json, socket
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

def echo(k, ok, note=""):
    print(json.dumps({"check": k, "ok": ok, "note": note}, ensure_ascii=False))

def check_cmd(cmd):
    p = shutil.which(cmd)
    return (p is not None, p or "")

def check_version(cmd, args=["--version"]):
    try:
        out = subprocess.check_output([cmd]+args, text=True, timeout=10)
        return True, out.strip().splitlines()[0][:120]
    except Exception as e:
        return False, str(e)[:120]

def check_ytdlp():
    ok, path = check_cmd("yt-dlp"); echo("yt-dlp_path", ok, path)
    if ok:
        v_ok, ver = check_version("yt-dlp"); echo("yt-dlp_version", v_ok, ver)

def check_ffmpeg():
    ok, path = check_cmd("ffmpeg"); echo("ffmpeg_path", ok, path)
    if ok:
        v_ok, ver = check_version("ffmpeg", ["-version"]); echo("ffmpeg_version", v_ok, ver)

def check_playwright():
    try:
        import playwright  # noqa
        echo("playwright_import", True, f"py={sys.version.split()[0]} os={platform.platform()}")
    except Exception as e:
        echo("playwright_import", False, str(e))

def check_twitcasting_access():
    try:
        socket.gethostbyname("apiv2.twitcasting.tv")
        echo("network_dns", True, "apiv2.twitcasting.tv")
    except Exception as e:
        echo("network_dns", False, str(e))

def check_disk():
    try:
        if platform.system() == "Windows":
            import ctypes
            _, total, free = ctypes.c_ulonglong(), ctypes.c_ulonglong(), ctypes.c_ulonglong()
            # 既定: Cドライブ
            ctypes.windll.kernel32.GetDiskFreeSpaceExW(ctypes.c_wchar_p("C:\\"), None, ctypes.byref(total), ctypes.byref(free))
            gb = int(free.value / (1024**3))
            echo("disk_free_gb", gb >= 5, f"{gb} GB free")
        else:
            echo("disk_free_gb", True, "skip non-Windows quick check")
    except Exception as e:
        echo("disk_free_gb", False, str(e))

if __name__ == "__main__":
    print("=== DIAGNOSE ===")
    check_ytdlp()
    check_ffmpeg()
    check_playwright()
    check_twitcasting_access()
    check_disk()
    print("=== DONE ===")
