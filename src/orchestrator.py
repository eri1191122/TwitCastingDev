# C:\Users\81904\Desktop\TwitCastingDev\src\orchestrator.py
import argparse, json, time
from pathlib import Path
from src.resolver import resolve
from src.recorder import record

HB = Path("logs/heartbeat.json"); HB.parent.mkdir(parents=True, exist_ok=True)
HIST = Path("logs/record_history.jsonl"); HIST.parent.mkdir(parents=True, exist_ok=True)

def write_hb(state, engine="-", last_error=""):
    tmp = HB.with_suffix(".tmp")
    tmp.write_text(json.dumps({"ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
                               "state": state, "engine": engine,
                               "last_error": last_error}, ensure_ascii=False), encoding="utf-8")
    tmp.replace(HB)

def append_hist(entry:dict):
    with HIST.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--immediate")      # TwitCastingのURL
    ap.add_argument("--duration", type=int, default=0)  # 30なら30秒テスト
    ap.add_argument("--monitor", nargs="*")             # 監視は後で
    args = ap.parse_args()

    if args.immediate:
        url = args.immediate
        write_hb("RESOLVING", "browser_jit")
        try:
            r = resolve(url)  # m3u8 と cookies.txt を取得（JIT二段）
        except Exception as e:
            write_hb("ERROR", "browser_jit", str(e))
            append_hist({"url": url, "ok": False, "engine":"browser_jit", "err": str(e)})
            return

        write_hb("RECORDING", "browser_jit")
        res = record(r["m3u8"], r["cookie_path"], args.duration)
        if res["ok"]:
            write_hb("COMPLETE", "browser_jit", "")
        else:
            write_hb("ERROR", "browser_jit", res["code"])
        append_hist({"url": url, "ok": res["ok"], "engine": "browser_jit",
                     "err": res["code"], "stderr_tail": res["stderr_tail"]})
        return

    if args.monitor:
        write_hb("MONITORING", "api")
        # TODO: detector_api 実装
        time.sleep(2)
        write_hb("IDLE", "api")
        return

    write_hb("IDLE")

if __name__ == "__main__":
    main()

