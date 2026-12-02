"""QWWQ — Alpha 0.5
Игра на память + QWWQ DASH (чёрно-белый платформер с редактором уровней).
"""
import json
import math
import queue
import random
import socket
import threading
import time
import tkinter as tk
import tkinter.font as tkfont
from pathlib import Path

# ---------- Настройки ----------
VERSION = "Alpha 0.5"
WIN_W, WIN_H = 820, 500
HEADER_H = 46
VIEW_W, VIEW_H = WIN_W, WIN_H - HEADER_H

BG_MAIN = "#000000"
BG_CARD = "#0d0d0d"
BG_TOP = "#080808"
BG_BTN = "#141414"
WHITE = "#ffffff"
GRAY_LIGHT = "#cccccc"
GRAY_MID = "#666666"
GRAY_DARK = "#262626"
FONT = "Consolas"

# Dash
CELL = 40
GROUND_Y = VIEW_H - 80
PLAYER_X = 150
PLAYER_SIZE = 36
SPEED = 6
GRAVITY = 0.9
JUMP_V = -13.5
FPS_MS = 16

PORT = 50777  # порт игры по локалке
SAVE_FILE = Path.home() / ".qwwq" / "custom_level.json"

DEFAULT_LEVEL = [
    ["spike", 12, 0],
    ["saw", 18, 0],
    ["spike", 25, 0], ["spike", 26, 0],
    ["block", 33, 0], ["saw", 36, 1], ["block", 39, 0],
    ["saw", 46, 0], ["saw", 47, 2],
    ["block", 54, 0], ["block", 55, 0], ["spike", 55, 1],
    ["saw", 62, 0], ["spike", 68, 0], ["saw", 74, 1],
]


# ---------- Рисование объектов ----------
def draw_saw(canvas, cx, cy, r, angle_deg):
    pts = []
    teeth = 10
    for i in range(teeth * 2):
        rad = math.radians(angle_deg + i * (360 / (teeth * 2)))
        cr = (r + 5) if i % 2 == 0 else (r - 3)
        pts.extend([cx + math.cos(rad) * cr, cy + math.sin(rad) * cr])
    canvas.create_polygon(pts, fill=WHITE, outline=WHITE)
    canvas.create_oval(cx - r * .55, cy - r * .55, cx + r * .55, cy + r * .55,
                       fill=BG_MAIN, outline=WHITE, width=2)
    canvas.create_oval(cx - 3, cy - 3, cx + 3, cy + 3, fill=WHITE, outline="")


def draw_object(canvas, kind, x, y, angle=0):
    """x, y — левый верхний угол клетки."""
    if kind == "block":
        canvas.create_rectangle(x + 1, y + 1, x + CELL - 1, y + CELL - 1,
                                fill=GRAY_DARK, outline=WHITE, width=2)
        canvas.create_rectangle(x + 10, y + 10, x + CELL - 10, y + CELL - 10,
                                outline=GRAY_MID)
    elif kind == "spike":
        canvas.create_polygon(x + 3, y + CELL, x + CELL / 2, y + 4, x + CELL - 3, y + CELL,
                              fill=WHITE, outline=WHITE)
    elif kind == "saw":
        draw_saw(canvas, x + CELL / 2, y + CELL / 2, 16, angle)


def rects_overlap(a, b):
    return a[0] < b[2] and a[2] > b[0] and a[1] < b[3] and a[3] > b[1]


def circle_hits_rect(cx, cy, r, rect):
    nx = min(max(cx, rect[0]), rect[2])
    ny = min(max(cy, rect[1]), rect[3])
    return (cx - nx) ** 2 + (cy - ny) ** 2 < r * r


def digit_font(n):
    return 30 if n <= 24 else 22 if n <= 48 else 16 if n <= 80 else 12


def local_ip():
    for target in ("8.8.8.8", "10.255.255.255"):
        try:
            sk = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sk.connect((target, 80))
            ip = sk.getsockname()[0]
            sk.close()
            if not ip.startswith("127."):
                return ip
        except OSError:
            pass
    try:
        return socket.gethostbyname(socket.gethostname())
    except OSError:
        return "127.0.0.1"


class Net:
    # Простое TCP-соединение на двоих. Сообщения — JSON, по одному на строку.
    # Всё, что приходит из сети, кладётся в очередь q (её читает интерфейс).
    def __init__(self):
        self.q = queue.Queue()
        self.conn = None
        self.server = None
        self.closed = False

    def host(self):
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind(("", PORT))
        srv.listen(1)
        self.server = srv
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self):
        try:
            conn, _ = self.server.accept()
        except OSError:
            return
        self._attach(conn)

    def join(self, ip):
        threading.Thread(target=self._connect, args=(ip,), daemon=True).start()

    def _connect(self, ip):
        try:
            conn = socket.create_connection((ip, PORT), timeout=6)
        except OSError as e:
            self.q.put({"type": "error", "msg": str(e)})
            return
        self._attach(conn)

    def _attach(self, conn):
        conn.settimeout(None)
        try:
            conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        except OSError:
            pass
        self.conn = conn
        self.q.put({"type": "connected"})
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        buf = b""
        try:
            while True:
                data = self.conn.recv(4096)
                if not data:
                    break
                buf += data
                while b"\n" in buf:
                    line, buf = buf.split(b"\n", 1)
                    if line.strip():
                        self.q.put(json.loads(line.decode("utf-8")))
        except (OSError, ValueError):
            pass
        if not self.closed:
            self.q.put({"type": "disconnect"})

    def send(self, obj):
        if self.conn:
            try:
                self.conn.sendall((json.dumps(obj, ensure_ascii=False) + "\n").encode("utf-8"))
            except OSError:
                pass

    def close(self):
        self.closed = True
        for sk in (self.conn, self.server):
            if sk:
                try:
                    sk.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
                try:
                    sk.close()
                except OSError:
                    pass


