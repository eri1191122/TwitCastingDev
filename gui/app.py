# gui/app.py
import subprocess, sys, json, threading, queue, time
from pathlib import Path
import tkinter as tk
from tkinter import messagebox, simpledialog

ROOT = Path(__file__).resolve().parents[1]
CFG  = ROOT / "config.yaml"
HB   = ROOT / "logs" / "heartbeat.json"
LAST = ROOT / "last_session.json"

procs = []  # 起動中サブプロセスを記録

def run_async(cmd:list, stdout_q:queue.Queue=None):
    def _run():
        try:
            p = subprocess.Popen(cmd, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            procs.append(p)
            if stdout_q:
                for line in p.stdout:
                    stdout_q.put(line.rstrip())
            p.wait()
        except Exception as e:
            if stdout_q: stdout_q.put(f"[GUI] ERROR: {e}")
    t = threading.Thread(target=_run, daemon=True); t.start()

def stop_all():
    killed = 0
    for p in list(procs):
        if p.poll() is None:
            try: p.terminate(); killed += 1
            except: pass
    messagebox.showinfo("停止", f"停止要求を送信しました（{killed} プロセス）")

def load_last():
    if LAST.exists():
        try:
            return json.loads(LAST.read_text(encoding="utf-8")).get("urls", [])
        except: return []
    return []

def save_last(urls):
    LAST.write_text(json.dumps({"urls": urls}, ensure_ascii=False, indent=2), encoding="utf-8")

def diagnose():
    cmd = [sys.executable, "-m", "tools.diagnose"]
    outq = queue.Queue()
    run_async(cmd, outq)
    dlg = tk.Toplevel()
    dlg.title("ワンクリ診断")
    txt = tk.Text(dlg, width=80, height=20); txt.pack(padx=8, pady=8)
    def pump():
        try:
            while True:
                line = outq.get_nowait()
                txt.insert(tk.END, line + "\n"); txt.see(tk.END)
        except queue.Empty: pass
        dlg.after(100, pump)
    pump()

def start_monitor(urls):
    if not urls:
        messagebox.showwarning("監視", "URLがありません"); return
    # 監視＝API detector想定（後で実装）。今はダミーでorchestratorを起動。
    cmd = [sys.executable, "-m", "src.orchestrator", "--monitor"] + urls
    run_async(cmd)
    messagebox.showinfo("監視", "監視を開始しました（ダミー）。Resolver実装後に自動着火します。")

def record_now(url, duration=None):
    if not url: 
        messagebox.showwarning("録画", "URLを選択してください"); return
    cmd = [sys.executable, "-m", "src.orchestrator", "--immediate", url]
    if duration: cmd += ["--duration", str(duration)]
    run_async(cmd)

def test30s(url):
    record_now(url, duration=30)

def open_hb(label):
    label.after(500, lambda: refresh_hb(label))

def refresh_hb(label):
    try:
        if HB.exists():
            data = json.loads(HB.read_text(encoding="utf-8"))
            state = data.get("state","UNKNOWN")
            engine = data.get("engine","-")
            last_err = data.get("last_error","")
            label.config(text=f"状態:{state} エンジン:{engine} エラー:{last_err}")
    except: pass
    label.after(1000, lambda: refresh_hb(label))

def main():
    root = tk.Tk(); root.title("TwitCasting Recorder (簡易GUI)")
    urls = load_last()

    # 上部：URLリスト
    frame = tk.Frame(root); frame.pack(padx=8, pady=8, fill="x")
    lb = tk.Listbox(frame, height=6); lb.pack(side="left", fill="both", expand=True)
    for u in urls: lb.insert(tk.END, u)
    sb = tk.Scrollbar(frame, command=lb.yview); sb.pack(side="left", fill="y"); lb.config(yscrollcommand=sb.set)

    # 右側ボタン群
    btns = tk.Frame(frame); btns.pack(side="left", padx=8)
    def add_url():
        u = simpledialog.askstring("URL追加","https://twitcasting.tv/<screen_id> を入力")
        if u:
            lb.insert(tk.END, u); save_last(list(lb.get(0, tk.END)))
    def del_sel():
        sel = lb.curselection()
        if sel:
            lb.delete(sel[0]); save_last(list(lb.get(0, tk.END)))
    tk.Button(btns, text="URL追加", width=16, command=add_url).pack(pady=2)
    tk.Button(btns, text="選択削除", width=16, command=del_sel).pack(pady=2)

    # 下部コントロール
    ctrl = tk.Frame(root); ctrl.pack(padx=8, pady=6, fill="x")
    status = tk.Label(ctrl, text="状態: -"); status.pack(side="left")
    open_hb(status)

    def sel_url():
        sel = lb.curselection()
        return lb.get(sel[0]) if sel else None

    tk.Button(root, text="監視開始", width=16, command=lambda: start_monitor(list(lb.get(0, tk.END)))).pack(pady=2)
    tk.Button(root, text="録画開始（選択）", width=16, command=lambda: record_now(sel_url())).pack(pady=2)
    tk.Button(root, text="30秒テスト（選択）", width=16, command=lambda: test30s(sel_url())).pack(pady=2)
    tk.Button(root, text="ワンクリ診断", width=16, command=diagnose).pack(pady=2)
    tk.Button(root, text="停止（全て）", width=16, command=stop_all).pack(pady=8)

    root.protocol("WM_DELETE_WINDOW", lambda: (save_last(list(lb.get(0, tk.END))), root.destroy()))
    root.mainloop()

if __name__ == "__main__":
    main()
