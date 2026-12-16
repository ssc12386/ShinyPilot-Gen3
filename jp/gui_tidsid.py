"""「表里 ID 刷取」 window, opened from the main window's toolbar. Same look as
the main window (Panel / flat_button). It only collects the settings and shows
progress; the work runs in main.py --tid ... as a worker process."""
import json
import os
import subprocess
import sys
import threading
import time
import queue
import uuid
import tkinter as tk
from tkinter import ttk, messagebox

from app_paths import ROOT
from i18n import L, child_env  # noqa: E402

TID_GAMES = {L("火红 (日版)", "FireRed (JP)"): ("firered", "BPRJ"), L("叶绿 (日版)", "LeafGreen (JP)"): ("leafgreen", "BPGJ"),
             L("绿宝石 (日版)", "Emerald (JP)"): ("emerald", "BPEJ"), L("红宝石 (日版)", "Ruby (JP)"): ("ruby", "AXVJ"),
             L("蓝宝石 (日版)", "Sapphire (JP)"): ("sapphire", "AXPJ")}
RS_CODES = ("AXVJ", "AXPJ")


def supported_codes():
    from automation.tid_sid import GAMES
    return set(GAMES)


class NameKeyboard(tk.Frame):
    """The game's own naming keyboard drawn on screen (ひらがな / カタカナ / ABC
    pages, cells exactly as measured in the game). Clicking a key edits the
    name the script will type; ゛ / ゜ turn the last kana voiced, like in the game."""
    MAX = 5

    def __init__(self, parent, var, code_fn, G):
        super().__init__(parent, bg=G.PANEL)
        self.var, self.code_fn, self.G = var, code_fn, G
        self.page = tk.StringVar(value="kata")
        top = tk.Frame(self, bg=G.PANEL)
        top.pack(fill="x")
        for key, label in (("hira", L("ひらがな", "Hiragana")), ("kata", L("カタカナ", "Katakana")), ("abc", "ABC / 123")):
            tk.Radiobutton(top, text=label, value=key, variable=self.page, indicatoron=False, command=self.draw,
                           bg="white", selectcolor=G.PANEL_HD, font=(G.FONT, 9, "bold"), padx=6,
                           relief="flat", cursor="hand2").pack(side="left", padx=(0, 3))
        tk.Button(top, text=L("⌫ 删除", "⌫ Delete"), command=self.backspace, relief="flat", bg=G.PANEL_HD, fg=G.NAVY_DK,
                  font=(G.FONT, 9), cursor="hand2").pack(side="left", padx=(12, 3))
        tk.Button(top, text=L("清空", "Clear"), command=lambda: self.var.set(""), relief="flat", bg=G.PANEL_HD,
                  fg=G.NAVY_DK, font=(G.FONT, 9), cursor="hand2").pack(side="left")
        self.grid_f = tk.Frame(self, bg=G.PANEL)
        self.grid_f.pack(pady=(4, 0))
        self.draw()

    def draw(self):
        from automation.tid_sid import keyboard_pages
        for w in self.grid_f.winfo_children():
            w.destroy()
        try:
            rows = keyboard_pages(self.code_fn())[self.page.get()]
        except (OSError, KeyError, ValueError):
            tk.Label(self.grid_f, text=L("这个游戏的键盘数据缺失", "Keyboard data for this game is missing"), bg=self.G.PANEL).grid()
            return
        used = [x for x in range(20) if any(r[x] for r in rows)]
        for y, row in enumerate(rows):
            for cx, x in enumerate(used):
                g = row[x]
                if not g:
                    continue
                shown = L("空格", "Space") if g == "　" else g
                tk.Button(self.grid_f, text=shown, width=3 if g == "　" else 2, command=lambda g=g: self.press(g),
                          relief="flat", bg="white", fg=self.G.NAVY_DK, activebackground=self.G.SEL,
                          font=(self.G.FONT, 9), padx=0, pady=0, cursor="hand2").grid(row=y, column=cx, padx=1, pady=1)

    def press(self, g):
        from automation.tid_sid import _DAKU, _HANDAKU, to_hira
        s = self.var.get()
        if g in ("゛", "゜"):
            if not s:
                return
            last, kata = s[-1], s[-1] >= "ァ"
            table = _DAKU if g == "゛" else _HANDAKU
            voiced = {base: v for v, base in table.items()}.get(to_hira(last))
            if voiced:
                self.var.set(s[:-1] + (chr(ord(voiced) + 0x60) if kata else voiced))
            return
        if len(s) < self.MAX:
            self.var.set(s + g)

    def backspace(self):
        self.var.set(self.var.get()[:-1])


