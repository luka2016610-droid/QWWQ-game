"""QWWQ — Alpha 0.1
Игра на память + QWWQ DASH (чёрно-белый платформер с редактором уровней).
"""
import json
import math
import random
import tkinter as tk
from pathlib import Path

# ---------- Настройки ----------
VERSION = "Alpha 0.1"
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


# ---------- Приложение ----------
class App:
    def __init__(self):
        try:  # чёткий текст на Windows
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass

        self.root = tk.Tk()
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
        self.level, self.length = 1, 2
        self.show_time = self.calc_time()
        self.clear_ui()
        self.set_status("MODE: MEMORY TRIAL", WHITE)

        card = self.card()
        tk.Label(card, text="Хей, ты решил со мной сыграть в игру,\nтак что мы начинаем! Напиши 'да':",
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
        self.btn(card, "СРАЗУ В QWWQ DASH + РЕДАКТОР", False, self.gd_menu, 28).pack(pady=(8, 0))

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
        tk.Label(box, text=self.secret, font=(FONT, 30, "bold"), fg=WHITE, bg=BG_CARD,
                 wraplength=680).pack()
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

        def press(_e=None):
            self.held = True

        def release(_e=None):
            self.held = False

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

        tk.Label(self.content, text="ЛКМ / зажать и вести — поставить объект. Полоса внизу — длина уровня. "
                                    "Уровень сохраняется автоматически.",
                 font=(FONT, 9), fg=GRAY_MID, bg=BG_MAIN).pack(pady=3)

        frame = tk.Frame(self.content, bg=BG_MAIN)
        frame.pack(fill="x", padx=12, pady=(0, 10))
        canvas = tk.Canvas(frame, bg="#050505", height=ROWS * CELL,
                           scrollregion=(0, 0, COLS * CELL, ROWS * CELL),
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
        redraw()

    def run(self):
        self.root.mainloop()


if __name__ == "__main__":
    App().run()
