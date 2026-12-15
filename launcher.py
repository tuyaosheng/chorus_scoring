"""
launcher.py — 比赛评分系统 图形化控制台
功能：启动/停止 Flask 服务、打开管理后台、显示运行日志
"""
import sys
import os
import threading
import webbrowser
import time
import tkinter as tk
from tkinter import messagebox

# ── PyInstaller 冻结路径处理 ───────────────────────────────────────────
if getattr(sys, 'frozen', False):
    _bundle_dir = sys._MEIPASS                       # 解压到临时目录（templates/static）
    BASE_DIR    = os.path.dirname(sys.executable)    # exe 所在目录（db/uploads 持久化）
else:
    _bundle_dir = os.path.dirname(os.path.abspath(__file__))
    BASE_DIR    = _bundle_dir

# 把 bundle 目录加入模块搜索路径，让 import app 能找到 app.py
if _bundle_dir not in sys.path:
    sys.path.insert(0, _bundle_dir)

# 把路径信息传给 app.py
os.environ['CHORUS_BASE_DIR']    = BASE_DIR
os.environ['CHORUS_BUNDLE_DIR']  = _bundle_dir

# ── 导入 Flask app（会执行模块级初始化，不会调用 app.run）─────────────
import app as flask_module


# ── Werkzeug 可控服务线程 ──────────────────────────────────────────────
from werkzeug.serving import make_server

class _ServerThread(threading.Thread):
    def __init__(self, flask_app, host: str, port: int):
        super().__init__(daemon=True, name="flask-server")
        self._srv = make_server(host, port, flask_app)

    def run(self):
        self._srv.serve_forever()

    def stop(self):
        self._srv.shutdown()