class TidSidWindow:
    def __init__(self, app, parent=None):
        import gui as G
        self.G = G
        self.app = app
        self.proc = None
        self.q = queue.Queue()
        self.t_start = None
        self.embedded = parent is not None
        if self.embedded:                   # a page of the main window
            w = self.win = parent
        else:
            w = self.win = tk.Toplevel(app.root, bg=G.BG)
            w.title(L("表里 ID 刷取（新游戏 · 全自动）", "Trainer ID / Secret ID (new game · fully automatic)"))
            w.geometry("980x760")
            w.transient(app.root)
            w.protocol("WM_DELETE_WINDOW", self.close)
        self.game = tk.StringVar(value=L("火红 (日版)", "FireRed (JP)"))
        self.game_list = list(TID_GAMES)
        top = tk.Frame(w, bg=G.BG)
        top.pack(fill="x", padx=12, pady=(12, 0))
        self.rom_lbl = tk.Label(top, text="", bg=G.BG, fg=G.MUTED, font=(G.FONT, 9), justify="left", anchor="w")
        self.rom_lbl.pack(anchor="w")

        # footer: ● status … 停止 / 开始刷取 (packed before the body so it stays visible)
        f = tk.Frame(w, bg=G.BG, padx=14, pady=10)
        f.pack(fill="x", side="bottom")
        tk.Frame(w, bg=G.LINE, height=1).pack(fill="x", side="bottom", padx=12)
        self.dot = tk.Label(f, text="●", bg=G.BG, fg=G.GREEN, font=(G.FONT, 12))
        self.dot.pack(side="left")
        self.status = tk.Label(f, text=L("就绪", "Ready"), bg=G.BG, fg=G.NAVY_DK, font=(G.FONT, 11))
        self.status.pack(side="left", padx=(4, 0))
        self.b_start = G.flat_button(f, L("→  开始刷取", "→  Start"), self.start, "primary")
        self.b_start.pack(side="right")
        self.b_stop = G.flat_button(f, L("■  停止", "■  Stop"), self.stop)
        self.b_stop.pack(side="right", padx=10)
        self.b_stop.config(state="disabled")

        body = tk.Frame(w, bg=G.BG, padx=12, pady=12)
        body.pack(fill="both", expand=True)
        left = G.scroll_column(body, 540)
        right = tk.Frame(body, bg=G.BG)
        right.pack(side="left", fill="both", expand=True, padx=(14, 0))

        p = G.Panel(left, L("目标 ID", "Target ID"))
        p.pack(fill="x")
        self.tid = tk.StringVar(value="12345")
        self.sid = tk.StringVar(value="54321")
        self.random_sid = tk.BooleanVar(value=False)
        tk.Label(p.body, text=L("表 ID (TID)", "Trainer ID (TID)"), bg=G.PANEL, font=(G.FONT, 11, "bold"), fg=G.NAVY_DK).grid(row=0, column=0, sticky="w")
        ttk.Spinbox(p.body, from_=0, to=65535, width=8, textvariable=self.tid, font=("Consolas", 12)).grid(row=0, column=1, padx=6, pady=3)
        tk.Label(p.body, text=L("里 ID (SID)", "Secret ID (SID)"), bg=G.PANEL, font=(G.FONT, 11, "bold"), fg=G.NAVY_DK).grid(row=1, column=0, sticky="w")
        self.sid_box = ttk.Spinbox(p.body, from_=0, to=65535, width=8, textvariable=self.sid, font=("Consolas", 12))
        self.sid_box.grid(row=1, column=1, padx=6, pady=3)
        self.sid_check = tk.Checkbutton(p.body, text=L("随机里 ID（只要表 ID）", "Random SID (TID only)"), variable=self.random_sid, bg=G.PANEL,
                                        activebackground=G.PANEL, font=(G.FONT, 10), command=self.toggle_sid)
        self.sid_check.grid(row=2, column=0, columnspan=2, sticky="w")
        self.sid_note = tk.Label(p.body, text="", bg=G.PANEL, fg="#6b7599", font=(G.FONT, 9), wraplength=420,
                                 justify="left")
        self.sid_note.grid(row=3, column=0, columnspan=3, sticky="w")

        p = G.Panel(left, L("主角与劲敌", "Player and rival"))
        p.pack(fill="x", pady=(12, 0))
        self.name = tk.StringVar()
        self._auto_name = ""
        self.rival = tk.StringVar(value="")
        self.gender = tk.StringVar(value=L("男孩", "Boy"))
        self.gender.trace_add("write", self.update_default_name)
        self.kbd_target = tk.StringVar(value="name")
        tk.Label(p.body, text=L("姓名", "Name"), bg=G.PANEL, font=(G.FONT, 11, "bold"), fg=G.NAVY_DK).grid(row=0, column=0, sticky="w")
        e = tk.Entry(p.body, textvariable=self.name, width=10, font=(G.FONT, 13), state="readonly",
                     readonlybackground="white", cursor="hand2")
        e.grid(row=0, column=1, padx=6, pady=3, sticky="w")
        e.bind("<Button-1>", lambda _e: self.set_kbd("name"))
        tk.Label(p.body, text=L("性别", "Gender"), bg=G.PANEL, font=(G.FONT, 11, "bold"), fg=G.NAVY_DK).grid(row=0, column=2, sticky="e")
        ttk.Combobox(p.body, textvariable=self.gender, state="readonly", width=6, values=[L("男孩", "Boy"), L("女孩", "Girl")]).grid(
            row=0, column=3, padx=6, pady=3, sticky="w")
        tk.Label(p.body, text=L("劲敌", "Rival"), bg=G.PANEL, font=(G.FONT, 11, "bold"), fg=G.NAVY_DK).grid(row=1, column=0, sticky="w")
        self.rival_entry = e = tk.Entry(p.body, textvariable=self.rival, width=10, font=(G.FONT, 13),
                                        state="readonly", readonlybackground="white", cursor="hand2")
        e.grid(row=1, column=1, padx=6, pady=3, sticky="w")
        e.bind("<Button-1>", lambda _e: self.set_kbd("rival"))
        self.rival_note = tk.Label(p.body, text=L("留空 = 用游戏列表里的预设名", "Empty = the preset name from the game's list"), bg=G.PANEL, fg="#6b7599",
                                   font=(G.FONT, 9))
        self.rival_note.grid(row=1, column=2, columnspan=2, sticky="w")
        tgt = tk.Frame(p.body, bg=G.PANEL)
        tgt.grid(row=2, column=0, columnspan=4, sticky="w", pady=(2, 0))
        tk.Label(tgt, text=L("键盘输入到：", "Keyboard types into:"), bg=G.PANEL, fg=G.NAVY_DK, font=(G.FONT, 10, "bold")).pack(side="left")
        self.kbd_radios = []
        for key, label in (("name", L("主角姓名", "Player name")), ("rival", L("劲敌名字", "Rival name"))):
            rb = tk.Radiobutton(tgt, text=label, value=key, variable=self.kbd_target, bg=G.PANEL,
                                activebackground=G.PANEL, font=(G.FONT, 10), command=lambda: self.set_kbd())
            rb.pack(side="left", padx=(0, 8))
            self.kbd_radios.append(rb)
        self.kbd = NameKeyboard(p.body, self.name, self.code, G)
        self.kbd.grid(row=3, column=0, columnspan=4, sticky="w", pady=(4, 0))
        tk.Label(p.body, text=L("劲敌留空 = 默认名\n火红：グリーン\n叶绿：レッド",
                              "Rival left empty = default name\nFireRed: グリーン\nLeafGreen: レッド"),
                 bg=G.PANEL, fg="#6b7599", font=(G.FONT, 9), wraplength=500, justify="left").grid(
            row=4, column=0, columnspan=4, sticky="w")

        p = G.Panel(right, L("实时状态", "Live status"))
        p.pack(fill="x")
        self.vals = {}
        for i, (k, label) in enumerate([("phase", L("当前阶段", "Stage")), ("tries", L("已尝试次数", "Attempts")), ("seed", L("当前乱数种子", "RNG seed")),
                                        ("ids", L("表/里 ID", "TID / SID")), ("elapsed", L("运行时间", "Elapsed")), ("result", L("最终结果", "Result"))]):
            tk.Label(p.body, text=label, bg=G.PANEL, fg=G.NAVY_DK, font=(G.FONT, 10, "bold"), width=10,
                     anchor="w").grid(row=i, column=0, sticky="w", pady=2)
            v = tk.Label(p.body, text="—", bg=G.PANEL, fg="#2b2f45", font=(G.FONT, 10), anchor="w",
                         justify="left", wraplength=380)
            v.grid(row=i, column=1, sticky="w")
            self.vals[k] = v
        self.bar = ttk.Progressbar(p.body, length=380, mode="determinate")
        self.bar.grid(row=6, column=0, columnspan=2, sticky="we", pady=(6, 0))

        p = G.Panel(right, L("运行日志", "Run log"))
        p.pack(fill="both", expand=True, pady=(12, 0))
        from run_feedback import RunLog, IdSave
        self.out = RunLog(self, G.log_text(p.body, 12))
        self.save_panel = IdSave(self)
        self.refresh_rom()
        w.after(100, self.pump)

    # ------------------------------------------------------------ settings
    def on_game(self):
        self.save_panel.reset()
        for value in self.vals.values():
            value.config(text="—", fg="#2b2f45")
        self.bar["value"] = 0
        self.status.config(text=L("就绪", "Ready"))
        self.refresh_rom()

    def set_running(self, running, text):
        self.b_start.config(state="disabled" if running else "normal")
        self.b_stop.config(state="normal" if running else "disabled")
        self.G.set_running_dot(self, running)
        self.status.config(text=text)

    def code(self):
        return TID_GAMES[self.game.get()][1]

    def bundled_rom(self):
        """The game's ROM shipped in work/ (same files the other pages use).
        The ID run copies it and boots with no save, so its .sav does not matter."""
        code = self.code()
        for _key, c, rom, _home in self.G.GAMES.values():
            if c == code and os.path.isfile(rom):
                return rom
        return None

    def rom_path(self):
        """Always the ROM shipped with the program (a ROM chosen in older versions is ignored)."""
        return self.bundled_rom()

    def has_rival(self):
        """FRLG name the rival in the intro; Emerald does not."""
        from automation.tid_sid import GAMES
        return bool(GAMES.get(self.code(), {}).get("task_rival_list"))

    def set_kbd(self, target=None):
        if target:
            self.kbd_target.set(target)
        if self.kbd_target.get() == "rival" and not self.has_rival():
            self.kbd_target.set("name")
        self.kbd.var = self.rival if self.kbd_target.get() == "rival" else self.name

    def update_default_name(self, *_):
        current = self.name.get()
        if current and current != self._auto_name:
            self._auto_name = None  # Keep a custom name across later switches.
            return
        names = ('レッド', 'リーフ') if self.code()[:3] in ("BPR", "BPG") else ('ユウキ', 'ハルカ')
        self._auto_name = names[self.gender.get() == L("女孩", "Girl")]
        self.name.set(self._auto_name)

    def refresh_rom(self):
        self.update_default_name()
        code = self.code()
        path = self.rom_path()
        if hasattr(self, "kbd"):
            self.kbd.draw()                 # the keyboard of the selected game
            on = self.has_rival()
            self.rival_entry.config(state="readonly" if on else "disabled")
            self.kbd_radios[1].config(state="normal" if on else "disabled")
            self.rival_note.config(text=L("留空使用预设名","Blank uses the default name") if on else
                                   L("此版本开场无需为劲敌命名", "This game does not ask for a rival name."))
            self.set_kbd()
            # Ruby / Sapphire: TID and SID are consecutive random numbers, only the TID can be chosen
            rs = code in RS_CODES
            if rs and not getattr(self, "_sid_forced", False):
                self._sid_user = self.random_sid.get()       # put back when leaving Ruby / Sapphire
                self._sid_forced = True
                self.random_sid.set(True)
            elif not rs and getattr(self, "_sid_forced", False):
                self._sid_forced = False
                self.random_sid.set(self._sid_user)
            self.sid_check.config(state="disabled" if rs else "normal")
            self.sid_note.config(text=L("红蓝宝石的表里 ID 是连续两个随机数，只能指定表 ID，里 ID 随机", "In Ruby/Sapphire the TID and SID are two consecutive random numbers: only the TID can be chosen, the SID is random") if rs else "")
            self.toggle_sid()
        if code not in supported_codes():
            text = L("这个游戏暂不支持表里 ID 刷取。", "Trainer ID generation is not supported for this game yet.")
        elif path and os.path.isfile(path):
            text = ""
        else:
            text = L("请把对应的 .gba 游戏文件拖进窗口。", "Drop the matching .gba game into the window.")
        self.rom_lbl.config(text=text)
        if text:                                 # shown only when something is wrong
            self.rom_lbl.pack(anchor="w")
        else:
            self.rom_lbl.pack_forget()

    def toggle_sid(self):
        self.sid_box.config(state="disabled" if self.random_sid.get() else "normal")

    # ------------------------------------------------------------ run
    def log(self, text, tag=None):
        self.G.append_log(self.out, text, tag)

    def start(self):
        if self.app.any_running():
            messagebox.showinfo(L("请稍候", "Please wait"), L("已经有任务在运行（同一时间只能运行一个任务）。", "A task is already running (only one task can run at a time)."), parent=self.win)
            return
        code = self.code()
        if code not in supported_codes():
            messagebox.showinfo(L("暂不支持", "Not supported"), L("这个游戏暂不支持表里 ID 刷取。", "Trainer ID generation is not supported for this game yet."), parent=self.win)
            return
        rom = self.rom_path()
        if not rom or not os.path.isfile(rom):
            messagebox.showinfo(L("没有 ROM", "No ROM"), L("请把对应的 .gba 游戏文件拖进窗口。", "Drop the matching .gba game into the window."), parent=self.win)
            return
        try:
            tid = int(self.tid.get())
            sid = None if self.random_sid.get() else int(self.sid.get())
            if not 0 <= tid <= 65535 or (sid is not None and not 0 <= sid <= 65535):
                raise ValueError
            self.want_tid = tid
        except ValueError:
            messagebox.showerror(L("ID 有误", "Invalid ID"), L("表 ID 和里 ID 必须是 0～65535 的整数。", "The TID and SID must be whole numbers from 0 to 65535."), parent=self.win)
            return
        from automation.tid_sid import name_keys
        try:
            name_keys(self.name.get().strip(), code)
        except ValueError as e:
            messagebox.showerror(L("姓名有误", "Invalid name"), str(e), parent=self.win)
            return
        rival = self.rival.get().strip() if self.has_rival() else ""
        if rival:
            try:
                name_keys(rival, code)
            except ValueError as e:
                messagebox.showerror(L("劲敌名字有误", "Invalid rival name"), str(e), parent=self.win)
                return
        args = ["--game", TID_GAMES[self.game.get()][0], "--rom", rom, "--tid", str(tid),
                "--name=" + self.name.get().strip(), "--player-gender", "F" if self.gender.get() == L("女孩", "Girl") else "M"]
        if rival:
            args += ["--rival-name=" + rival]
        if sid is not None:
            args += ["--sid", str(sid)]
        for k in self.vals:
            self.vals[k].config(text="—", fg="#2b2f45")
        self.bar["value"] = 0
        self.log("\n" + "─" * 60 + L(f"\n目标 表ID {tid:05d}  里ID {'随机' if sid is None else '%05d' % sid}\n", f"\nTarget TID {tid:05d}  SID {'random' if sid is None else '%05d' % sid}\n"))
        env = child_env(dict(os.environ, PYTHONIOENCODING="utf-8"))
        import worker_control
        worker_log = os.path.join(ROOT, "logs", "worker_" + uuid.uuid4().hex + ".log")
        open(worker_log, "wb").close()
        self.proc = worker_control.spawn(worker_control.command(worker_log) + args,
                                     cwd=ROOT, env=env, creationflags=self.G.NOFLAGS)
        self.out.begin('ids')
        self.save_panel.begin()
        self.t_start = time.time()
        threading.Thread(target=self.app.reader.__func__, args=(self, self.proc, worker_log), daemon=True).start()
        self.set_running(True, L(f"正在刷取 表ID {tid:05d}…", f"Generating TID {tid:05d}…"))

    def stop(self):
        if self.proc:
            from worker_control import cancel
            self.pending_run = None
            cancel(self.proc)
            self.log(L("\n[正在停止] 等待任务退出…\n", "\n[Stopping] Waiting for worker exit…\n"))
            self.vals["result"].config(text=L("已停止（执行中断）", "Stopped (interrupted)"), fg=self.G.RED)

    def close(self):
        if self.embedded:                   # a page: the main window closes it
            return
        if self.proc and not messagebox.askyesno(L("关闭", "Close"), L("还在刷取，确定停止并关闭吗？", "Still generating. Stop and close?"), parent=self.win):
            return
        self.stop()
        self.win.destroy()

    def pump(self):
        try:
            while True:
                line = self.q.get_nowait()
                if line is None:
                    if getattr(self.proc, "cancelled", False):
                        released = getattr(self.proc, "released", True)
                        self.proc = None
                        self.hit = False
                        msg = L("已停止，可重新开始", "Stopped. Ready to restart.") if released else L("任务已停止，未确认模拟器已交还按键。请在 Lua 窗口点停止。", "Stopped. If controls are locked, click Stop in the Lua window.")
                        self.log(msg+"\n")
                        self.out.end("stop")
                        self.save_panel.finish("stop")
                        self.set_running(False, msg)
                        continue
                    code = self.proc.returncode if self.proc else 0
                    self.proc = None
                    self.out.end(code)
                    self.save_panel.finish(code)
                    msg = self.out.failed("ids", code=code) if code else L("完成", "Done")
                    self.set_running(False, msg)
                    if code == 0:
                        self.bar["value"] = 100
                    continue
                if line.startswith("TIDSTAT\t"):
                    try:
                        data = json.loads(line[8:])
                    except json.JSONDecodeError:
                        # Cancellation can leave a partial final log record.
                        continue
                    self.show(data)
                    continue
                if line.startswith(L("[进度]", "[Progress]")):
                    parts = line.strip().split(" ", 2)
                    try:
                        self.bar["value"] = int(parts[1])
                    except (IndexError, ValueError):
                        pass
                    if len(parts) > 2:
                        self.vals["phase"].config(text=parts[2])
                    continue
                tag = "ok" if (L("[完成]", "[Done]") in line or L("[结果]", "[Result]") in line or L("[验证]", "[Verify]") in line) else \
                    "err" if L("[错误]", "[Error]") in line else None
                self.log(line, tag)
        except queue.Empty:
            pass
        if self.proc and self.t_start:
            e = int(time.time() - self.t_start)
            self.vals["elapsed"].config(text=L(f"{e // 60} 分 {e % 60:02d} 秒", f"{e // 60} min {e % 60:02d} s"))
        if self.win.winfo_exists():
            self.win.after(100, self.pump)

    def show(self, s):
        if "phase" in s:
            self.vals["phase"].config(text=s["phase"])
        if "tries" in s:
            eta = s.get("eta")
            self.vals["tries"].config(text=L(f"{s['tries']} 次", f"{s['tries']} tries") + (L(f"（已推进 {s['frames']} 帧）", f" ({s['frames']} frames advanced)") if "frames" in s else "") +
                                      (L(f"\n按当前速度平均还需约 {max(1, eta // 60)} 分钟（表 ID 只能逐帧尝试，时间不保证）", f"\nAbout {max(1, eta // 60)} more minutes on average at the current speed (the TID can only be tried frame by frame; no guarantee)")
                                       if eta else ""))
        if "seed" in s:
            self.vals["seed"].config(text=s["seed"])
        if "tid" in s or "last_tid" in s or "sid" in s:
            if "tid" in s or "sid" in s:          # the real (committed) ID
                t = s.get("tid")
                text = (L(f"表 {t:05d}", f"TID {t:05d}") if isinstance(t, int) and t >= 0 else L("表 —", "TID —")) + \
                       (L(f"  里 {s['sid']:05d}", f"  SID {s['sid']:05d}") if isinstance(s.get("sid"), int) else "")
            else:                                   # only a test press while searching
                t = s["last_tid"]
                text = (L(f"还在找表 {getattr(self, 'want_tid', 0):05d}（刚测试的一次是 {t:05d}，不是结果）", f"Still looking for TID {getattr(self, 'want_tid', 0):05d} (the one just tested was {t:05d}, not the result)")
                        if isinstance(t, int) and t >= 0 else L("还在找", "Still looking"))
            self.vals["ids"].config(text=text)
        if "save_name" in s:
            self.save_panel.receive(s["save_name"])
        if "result" in s:
            ok = s["result"] == L("成功", "Success")
            if not ok:
                self.out.last_error = s["result"]
            self.vals["result"].config(text=s["result"] if ok else L("未完成", "Incomplete"), fg="#0a7d22" if ok else self.G.RED)