# ---------- Приложение ----------
class App:
    def __init__(self):
        try:  # чёткий текст на Windows
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass

        self.root = tk.Tk()
        global FONT  # Consolas есть только на Windows — подбираем моно-шрифт
        fams = set(tkfont.families(self.root))
        FONT = next((f for f in ("Consolas", "DejaVu Sans Mono", "Liberation Mono",
                                 "Menlo", "Courier New") if f in fams), "Courier")
        self.root.title(f"QWWQ — {VERSION}")
        self.root.geometry(f"{WIN_W}x{WIN_H}")
        self.root.configure(bg=BG_MAIN)
        self.root.resizable(False, False)

        self.custom_level = self.load_level()
        self.jobs = []        # отложенные after()-задачи
        self.bound = []       # привязанные клавиши
        self.loop_job = None

        # память
        self.level = 1
        self.length = 2
        self.show_time = 3000
        self.secret = ""
        self.best_level = 1

        # своя игра / локалка
        self.cfg = {"digits": 5, "show": 3.0, "limit": 0, "rounds": 5}
        self.lan_cfg = {"digits": 6, "show": 3.0, "limit": 20, "rounds": 5}
        self.cs = {"round": 0, "score": 0, "times": []}
        self.lan = None
        self.net_job = None
        self.last_ip = ""
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)

        self.build_header()
        self.content = tk.Frame(self.root, bg=BG_MAIN)
        self.content.pack(fill="both", expand=True)
        self.show_intro()

    # ----- общее -----
    def build_header(self):
        header = tk.Frame(self.root, bg=BG_TOP, height=HEADER_H,
                          highlightbackground=GRAY_DARK, highlightthickness=1)
        header.pack(fill="x", side="top")
        header.pack_propagate(False)
        tk.Label(header, text="■ QWWQ", font=(FONT, 16, "bold"), fg=WHITE, bg=BG_TOP
                 ).pack(side="left", padx=16)
        tk.Label(header, text=f" {VERSION} ", font=(FONT, 10, "bold"), fg=BG_MAIN, bg=WHITE
                 ).pack(side="left", pady=12)
        self.status = tk.Label(header, text="SYSTEM READY", font=(FONT, 10), fg=GRAY_MID, bg=BG_TOP)
        self.status.pack(side="right", padx=16)

    def on_close(self):
        self.lan_close()
        self.root.destroy()

    def set_status(self, text, color=GRAY_LIGHT):
        self.status.config(text=text, fg=color)

    def after(self, ms, fn):
        self.jobs.append(self.root.after(ms, fn))

    def bind_key(self, seq, fn):
        self.root.bind(seq, fn)
        self.bound.append(seq)

    def clear_ui(self):
        for j in self.jobs:
            self.root.after_cancel(j)
        self.jobs.clear()
        if self.loop_job:
            self.root.after_cancel(self.loop_job)
            self.loop_job = None
        for seq in self.bound:
            self.root.unbind(seq)
        self.bound.clear()
        for w in self.content.winfo_children():
            w.destroy()

    def card(self, padx=40, pady=30, rely=0.5):
        f = tk.Frame(self.content, bg=BG_CARD, highlightbackground=WHITE,
                     highlightthickness=1, padx=padx, pady=pady)
        f.place(relx=0.5, rely=rely, anchor="center")
        return f

    def btn(self, parent, text, inverted, cmd, width=34):
        return tk.Button(parent, text=text, font=(FONT, 12, "bold"),
                         bg=WHITE if inverted else BG_BTN, fg=BG_MAIN if inverted else WHITE,
                         activebackground=GRAY_LIGHT, activeforeground=BG_MAIN,
                         relief="solid", bd=1, cursor="hand2", width=width, pady=8, command=cmd)

    def entry(self, parent, width):
        e = tk.Entry(parent, font=(FONT, 18, "bold"), justify="center", bg=BG_BTN, fg=WHITE,
                     insertbackground=WHITE, relief="solid", bd=1, width=width)
        e.pack(pady=10, ipady=6)
        e.focus()
        return e

    # ----- сохранение уровня -----
    def load_level(self):
        try:
            data = json.loads(SAVE_FILE.read_text(encoding="utf-8"))
            return [[str(k), int(c), int(r)] for k, c, r in data]
        except Exception:
            return [item[:] for item in DEFAULT_LEVEL]

    def save_level(self):
        try:
            SAVE_FILE.parent.mkdir(parents=True, exist_ok=True)
            SAVE_FILE.write_text(json.dumps(self.custom_level), encoding="utf-8")
        except OSError:
            pass

    # ================= ИГРА НА ПАМЯТЬ =================
    def show_intro(self):
        self.lan_close()
        self.level, self.length = 1, 2
        self.show_time = self.calc_time()
        self.clear_ui()
        self.set_status("MODE: MEMORY TRIAL", WHITE)

        card = self.card()
        tk.Label(card, text="Начать игру?\nНапиши \"да\":",
                 font=(FONT, 15, "bold"), fg=WHITE, bg=BG_CARD, justify="center").pack(pady=(0, 20))
        entry = self.entry(card, 18)
        hint = tk.Label(card, text="", font=(FONT, 10), fg=GRAY_MID, bg=BG_CARD)
        hint.pack()

        def check(_e=None):
            if entry.get().strip().lower() in ("да", "yes", "y", "д"):
                self.start_memory_round()
            else:
                hint.config(text="Я жду слово «да»...")

        entry.bind("<Return>", check)
        self.btn(card, "▶ НАЧАТЬ ИГРУ", True, check, 24).pack(pady=(15, 5))
        row = tk.Frame(card, bg=BG_CARD)
        row.pack(pady=(10, 0))
        for text, cmd in (("СВОЯ ИГРА", self.custom_setup), ("ПО ЛОКАЛКЕ", self.lan_menu),
                          ("QWWQ DASH", self.gd_menu)):
            self.btn(row, text, False, cmd, 14).pack(side="left", padx=4)

    def calc_time(self):
        return max(1200, 1000 + 400 * self.length - 60 * self.level)

    def start_memory_round(self):
        self.clear_ui()
        self.set_status(f"MEMORY LVL {self.level} | {self.show_time / 1000:.2f}s", WHITE)
        self.secret = "".join(str(random.randint(0, 9)) for _ in range(self.length))

        info = tk.Frame(self.content, bg=BG_CARD, highlightbackground=GRAY_DARK,
                        highlightthickness=1, padx=20, pady=8)
        info.pack(pady=20)
        tk.Label(info, text=f"УРОВЕНЬ {self.level}   |   ЦИФР: {self.length}   |   "
                            f"ВРЕМЯ: {self.show_time / 1000:.2f} СЕК   |   РЕКОРД: {self.best_level}",
                 font=(FONT, 11, "bold"), fg=GRAY_LIGHT, bg=BG_CARD).pack()

        box = tk.Frame(self.content, bg=BG_CARD, highlightbackground=WHITE,
                       highlightthickness=1, padx=30, pady=30)
        box.place(relx=0.5, rely=0.52, anchor="center")
        tk.Label(box, text=self.secret, font=(FONT, digit_font(len(self.secret)), "bold"),
                 fg=WHITE, bg=BG_CARD, wraplength=700).pack()
        self.after(self.show_time, self.ask_memory_answer)

    def ask_memory_answer(self):
        self.clear_ui()
        self.set_status("WAITING FOR INPUT...", GRAY_LIGHT)
        card = self.card()
        tk.Label(card, text="Введи число по памяти:", font=(FONT, 16, "bold"),
                 fg=WHITE, bg=BG_CARD).pack(pady=(0, 15))
        entry = self.entry(card, 28)

        def verify(_e=None):
            if entry.get().strip() == self.secret:
                self.level += 1
                self.best_level = max(self.best_level, self.level)
                self.length += 1
                self.show_time = self.calc_time()
                self.start_memory_round()
            else:
                self.play_kill_animation()

        entry.bind("<Return>", verify)
        self.btn(card, "ПОДТВЕРДИТЬ", True, verify, 22).pack(pady=15)

    def play_kill_animation(self):
        self.clear_ui()
        self.set_status("TERMINATED", WHITE)
        lbl = tk.Label(self.content, text="( o )   ( o )\n\nI see you...",
                       font=(FONT, 26, "bold"), fg=WHITE, bg=BG_MAIN)
        lbl.pack(expand=True, fill="both")
        self.after(1000, lambda: lbl.config(text="===> ( X ) ( X ) <===\n\n* SLASH *"))
        self.after(2000, lambda: lbl.config(
            text=f"Я ТЕБЯ ПОБЕДИЛ И РАСЧЛЕНИЛ!\n\nБыло: {self.secret}\nДавай в другую игру..."))
        self.after(4000, self.gd_menu)

    # ================= ОБЩИЕ ЭКРАНЫ ПАМЯТИ =================
    def spin_row(self, parent, text, value, lo, hi, inc, fmt=None):
        row = tk.Frame(parent, bg=BG_CARD)
        row.pack(fill="x", pady=5)
        tk.Label(row, text=text, font=(FONT, 12, "bold"), fg=WHITE, bg=BG_CARD,
                 anchor="w").pack(side="left", padx=(0, 20))
        var = tk.StringVar(value=str(value))
        opts = {"format": fmt} if fmt else {}
        tk.Spinbox(row, from_=lo, to=hi, increment=inc, textvariable=var, width=8,
                   font=(FONT, 14, "bold"), justify="center", bg=BG_BTN, fg=WHITE,
                   insertbackground=WHITE, buttonbackground=BG_BTN, relief="solid", bd=1,
                   **opts).pack(side="right")
        return var

    @staticmethod
    def num(var, lo, hi, default):
        try:
            v = float(str(var.get()).replace(",", "."))
        except ValueError:
            v = default
        return max(lo, min(hi, v))

    @staticmethod
    def rand_number(n):
        return "".join(random.choice("0123456789") for _ in range(n))

    def show_number(self, number, seconds, header, then):
        self.clear_ui()
        info = tk.Frame(self.content, bg=BG_CARD, highlightbackground=GRAY_DARK,
                        highlightthickness=1, padx=20, pady=8)
        info.pack(pady=20)
        tk.Label(info, text=header, font=(FONT, 11, "bold"), fg=GRAY_LIGHT, bg=BG_CARD).pack()
        box = tk.Frame(self.content, bg=BG_CARD, highlightbackground=WHITE,
                       highlightthickness=1, padx=30, pady=30)
        box.place(relx=0.5, rely=0.5, anchor="center")
        tk.Label(box, text=number, font=(FONT, digit_font(len(number)), "bold"),
                 fg=WHITE, bg=BG_CARD, wraplength=700).pack()
        bar = tk.Canvas(self.content, width=400, height=8, bg=BG_MAIN,
                        highlightthickness=1, highlightbackground=GRAY_DARK)
        bar.place(relx=0.5, rely=0.9, anchor="center")
        rect = bar.create_rectangle(0, 0, 400, 8, fill=WHITE, outline="")
        t0 = time.monotonic()

        def anim():
            frac = 1 - (time.monotonic() - t0) / seconds
            if frac <= 0:
                return
            bar.coords(rect, 0, 0, 400 * frac, 8)
            self.after(50, anim)

        anim()
        self.after(int(seconds * 1000), then)

    def ask_answer(self, limit, on_done):
        # limit — секунд на ответ (0 — без лимита). on_done(текст, секунд, вышло_время)
        self.clear_ui()
        self.set_status("WAITING FOR INPUT...", GRAY_LIGHT)
        card = self.card()
        tk.Label(card, text="Введи число по памяти:", font=(FONT, 16, "bold"),
                 fg=WHITE, bg=BG_CARD).pack(pady=(0, 15))
        entry = self.entry(card, 28)
        timer = tk.Label(card, text="", font=(FONT, 12, "bold"), fg=GRAY_LIGHT, bg=BG_CARD)
        timer.pack()
        t0 = time.monotonic()
        done = [False]

        def finish(timed_out=False):
            if done[0]:
                return
            done[0] = True
            on_done(entry.get().strip(), time.monotonic() - t0, timed_out)

        def tick():
            left = limit - (time.monotonic() - t0)
            if left <= 0:
                finish(True)
                return
            timer.config(text=f"⏱ {left:.1f} c")
            self.after(100, tick)

        entry.bind("<Return>", lambda e: finish())
        self.btn(card, "ПОДТВЕРДИТЬ", True, finish, 22).pack(pady=15)
        if limit > 0:
            tick()

    def message(self, text, back, back_text="НАЗАД"):
        self.clear_ui()
        card = self.card()
        tk.Label(card, text=text, font=(FONT, 14, "bold"), fg=WHITE, bg=BG_CARD,
                 justify="center", wraplength=600).pack(pady=(0, 20))
        self.btn(card, back_text, True, back, 22).pack()

    # ================= СВОЯ ИГРА =================
    def custom_setup(self):
        self.lan_close()
        self.clear_ui()
        self.set_status("MODE: CUSTOM", WHITE)
        c = self.cfg
        card = self.card(40, 24)
        tk.Label(card, text="СВОЯ ИГРА", font=(FONT, 22, "bold"), fg=WHITE, bg=BG_CARD).pack()
        tk.Label(card, text="Настрой число и время под себя", font=(FONT, 10),
                 fg=GRAY_MID, bg=BG_CARD).pack(pady=(2, 14))
        v_digits = self.spin_row(card, "Цифр в числе", c["digits"], 1, 100, 1)
        v_show = self.spin_row(card, "Время показа (сек)", c["show"], 0.2, 60, 0.5, "%.1f")
        v_limit = self.spin_row(card, "Время на ответ (сек, 0 — без лимита)", c["limit"], 0, 300, 1)
        v_rounds = self.spin_row(card, "Раундов", c["rounds"], 1, 50, 1)

        def go():
            self.cfg = {"digits": int(self.num(v_digits, 1, 100, 5)),
                        "show": round(self.num(v_show, 0.2, 60, 3), 2),
                        "limit": int(self.num(v_limit, 0, 300, 0)),
                        "rounds": int(self.num(v_rounds, 1, 50, 5))}
            self.custom_start()

        self.btn(card, "▶ СТАРТ", True, go, 24).pack(pady=(16, 4))
        self.btn(card, "НАЗАД", False, self.show_intro, 24).pack(pady=(4, 0))

    def custom_start(self):
        self.cs = {"round": 0, "score": 0, "times": []}
        self.custom_next()

    def custom_next(self):
        cs, c = self.cs, self.cfg
        cs["round"] += 1
        self.set_status(f"СВОЯ ИГРА • {cs['round']}/{c['rounds']} • счёт {cs['score']}", WHITE)
        self.secret = self.rand_number(c["digits"])
        header = (f"РАУНД {cs['round']}/{c['rounds']}   |   ЦИФР: {c['digits']}   |   "
                  f"ВРЕМЯ: {c['show']} СЕК")
        self.show_number(self.secret, c["show"], header,
                         lambda: self.ask_answer(c["limit"], self.custom_judge))

    def custom_judge(self, text, elapsed, timed_out):
        cs = self.cs
        ok = (not timed_out) and text == self.secret
        if ok:
            cs["score"] += 1
            cs["times"].append(elapsed)
        verdict = "ВЕРНО ✔" if ok else ("ВРЕМЯ ВЫШЛО ✘" if timed_out else "НЕВЕРНО ✘")
        detail = f"{elapsed:.2f} c" if ok else f"Было: {self.secret}"
        self.clear_ui()
        tk.Label(self.content, text=f"{verdict}\n\n{detail}", font=(FONT, 24, "bold"),
                 fg=WHITE, bg=BG_MAIN, wraplength=700).pack(expand=True, fill="both")
        nxt = self.custom_next if cs["round"] < self.cfg["rounds"] else self.custom_finish
        self.after(1500, nxt)

    def custom_finish(self):
        self.clear_ui()
        cs = self.cs
        self.set_status("СВОЯ ИГРА • ИТОГ", WHITE)
        card = self.card(45, 28)
        tk.Label(card, text="ИТОГ", font=(FONT, 24, "bold"), fg=WHITE, bg=BG_CARD).pack()
        avg = f"{sum(cs['times']) / len(cs['times']):.2f} c" if cs["times"] else "—"
        tk.Label(card, text=f"Верно: {cs['score']} из {self.cfg['rounds']}\nСреднее время ответа: {avg}",
                 font=(FONT, 14, "bold"), fg=GRAY_LIGHT, bg=BG_CARD, justify="center"
                 ).pack(pady=(10, 20))
        self.btn(card, "▶ ЕЩЁ РАЗ", True, self.custom_start, 26).pack(pady=5)
        self.btn(card, "НАСТРОЙКИ", False, self.custom_setup, 26).pack(pady=5)
        self.btn(card, "В МЕНЮ", False, self.show_intro, 26).pack(pady=5)

    # ================= ПО ЛОКАЛКЕ (дуэль на память) =================
    def lan_close(self):
        if self.net_job:
            self.root.after_cancel(self.net_job)
            self.net_job = None
        if self.lan:
            self.lan["net"].close()
            self.lan = None

    def lan_state(self, role, net, cfg, status=None):
        return {"role": role, "net": net, "cfg": cfg, "round": 0, "hs": 0, "cs": 0,
                "ans": {}, "over": False, "number": "", "status": status}

    def lan_start_poll(self):
        if self.net_job:
            self.root.after_cancel(self.net_job)
        self.net_job = self.root.after(50, self.lan_poll)

    def lan_poll(self):
        L = self.lan
        if not L:
            return
        try:
            while True:
                m = L["net"].q.get_nowait()
                self.lan_msg(m)
                if self.lan is not L:
                    return
        except queue.Empty:
            pass
        self.net_job = self.root.after(50, self.lan_poll)

    def lan_menu(self):
        self.lan_close()
        self.clear_ui()
        self.set_status("MODULE: LAN DUEL", WHITE)
        card = self.card(45, 30)
        tk.Label(card, text="ИГРА ПО ЛОКАЛКЕ", font=(FONT, 24, "bold"), fg=WHITE, bg=BG_CARD).pack()
        tk.Label(card, text="Дуэль на память для двоих: кто точнее и быстрее",
                 font=(FONT, 10), fg=GRAY_MID, bg=BG_CARD).pack(pady=(2, 22))
        self.btn(card, "СОЗДАТЬ ИГРУ (ХОСТ)", True, self.lan_host_setup).pack(pady=7)
        self.btn(card, "ПОДКЛЮЧИТЬСЯ К ДРУГУ", False, self.lan_join_screen).pack(pady=7)
        self.btn(card, "НАЗАД", False, self.show_intro).pack(pady=(14, 0))

    def lan_host_setup(self):
        self.clear_ui()
        self.set_status("LAN • НАСТРОЙКИ ХОСТА", WHITE)
        c = self.lan_cfg
        card = self.card(40, 24)
        tk.Label(card, text="СОЗДАТЬ ИГРУ", font=(FONT, 22, "bold"), fg=WHITE, bg=BG_CARD).pack()
        tk.Label(card, text="Эти настройки получит и второй игрок", font=(FONT, 10),
                 fg=GRAY_MID, bg=BG_CARD).pack(pady=(2, 14))
        v_digits = self.spin_row(card, "Цифр в числе", c["digits"], 1, 100, 1)
        v_show = self.spin_row(card, "Время показа (сек)", c["show"], 0.2, 60, 0.5, "%.1f")
        v_limit = self.spin_row(card, "Время на ответ (сек)", c["limit"], 5, 300, 5)
        v_rounds = self.spin_row(card, "Раундов", c["rounds"], 1, 50, 1)

        def go():
            self.lan_cfg = {"digits": int(self.num(v_digits, 1, 100, 6)),
                            "show": round(self.num(v_show, 0.2, 60, 3), 2),
                            "limit": int(self.num(v_limit, 5, 300, 20)),
                            "rounds": int(self.num(v_rounds, 1, 50, 5))}
            self.lan_host_wait()

        self.btn(card, "▶ СОЗДАТЬ", True, go, 24).pack(pady=(16, 4))
        self.btn(card, "НАЗАД", False, self.lan_menu, 24).pack(pady=(4, 0))

    def lan_host_wait(self):
        net = Net()
        try:
            net.host()
        except OSError as e:
            self.message(f"Не удалось открыть порт {PORT}:\n{e}", self.lan_menu)
            return
        self.lan = self.lan_state("host", net, dict(self.lan_cfg))
        self.clear_ui()
        self.set_status("LAN • ЖДЁМ ИГРОКА", WHITE)
        card = self.card()
        tk.Label(card, text="Ждём второго игрока...", font=(FONT, 16, "bold"),
                 fg=WHITE, bg=BG_CARD).pack(pady=(0, 14))
        tk.Label(card, text=f"Пусть он введёт этот IP:\n\n{local_ip()}", font=(FONT, 20, "bold"),
                 fg=WHITE, bg=BG_CARD, justify="center").pack()
        tk.Label(card, text=f"(порт {PORT}; вы должны быть в одной Wi-Fi/LAN сети)",
                 font=(FONT, 10), fg=GRAY_MID, bg=BG_CARD).pack(pady=(10, 20))
        self.btn(card, "ОТМЕНА", False, self.lan_menu, 20).pack()
        self.lan_start_poll()

    def lan_join_screen(self):
        self.clear_ui()
        self.set_status("LAN • ПОДКЛЮЧЕНИЕ", WHITE)
        card = self.card()
        tk.Label(card, text="Введи IP хоста\n(его видно на экране у создателя игры):",
                 font=(FONT, 14, "bold"), fg=WHITE, bg=BG_CARD, justify="center").pack(pady=(0, 10))
        entry = self.entry(card, 20)
        entry.insert(0, self.last_ip)
        msg = tk.Label(card, text="", font=(FONT, 10), fg=GRAY_MID, bg=BG_CARD, wraplength=420)
        msg.pack()

        def go(_e=None):
            ip = entry.get().strip()
            if not ip:
                return
            self.last_ip = ip
            self.lan_close()
            net = Net()
            net.join(ip)
            self.lan = self.lan_state("client", net, dict(self.lan_cfg), status=msg)
            msg.config(text="Подключаемся...", fg=GRAY_LIGHT)
            self.lan_start_poll()

        entry.bind("<Return>", go)
        self.btn(card, "ПОДКЛЮЧИТЬСЯ", True, go, 22).pack(pady=(12, 4))
        self.btn(card, "НАЗАД", False, self.lan_menu, 22).pack(pady=4)

    def lan_wait(self, text):
        self.clear_ui()
        tk.Label(self.content, text=text, font=(FONT, 20, "bold"), fg=WHITE, bg=BG_MAIN,
                 justify="center").pack(expand=True, fill="both")

    def lan_msg(self, m):
        L, t = self.lan, m.get("type")
        if t == "error":
            st = L.get("status")
            if st is not None and st.winfo_exists():
                st.config(text=f"Не удалось подключиться:\n{m.get('msg', '')}", fg=WHITE)
            self.lan_close()
        elif t == "disconnect":
            if not L["over"]:
                self.message("Соперник отключился.", self.lan_menu)
        elif t == "connected":
            if L["role"] == "host":
                L["net"].send({"type": "start", "cfg": L["cfg"]})
                self.lan_wait("Игрок подключился!\nНачинаем...")
                self.after(1500, self.lan_host_round)
            else:
                self.lan_wait("Подключено!\nЖдём старт игры...")
        elif t == "start":
            L["cfg"] = m["cfg"]
            self.lan_wait("Игра начинается...")
        elif t == "round":
            L["round"], L["number"] = m["r"], m["number"]
            self.lan_show_round()
        elif t == "answer" and L["role"] == "host":
            L["ans"]["client"] = m
            self.lan_try_resolve()
        elif t == "result":
            self.lan_show_result(m)

    def lan_host_round(self):
        L = self.lan
        if not L:
            return
        L["round"] += 1
        L["number"] = self.rand_number(L["cfg"]["digits"])
        L["ans"] = {}
        L["net"].send({"type": "round", "r": L["round"], "number": L["number"]})
        self.lan_show_round()

    def lan_show_round(self):
        L = self.lan
        c = L["cfg"]
        self.set_status(f"LAN • раунд {L['round']}/{c['rounds']}", WHITE)
        header = (f"РАУНД {L['round']}/{c['rounds']}   |   ЦИФР: {c['digits']}   |   "
                  f"ВРЕМЯ: {c['show']} СЕК")
        self.show_number(L["number"], c["show"], header,
                         lambda: self.ask_answer(c["limit"], self.lan_submit))

    def lan_submit(self, text, elapsed, timed_out):
        L = self.lan
        if not L:
            return
        payload = {"type": "answer", "text": "" if timed_out else text, "t": elapsed}
        if L["role"] == "host":
            L["ans"]["host"] = payload
        else:
            L["net"].send(payload)
        self.lan_wait("Ответ отправлен.\nЖдём соперника...")
        if L["role"] == "host":
            self.lan_try_resolve()

    def lan_try_resolve(self):
        L = self.lan
        a = L["ans"]
        if "host" not in a or "client" not in a:
            return
        n = L["number"]
        h, c = a["host"], a["client"]
        hok, cok = h["text"] == n, c["text"] == n
        if hok and cok:
            w = "host" if h["t"] <= c["t"] else "client"
        elif hok:
            w = "host"
        elif cok:
            w = "client"
        else:
            w = "none"
        if w == "host":
            L["hs"] += 1
        elif w == "client":
            L["cs"] += 1
        res = {"type": "result", "r": L["round"], "number": n, "hok": hok, "cok": cok,
               "ht": round(h["t"], 2), "ct": round(c["t"], 2), "winner": w,
               "hs": L["hs"], "cs": L["cs"], "last": L["round"] >= L["cfg"]["rounds"]}
        L["net"].send(res)
        self.lan_show_result(res)

    def lan_show_result(self, res):
        L = self.lan
        host = L["role"] == "host"
        mine = "host" if host else "client"
        me_ok, op_ok = (res["hok"], res["cok"]) if host else (res["cok"], res["hok"])
        me_t, op_t = (res["ht"], res["ct"]) if host else (res["ct"], res["ht"])
        me_s, op_s = (res["hs"], res["cs"]) if host else (res["cs"], res["hs"])
        if res["winner"] == "none":
            head = "НИКТО НЕ УГАДАЛ"
        elif res["winner"] == mine:
            head = "РАУНД ТВОЙ ✔"
        else:
            head = "РАУНД СОПЕРНИКА ✘"

        def fmt(ok, t):
            return f"✔ {t:.2f} c" if ok else "✘ мимо"

        self.clear_ui()
        self.set_status(f"LAN • счёт {me_s} : {op_s}", WHITE)
        card = self.card()
        tk.Label(card, text=head, font=(FONT, 22, "bold"), fg=WHITE, bg=BG_CARD).pack()
        tk.Label(card, text=f"Было: {res['number']}", font=(FONT, 12), fg=GRAY_MID, bg=BG_CARD,
                 wraplength=600).pack(pady=(8, 12))
        tk.Label(card, text=f"ТЫ: {fmt(me_ok, me_t)}\nСОПЕРНИК: {fmt(op_ok, op_t)}",
                 font=(FONT, 16, "bold"), fg=GRAY_LIGHT, bg=BG_CARD, justify="left").pack()
        tk.Label(card, text=f"СЧЁТ  {me_s} : {op_s}", font=(FONT, 18, "bold"),
                 fg=WHITE, bg=BG_CARD).pack(pady=(14, 0))
        if res["last"]:
            L["over"] = True
            self.after(3500, lambda: self.lan_final(me_s, op_s))
        elif host:
            self.after(3500, self.lan_host_round)

    def lan_final(self, me, op):
        self.clear_ui()
        self.set_status("LAN • ИГРА ОКОНЧЕНА", WHITE)
        title = "ПОБЕДА!" if me > op else ("ПОРАЖЕНИЕ" if me < op else "НИЧЬЯ")
        card = self.card(45, 30)
        tk.Label(card, text=title, font=(FONT, 28, "bold"), fg=WHITE, bg=BG_CARD).pack()
        tk.Label(card, text=f"Итоговый счёт  {me} : {op}", font=(FONT, 16, "bold"),
                 fg=GRAY_LIGHT, bg=BG_CARD).pack(pady=(10, 20))
        self.btn(card, "В МЕНЮ ЛОКАЛКИ", True, self.lan_menu, 26).pack()

    # ================= QWWQ DASH =================
    def gd_menu(self):
        self.clear_ui()
        self.set_status("MODULE: QWWQ DASH", WHITE)
        card = self.card(45, 30)
        tk.Label(card, text="QWWQ DASH", font=(FONT, 26, "bold"), fg=WHITE, bg=BG_CARD).pack()
        tk.Label(card, text=f"Версия {VERSION} • Пилы, шипы и кастомные уровни",
                 font=(FONT, 10), fg=GRAY_MID, bg=BG_CARD).pack(pady=(2, 22))
        self.btn(card, "▶ ИГРАТЬ: СТАНДАРТНЫЙ УРОВЕНЬ", True,
                 lambda: self.start_gd(DEFAULT_LEVEL, self.gd_menu)).pack(pady=7)
        self.btn(card, "▶ ИГРАТЬ: МОЙ КАСТОМНЫЙ УРОВЕНЬ", False,
                 lambda: self.start_gd(self.custom_level, self.gd_menu)).pack(pady=7)
        self.btn(card, "🛠 СТРОИТЕЛЬСТВО (РЕДАКТОР)", False, self.open_editor).pack(pady=7)
        self.btn(card, "↺ ВЕРНУТЬСЯ В ИГРУ НА ПАМЯТЬ", False, self.show_intro).pack(pady=(14, 0))

    def start_gd(self, level_data, back):
        self.clear_ui()
        self.set_status("SPACE / ЛКМ — прыжок • R — рестарт • ESC — выход", WHITE)
        self.gd_data = [tuple(o) for o in level_data]
        self.gd_back = back
        self.gd_end = (max((o[1] for o in self.gd_data), default=10) + 10) * CELL
        self.attempt = 1
        self.canvas = tk.Canvas(self.content, width=VIEW_W, height=VIEW_H, bg=BG_MAIN,
                                highlightthickness=0)
        self.canvas.pack()
        self.held = False

        rel_job = [None]

        def press(_e=None):
            # на Linux (X11) автоповтор шлёт release+press — гасим ложные отпускания
            if rel_job[0]:
                self.root.after_cancel(rel_job[0])
                rel_job[0] = None
            self.held = True

        def do_release():
            self.held = False
            rel_job[0] = None

        def release(_e=None):
            rel_job[0] = self.root.after(40, do_release)

        for seq in ("<space>", "<Up>", "<w>", "<W>"):
            self.bind_key(seq, press)
        for seq in ("<KeyRelease-space>", "<KeyRelease-Up>", "<KeyRelease-w>", "<KeyRelease-W>"):
            self.bind_key(seq, release)
        self.bind_key("<ButtonPress-1>", press)
        self.bind_key("<ButtonRelease-1>", release)
        self.bind_key("<r>", lambda e: self.gd_reset(count=False))
        self.bind_key("<R>", lambda e: self.gd_reset(count=False))
        self.bind_key("<Escape>", lambda e: self.gd_back())
        self.gd_reset(count=False)
        self.loop_job = self.root.after(FPS_MS, self.gd_tick)

    def gd_reset(self, count=True):
        if count:
            self.attempt += 1
        self.scroll = 0.0
        self.py = float(GROUND_Y - PLAYER_SIZE)
        self.vy = 0.0
        self.angle = 0.0
        self.on_ground = True
        self.dead = 0          # >0 — таймер анимации смерти
        self.particles = []
        self.won = 0
        self.saw_angle = 0

    def gd_die(self):
        px = PLAYER_X + PLAYER_SIZE / 2
        py = self.py + PLAYER_SIZE / 2
        self.particles = [[px, py, random.uniform(-7, 7), random.uniform(-10, 3)] for _ in range(24)]
        self.dead = 40

    def gd_physics(self):
        self.scroll += SPEED
        wx = self.scroll + PLAYER_X
        if self.held and self.on_ground:
            self.vy = JUMP_V
            self.on_ground = False
        prev_bottom = self.py + PLAYER_SIZE
        self.vy += GRAVITY
        self.py += self.vy
        self.on_ground = False

        if self.py + PLAYER_SIZE >= GROUND_Y:
            self.py = GROUND_Y - PLAYER_SIZE
            self.vy = 0
            self.on_ground = True

        body = (wx, self.py, wx + PLAYER_SIZE, self.py + PLAYER_SIZE)
        hurt = (wx + 4, self.py + 4, wx + PLAYER_SIZE - 4, self.py + PLAYER_SIZE - 4)
        for kind, col, row in self.gd_data:
            ox = col * CELL
            if ox > wx + CELL * 2 or ox < wx - CELL * 2:
                continue
            oy = GROUND_Y - (row + 1) * CELL
            if kind == "block":
                cell = (ox, oy, ox + CELL, oy + CELL)
                if rects_overlap(body, cell):
                    if self.vy >= 0 and prev_bottom <= oy + 1:
                        self.py = oy - PLAYER_SIZE
                        self.vy = 0
                        self.on_ground = True
                        body = (wx, self.py, wx + PLAYER_SIZE, self.py + PLAYER_SIZE)
                    else:
                        return self.gd_die()
            elif kind == "spike":
                if rects_overlap(hurt, (ox + 12, oy + 14, ox + CELL - 12, oy + CELL)):
                    return self.gd_die()
            elif kind == "saw":
                if circle_hits_rect(ox + CELL / 2, oy + CELL / 2, 15, hurt):
                    return self.gd_die()

        if self.on_ground:
            self.angle = round(self.angle / 90) * 90
        else:
            self.angle += 6
        if wx > self.gd_end:
            self.won = 90

    def gd_tick(self):
        self.saw_angle = (self.saw_angle + 8) % 360
        if self.won:
            self.won -= 1
            if self.won == 0:
                return self.gd_back()
        elif self.dead:
            self.dead -= 1
            for p in self.particles:
                p[0] += p[2]
                p[1] += p[3]
                p[3] += 0.6
            if self.dead == 0:
                self.gd_reset()
        else:
            self.gd_physics()
        self.gd_draw()
        self.loop_job = self.root.after(FPS_MS, self.gd_tick)

    def gd_draw(self):
        c = self.canvas
        c.delete("all")
        # фон: вертикальные линии
        off = -(self.scroll % CELL)
        for i in range(VIEW_W // CELL + 2):
            x = off + i * CELL
            c.create_line(x, 0, x, GROUND_Y, fill="#0f0f0f")
        # земля
        c.create_rectangle(0, GROUND_Y, VIEW_W, VIEW_H, fill=BG_CARD, outline="")
        c.create_line(0, GROUND_Y, VIEW_W, GROUND_Y, fill=WHITE, width=2)
        # объекты
        for kind, col, row in self.gd_data:
            sx = col * CELL - self.scroll
            if -CELL < sx < VIEW_W:
                draw_object(c, kind, sx, GROUND_Y - (row + 1) * CELL, self.saw_angle)
        # финиш
        fx = self.gd_end - self.scroll
        if fx < VIEW_W:
            c.create_line(fx, 0, fx, GROUND_Y, fill=WHITE, width=3, dash=(8, 6))
        # игрок / частицы
        if self.dead:
            for x, y, _, _ in self.particles:
                c.create_rectangle(x - 4, y - 4, x + 4, y + 4, fill=WHITE, outline="")
        else:
            cx = PLAYER_X + PLAYER_SIZE / 2
            cy = self.py + PLAYER_SIZE / 2
            for size, fill in ((PLAYER_SIZE / 2, WHITE), (PLAYER_SIZE / 5, BG_MAIN)):
                pts = []
                for k in range(4):
                    a = math.radians(self.angle + 45 + 90 * k)
                    pts += [cx + math.cos(a) * size * 1.414, cy + math.sin(a) * size * 1.414]
                c.create_polygon(pts, fill=fill, outline=WHITE)
        # HUD
        progress = min(1.0, (self.scroll + PLAYER_X) / self.gd_end)
        c.create_rectangle(20, 14, VIEW_W - 20, 24, outline=GRAY_MID)
        c.create_rectangle(20, 14, 20 + (VIEW_W - 40) * progress, 24, fill=WHITE, outline="")
        c.create_text(VIEW_W - 20, 40, anchor="e", fill=GRAY_LIGHT, font=(FONT, 11, "bold"),
                      text=f"ПОПЫТКА {self.attempt}  •  {int(progress * 100)}%")
        if self.won:
            c.create_text(VIEW_W / 2, VIEW_H / 2 - 40, fill=WHITE, font=(FONT, 28, "bold"),
                          text="УРОВЕНЬ ПРОЙДЕН!")

    # ================= РЕДАКТОР =================
    def open_editor(self):
        self.clear_ui()
        self.set_status("EDITOR MODE // CLICK TO BUILD", WHITE)
        ROWS, COLS = 7, 110
        tool = tk.StringVar(value="saw")

        bar = tk.Frame(self.content, bg=BG_CARD, pady=8, padx=10,
                       highlightbackground=GRAY_DARK, highlightthickness=1)
        bar.pack(fill="x")
        for label, val in (("⚙ Пила", "saw"), ("▲ Шип", "spike"), ("■ Блок", "block"), ("✖ Ластик", "erase")):
            tk.Radiobutton(bar, text=label, variable=tool, value=val, indicatoron=0,
                           font=(FONT, 11, "bold"), bg="#1a1a1a", fg=WHITE, selectcolor=GRAY_MID,
                           activebackground=GRAY_LIGHT, activeforeground=BG_MAIN,
                           relief="solid", bd=1, padx=10, pady=4, cursor="hand2"
                           ).pack(side="left", padx=4)

        def clear_all():
            self.custom_level.clear()
            self.save_level()
            redraw()

        def reset_default():
            self.custom_level[:] = [o[:] for o in DEFAULT_LEVEL]
            self.save_level()
            redraw()

        def small(text, cmd, side):
            tk.Button(bar, text=text, font=(FONT, 10, "bold"), bg=BG_BTN, fg=GRAY_LIGHT,
                      relief="solid", bd=1, padx=10, pady=5, cursor="hand2", command=cmd
                      ).pack(side=side, padx=4)

        small("Очистить", clear_all, "left")
        small("Стандартный", reset_default, "left")
        tk.Button(bar, text="▶ ТЕСТ УРОВНЯ", font=(FONT, 11, "bold"), bg=WHITE, fg=BG_MAIN,
                  relief="solid", bd=1, padx=12, pady=4, cursor="hand2",
                  command=lambda: self.start_gd(self.custom_level, self.open_editor)
                  ).pack(side="right", padx=4)
        small("В меню", self.gd_menu, "right")

        tk.Label(self.content, text="ЛКМ — ставить • ПКМ тащить / колёсико / ← → / A D — двигать уровень • "
                                    "сохраняется автоматически",
                 font=(FONT, 9), fg=GRAY_MID, bg=BG_MAIN).pack(pady=3)

        frame = tk.Frame(self.content, bg=BG_MAIN)
        frame.pack(fill="x", padx=12, pady=(0, 10))
        canvas = tk.Canvas(frame, bg="#050505", height=ROWS * CELL,
                           scrollregion=(0, 0, COLS * CELL, ROWS * CELL),
                           xscrollincrement=CELL,
                           highlightthickness=1, highlightbackground=GRAY_DARK)
        hbar = tk.Scrollbar(frame, orient="horizontal", command=canvas.xview)
        canvas.configure(xscrollcommand=hbar.set)
        hbar.pack(side="bottom", fill="x")
        canvas.pack(fill="x")

        def redraw():
            canvas.delete("all")
            for c in range(COLS + 1):
                canvas.create_line(c * CELL, 0, c * CELL, ROWS * CELL,
                                   fill="#242424" if c % 5 == 0 else "#121212")
                if c % 5 == 0:
                    canvas.create_text(c * CELL + 12, 10, text=str(c), fill=GRAY_MID, font=(FONT, 8))
            for r in range(ROWS + 1):
                canvas.create_line(0, r * CELL, COLS * CELL, r * CELL, fill="#121212")
            canvas.create_line(0, ROWS * CELL - 1, COLS * CELL, ROWS * CELL - 1, fill=WHITE, width=2)
            for kind, col, row in self.custom_level:
                draw_object(canvas, kind, col * CELL, (ROWS - 1 - row) * CELL)

        last = [None]

        def paint(e):
            col = int(canvas.canvasx(e.x) // CELL)
            row = ROWS - 1 - int(canvas.canvasy(e.y) // CELL)
            if not (0 <= col < COLS and 0 <= row < ROWS) or last[0] == (col, row):
                return
            last[0] = (col, row)
            self.custom_level[:] = [o for o in self.custom_level if not (o[1] == col and o[2] == row)]
            if tool.get() != "erase":
                self.custom_level.append([tool.get(), col, row])
            redraw()

        def finish(_e=None):
            last[0] = None
            self.save_level()

        canvas.bind("<Button-1>", paint)
        canvas.bind("<B1-Motion>", paint)
        canvas.bind("<ButtonRelease-1>", finish)

        # --- перемещение по уровню ---
        def pan(units):
            canvas.xview_scroll(units, "units")

        canvas.bind("<MouseWheel>", lambda e: pan(-3 if e.delta > 0 else 3))   # Windows / macOS
        canvas.bind("<Button-4>", lambda e: pan(-3))                           # Linux
        canvas.bind("<Button-5>", lambda e: pan(3))
        canvas.bind("<ButtonPress-3>", lambda e: canvas.scan_mark(e.x, 0))     # ПКМ — тащить
        canvas.bind("<B3-Motion>", lambda e: canvas.scan_dragto(e.x, 0, gain=1))
        canvas.bind("<ButtonPress-2>", lambda e: canvas.scan_mark(e.x, 0))     # СКМ — тащить
        canvas.bind("<B2-Motion>", lambda e: canvas.scan_dragto(e.x, 0, gain=1))
        for seq in ("<Left>", "<a>", "<A>"):
            self.bind_key(seq, lambda e: pan(-3))
        for seq in ("<Right>", "<d>", "<D>"):
            self.bind_key(seq, lambda e: pan(3))
        redraw()

    def run(self):
        self.root.mainloop()


if __name__ == "__main__":
    App().run()