# ── GUI ────────────────────────────────────────────────────────────────
class LauncherApp:
    _WIN_W, _WIN_H = 500, 400
    _DEFAULT_PORT  = 5000

    # 颜色常量
    _C_GREEN  = "#2e7d32"
    _C_RED    = "#c62828"
    _C_BTN_START = "#43a047"
    _C_BTN_STOP  = "#e53935"
    _C_BTN_OPEN  = "#1e88e5"
    _C_BTN_DIS   = "#bdbdbd"
    _C_LOG_BG    = "#f5f5f5"

    def __init__(self):
        self._server: _ServerThread | None = None

        self.root = tk.Tk()
        self.root.title("比赛评分系统  控制台")
        self.root.geometry(f"{self._WIN_W}x{self._WIN_H}")
        self.root.resizable(False, False)
        self.root.configure(bg="#ffffff")

        self._build_ui()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    # ── 构建界面 ────────────────────────────────────────────────────────
    def _build_ui(self):
        root = self.root

        # ── 标题区 ──────────────────────────────────────────────────────
        header = tk.Frame(root, bg="#1a237e", height=70)
        header.pack(fill=tk.X)
        tk.Label(header, text="比赛评分系统", font=("微软雅黑", 18, "bold"),
                 fg="#ffffff", bg="#1a237e").pack(pady=(10, 0))
        tk.Label(header, text="服务控制台", font=("微软雅黑", 9),
                 fg="#90caf9", bg="#1a237e").pack()

        # ── 状态栏 ──────────────────────────────────────────────────────
        sf = tk.Frame(root, bg="#ffffff", pady=14)
        sf.pack(fill=tk.X, padx=24)

        # 状态
        tk.Label(sf, text="服务状态：", font=("微软雅黑", 11), bg="#ffffff").grid(
            row=0, column=0, sticky="w")
        self._status_var = tk.StringVar(value="已停止")
        self._status_lbl = tk.Label(sf, textvariable=self._status_var,
                                    font=("微软雅黑", 11, "bold"),
                                    fg=self._C_RED, bg="#ffffff")
        self._status_lbl.grid(row=0, column=1, sticky="w")

        # 端口
        tk.Label(sf, text="端  口：", font=("微软雅黑", 11), bg="#ffffff").grid(
            row=1, column=0, sticky="w", pady=(8, 0))
        self._port_var = tk.StringVar(value=str(self._DEFAULT_PORT))
        self._port_entry = tk.Entry(sf, textvariable=self._port_var,
                                    width=7, font=("微软雅黑", 10),
                                    relief=tk.SOLID, bd=1)
        self._port_entry.grid(row=1, column=1, sticky="w", pady=(8, 0))

        # 访问地址
        tk.Label(sf, text="访问地址：", font=("微软雅黑", 11), bg="#ffffff").grid(
            row=2, column=0, sticky="w", pady=(6, 0))
        self._url_var = tk.StringVar(value="—")
        self._url_lbl = tk.Label(sf, textvariable=self._url_var,
                                 font=("微软雅黑", 10), fg="#1565c0",
                                 bg="#ffffff", cursor="hand2")
        self._url_lbl.grid(row=2, column=1, sticky="w", pady=(6, 0))
        self._url_lbl.bind("<Button-1>", lambda e: self._open_home())

        # ── 按钮区 ──────────────────────────────────────────────────────
        bf = tk.Frame(root, bg="#ffffff")
        bf.pack(pady=8)

        self._btn_start = self._make_btn(bf, "▶  启动服务", self._C_BTN_START, self._start)
        self._btn_start.grid(row=0, column=0, padx=8)

        self._btn_stop = self._make_btn(bf, "■  停止服务", self._C_BTN_STOP, self._stop,
                                        disabled=True)
        self._btn_stop.grid(row=0, column=1, padx=8)

        self._btn_open = self._make_btn(bf, "打开管理后台", self._C_BTN_OPEN, self._open_admin,
                                        disabled=True)
        self._btn_open.grid(row=0, column=2, padx=8)

        # ── 日志区 ──────────────────────────────────────────────────────
        lf = tk.LabelFrame(root, text=" 运行日志 ", font=("微软雅黑", 9),
                           bg="#ffffff", padx=4, pady=4)
        lf.pack(fill=tk.BOTH, expand=True, padx=14, pady=(4, 14))

        self._log = tk.Text(lf, font=("Consolas", 9), state=tk.DISABLED,
                            bg=self._C_LOG_BG, relief=tk.FLAT, wrap=tk.WORD)
        sb = tk.Scrollbar(lf, command=self._log.yview)
        self._log.configure(yscrollcommand=sb.set)
        self._log.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        sb.pack(side=tk.RIGHT, fill=tk.Y)

    def _make_btn(self, parent, text, color, cmd, disabled=False):
        btn = tk.Button(parent, text=text, width=12, height=2,
                        font=("微软雅黑", 10), bg=color, fg="#ffffff",
                        activebackground=color, activeforeground="#ffffff",
                        relief=tk.FLAT, bd=0, cursor="hand2",
                        disabledforeground="#ffffff",
                        command=cmd)
        if disabled:
            btn.configure(state=tk.DISABLED, bg=self._C_BTN_DIS)
        return btn

    # ── 日志写入 ────────────────────────────────────────────────────────
    def _log_write(self, msg: str):
        ts = time.strftime("%H:%M:%S")
        self._log.configure(state=tk.NORMAL)
        self._log.insert(tk.END, f"[{ts}] {msg}\n")
        self._log.see(tk.END)
        self._log.configure(state=tk.DISABLED)

    # ── 按钮状态切换 ────────────────────────────────────────────────────
    def _set_running(self, running: bool):
        if running:
            self._status_var.set("运行中  ●")
            self._status_lbl.configure(fg=self._C_GREEN)
            self._port_entry.configure(state=tk.DISABLED)
            self._btn_start.configure(state=tk.DISABLED, bg=self._C_BTN_DIS)
            self._btn_stop.configure(state=tk.NORMAL,   bg=self._C_BTN_STOP)
            self._btn_open.configure(state=tk.NORMAL,   bg=self._C_BTN_OPEN)
        else:
            self._status_var.set("已停止")
            self._status_lbl.configure(fg=self._C_RED)
            self._url_var.set("—")
            self._port_entry.configure(state=tk.NORMAL)
            self._btn_start.configure(state=tk.NORMAL,    bg=self._C_BTN_START)
            self._btn_stop.configure(state=tk.DISABLED,   bg=self._C_BTN_DIS)
            self._btn_open.configure(state=tk.DISABLED,   bg=self._C_BTN_DIS)

    # ── 动作 ────────────────────────────────────────────────────────────
    def _start(self):
        try:
            port = int(self._port_var.get())
            if not (1024 <= port <= 65535):
                raise ValueError
        except ValueError:
            messagebox.showerror("错误", "端口号须为 1024–65535 之间的整数")
            return

        try:
            self._server = _ServerThread(flask_module.app, "0.0.0.0", port)
            self._server.start()
        except OSError as e:
            messagebox.showerror("启动失败", f"无法监听端口 {port}：\n{e}")
            self._server = None
            return

        url = f"http://127.0.0.1:{port}"
        self._url_var.set(url)
        self._set_running(True)
        self._log_write(f"服务已启动  →  {url}")
        self._log_write(f"管理后台   →  {url}/admin")

    def _stop(self):
        if not self._server:
            return
        # shutdown() 是阻塞调用，放到后台线程，避免 tkinter 主循环卡死
        srv, self._server = self._server, None
        threading.Thread(target=srv.stop, daemon=True, name="flask-shutdown").start()
        self._set_running(False)
        self._log_write("服务已停止")

    def _current_url(self) -> str:
        port = self._port_var.get()
        return f"http://127.0.0.1:{port}"

    def _open_admin(self):
        url = self._current_url() + "/admin"
        webbrowser.open(url)
        self._log_write(f"浏览器已打开  →  {url}")

    def _open_home(self):
        """点击访问地址标签打开首页"""
        if self._server:
            webbrowser.open(self._current_url())

    def _on_close(self):
        if self._server:
            if not messagebox.askyesno("确认退出", "服务正在运行，确定要停止并退出吗？"):
                return
            self._stop()
        self.root.destroy()

    # ── 运行 ────────────────────────────────────────────────────────────
    def run(self):
        self._log_write("控制台就绪，点击「启动服务」开始运行")
        self.root.mainloop()


if __name__ == "__main__":
    LauncherApp().run()
