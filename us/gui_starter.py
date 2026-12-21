"""「定点刷闪」 page of the main window: fixed (static battle / gift / egg)
Pokemon of FireRed / LeafGreen JP (automation/static_hunt.py). The player
stops in front of the target; 读取当前位置 recognises which one it is from the live map,
tile, facing and object. Same look as the main window (Panel / flat_button).
It only collects the settings and shows progress; the work runs in
`main.py --static ...`."""
import json
import os
import queue
import subprocess
import sys
import threading
import time
import uuid
import tkinter as tk
from tkinter import ttk, messagebox, filedialog

from app_paths import ROOT
from i18n import L, LANG, child_env  # noqa: E402

ZH = {1: "妙蛙种子", 4: "小火龙", 7: "杰尼龟", 143: "卡比兽", 101: "顽皮雷弹", 145: "闪电鸟", 144: "急冻鸟",
      146: "火焰鸟", 150: "超梦", 97: "引梦貘人", 249: "洛奇亚", 250: "凤王", 410: "代欧奇希斯", 129: "鲤鱼王",
      106: "沙瓦郎", 107: "艾比郎", 131: "拉普拉斯", 133: "伊布", 138: "菊石兽", 140: "化石盔", 142: "化石翼龙",
      63: "凯西", 35: "皮皮", 147: "迷你龙", 123: "飞天螳螂", 127: "凯罗斯", 137: "多边兽", 175: "波克比",
      277: "木守宫", 280: "火稚鸡", 283: "水跃鱼", 385: "飘浮泡泡"}
from rng.names_zh import species_zh  # noqa: E402
if LANG == "en":                       # species names in the display language
    from rng.names_en import species_en
    ZH = {k: species_en(k) for k in ZH}
STARTER_GAMES = [L("火红（美版）", "FireRed (US)"), L("叶绿（美版）", "LeafGreen (US)"), L("红宝石（美版）", "Ruby (US)"), L("蓝宝石（美版）", "Sapphire (US)"), L("绿宝石（美版）", "Emerald (US)")]

# what a player needs to know about a target (shown in 「在哪刷 / 怎么刷」)
USER_TIP = {
    "mew": L("梦幻会躲进草里，不一定能看到它。只要它就在正前方一格，就可以读取。", "Mew may be invisible in the grass. Read the position when it is one tile directly ahead."),
    "fossil": L("种类由交出的化石决定：贝壳化石→菊石兽，甲壳化石→化石盔，秘密琥珀→化石翼龙。", "The species depends on the fossil you handed in: Helix Fossil → Omanyte, Dome Fossil → Kabuto, Old Amber → Aerodactyl."),
    "prize": L("要换哪只，在左边「要换哪只」里选好再点「读取当前位置」。", "Pick the prize under “Which prize” on the left, then click “Read current position”."),
    "togepi": L("拿到的是蛋，孵出来是否闪光按你自己的表里 ID 判断，列表里已经算好。", "You receive an egg. Whether it hatches shiny depends on your own TID/SID; the list already accounts for that."),
    "wynaut_egg": L("拿到的是蛋，孵出来是否闪光按你自己的表里 ID 判断，列表里已经算好。", "You receive an egg. Whether it hatches shiny depends on your own TID/SID; the list already accounts for that."),
    "hoenn_starter": L("要哪只（木守宫 / 火稚鸡 / 水跃鱼），在左边「要哪只御三家」里选好再点「读取当前位置」。", "Pick the starter (Treecko / Torchic / Mudkip) under “Which starter” on the left, then click “Read current position”."),
    "beldum": L("通关后才能拿。", "Only available after the Elite Four."),
    "hoenn_fossil": L("种类由交出的化石决定：根状化石→触手百合，爪子化石→太古羽虫。", "The species depends on the fossil you handed in: Root Fossil → Lileep, Claw Fossil → Anorith."),
    "johto_starter": L("种类由你站在哪颗球前决定（菊草叶 / 火球鼠 / 小锯鳄）。", "The species depends on which ball you stand in front of (Chikorita / Cyndaquil / Totodile)."),
    "kecleon": L("对它按 A 后用得文观测镜让它现形。", "Press A on it, then use the Devon Scope to reveal it."),
    "roamer": L("交出蓝宝石后对话结束时生成，种类由你的御三家决定：妙蛙种子→炎帝，杰尼龟→雷公，小火龙→水君。"
              "刷到后要去关都的野外遇到它。第三世代游走宝可梦实际遇到时，只有 HP 和攻击的个体值和列表一致。", "Generated when the conversation after handing over the Sapphire ends; the species depends on your starter: Bulbasaur → Entei, Squirtle → Raikou, Charmander → Suicune. After the hit you still have to meet it in the wild in Kanto. When a Gen 3 roamer is actually encountered, only its HP and Attack IVs match the list."),
}


def user_tip(key):
    return USER_TIP.get("kecleon" if key.startswith("kecleon") else key, "")


def user_need(t):
    need = [why for _f, want, why in t.get("need", []) if want == 1]
    if t["key"].startswith("kecleon"):
        need.append(L("得文观测镜", "Devon Scope"))
    return L("；", "; ").join(need)


INTRO = L("选择目标后，按站位图操作。读取当前位置后，选中一行再刷。",
          "Choose a target and follow the guide. Read your position, then select a row to hunt.")
HINT = L("先在左侧选择宝可梦，按站位说明停好，再点「读取当前位置」。",
         "Choose a Pokémon, follow its guide, then click Read current position.")


def prize_labels(code):
    """Options of the 「选择」 box: Game Corner prizes (FRLG) / Hoenn starters (RSE)."""
    from automation.static_hunt import choices
    return [f"{ZH.get(sp, sp)} Lv{lv}" for sp, lv in choices(code)]


def emerald_castform_guide():
    where = L("119号道路 天气研究所 2楼 海洋队女干部", "Route 119, Weather Institute 2F, Team Aqua admin")
    how = L("战斗结束回到研究所后，停在女干部的第一屏对白，不要按 A 或 B。回到工具点击「读取当前位置」。",
            "After the battle, leave the admin’s first message open. Do not press A or B. Return to the tool and click Read current position.")
    return where, how


class StarterWindow:
    """A page of the main window, built from the same parts as the 野生 page."""
    def __init__(self, app, parent):
        import gui as G
        self.G = G
        self.app = app
        self.proc = None
        self.mode = None
        self.q = queue.Queue()
        self.rows = []
        self.executing = None
        self.hit = False
        self.manual = False
        self.handoff_warning = ""
        self.other_shiny = False
        self.last_note = ""
        self.next_check = 0
        w = self.win = parent
        self.game = tk.StringVar(value=STARTER_GAMES[0])
        self.game_list = STARTER_GAMES
        self.guide_keys = {}
        self.target_key = None
        G.action_row(w, self, "", reset=True)                     # no hint beside the buttons (user)
        G.position_bar(w, self, L("当前目标：未选择", "Target: none selected"), "")
        self.ball_lbl = self.save_lbl
        left, right = G.hunt_body(w, self, app)
        self._conditions(left)
        self._results(right)
        self.busy(False, L("就绪", "Ready"))
        self.switch_game(quiet=True)
        w.after(100, self.pump)

    def on_game(self):
        self.switch_game()

    # ------------------------------------------------------------ layout
    def _conditions(self, left):
        G = self.G
        b, row = G.condition_panels(self, left, first_row=2)
        G.cond_label(b, L("宝可梦", "Pokémon"), 0)
        self.guide = tk.StringVar(value="")
        self.guide_box = ttk.Combobox(b, textvariable=self.guide, state="readonly", width=12, height=25,
                                      font=(G.FONT, 11))
        self.guide_box.grid(row=0, column=1, sticky="we", pady=(4, 0))
        self.guide_box.bind("<<ComboboxSelected>>", lambda e: self.pick_target())
        tk.Button(b, text=L("📋 全部定点目标与刷法", "📋 All targets & how-to"), command=self.show_all, relief="flat", bg=G.PANEL, fg=G.BLUE,
                  activebackground=G.PANEL, font=(G.FONT, 9), cursor="hand2", bd=0).grid(
            row=1, column=1, sticky="w", pady=(2, 2))
        # which prize / which Hoenn starter: shown only for those two targets
        self.prize = tk.StringVar(value="")
        self.prize_lbl = tk.Label(b, text=L("要哪只", "Which one"), bg=G.PANEL, font=(G.FONT, 11), fg="#374151")
        self.prize_lbl.grid(row=row, column=0, sticky="nw", pady=(8, 0))
        self.prize_box = ttk.Combobox(b, textvariable=self.prize, state="readonly", width=12, font=(G.FONT, 11))
        self.prize_box.bind("<<ComboboxSelected>>", self.change_prize)
        self.prize_box.grid(row=row, column=1, sticky="we", pady=(8, 0))
        self.prize_hint = tk.Label(b, text=L("选好再点「读取当前位置」；改了要再读一次", "Pick it before “Read current position”; read again after changing it"), bg=G.PANEL, fg=G.MUTED,
                                   font=(G.FONT, 8))
        self.prize_hint.grid(row=row + 1, column=0, columnspan=2, sticky="w")
        self.show_choice(None)

    def _results(self, right):
        self.G.target_table(self, right, self.G.TABLE_COLS, INTRO)
        self.tree.bind("<<TreeviewSelect>>", lambda e: self.refresh_status())
        self.tree.bind("<Double-1>", lambda e: (self.run_selected(), "break")[1])

    # ------------------------------------------------------------ helpers
    def paths(self):
        key, code, rom, _ = self.G.GAMES[self.game.get()]
        return key, code, rom

    def log(self, text, tag=None):
        self.G.append_log(self.out, text, tag)

    def post_battle_castform(self):
        return self.target_key == "castform" and self.paths()[1] == "BPEE"

    def switch_game(self, quiet=False):
        if self.proc:
            return
        self.rows = []
        self.tree.delete(*self.tree.get_children())
        self.tools.summary.config(text="")
        self.tools.filter_context=None
        _, code, rom = self.paths()
        self.G.show_reset(self)
        labels = prize_labels(code)
        self.prize_box.config(values=labels)
        self.prize.set(labels[0] if labels else "")
        self.show_choice(None)
        from automation.static_hunt import targets_for
        options = targets_for(code)
        if code.startswith(("BPR","BPG")):
            options = sorted(options, key=lambda t: t["key"] != "deoxys")
        self.guide_keys = {t["name"]: t["key"] for t in options}
        self.guide_box.config(values=list(self.guide_keys))
        self.guide.set(L("点这里选择…", "Click here to choose…"))
        self.target_key = None
        self.cond_title.config(text=L("当前目标：未选择", "Target: none selected"))
        self.ball_lbl.config(text="")
        sav = os.path.splitext(rom)[0] + ".sav"
        text = L("请先点击「导入存档」，也可以直接拖入 .sav 文件。", "Click Import save or drop a .sav file.")
        try:
            if os.path.exists(sav):
                from automation.save_info import read_save
                info = read_save(sav)
                text = f"TID {info['tid']:05d}"        # only the TID (user, 2026-12-03)
        except Exception as e:
            text = L(f"读取存档失败：{e}", f"Could not read the save: {e}")
        self.ball_lbl.config(text=text)
        if not quiet:
            self.log(L(f"\n已切换到 {self.game.get()}\n", f"\nSwitched to {self.game.get()}\n"))

    def choose_save(self, path=None):
        if self.app.any_running():
            return
        if path is None and hasattr(self, "quick") and not self.quick.can_replace_save():
            return
        path = path or filedialog.askopenfilename(parent=self.win, title=L("导入 .sav 存档", "Import a .sav save"),
                                          filetypes=[(L("GBA 存档", "GBA save"), "*.sav"), (L("所有文件", "All files"), "*.*")])
        if not path:
            return
        _, code, rom = self.paths()
        try:
            from automation.save_info import read_save
            info = read_save(path)
            if info["engine"] != ("frlg" if code[:3] in ("BPR", "BPG") else "rse"):
                raise ValueError(L(f"这个存档不是{self.game.get()}的存档。", f"This is not a save for {self.game.get()}."))
            from main import kill_stale_emulators
            from automation.manual_session import import_save
            kill_stale_emulators()
            _, backup = import_save(path, rom, code)
        except (OSError, ValueError) as e:
            messagebox.showerror(L("导入失败", "Import failed"), str(e), parent=self.win)
            return
        self.log(L(f"\n已导入: {path}\n原文件不变；旧的工作存档和即时存档已备份到 {backup}\n\n", f"\nImported: {path}\nThe original file is unchanged; the old working save and save states were backed up to {backup}\n\n"))
        previous = self.target_key, self.prize.get()
        self.switch_game(quiet=True)
        if previous[0] in self.guide_keys.values():
            from automation import static_hunt as targets
            self.target_key = previous[0]
            title = targets.T[self.target_key]["name"]
            self.guide.set(title)
            self.show_choice(self.target_key)
            if previous[1] in self.prize_box['values']:
                self.prize.set(previous[1])
            self.cond_title.config(text=L("当前目标：", "Target: ") + title)
        self.app.invalidate_other_page(self)
        if hasattr(self, "quick"):
            self.quick.imported(code)
        return True

    def criteria_args(self, running_selected=False):
        args = ["--game", self.paths()[0], "--static","--checkpoint-every",self.app.checkpoint_interval()]
        if not running_selected:
            cond, mw = self.G.condition_args(self)
            args += cond + ["--max-wait", str(mw), "--limit", "0"]
        labels = list(self.prize_box["values"])
        if self.prize.get() in labels:
            args += ["--prize", str(labels.index(self.prize.get()))]
        if self.app.release_on_shiny.get():
            args.append("--release-on-shiny")
        return args

    # ------------------------------------------------------------ actions
    def start(self, mode, extra=None):
        if self.app.any_running():
            if not self.proc:
                messagebox.showinfo(L("请稍候", "Please wait"), L("其他页面还有任务在运行（同一时间只能运行一个任务）。", "A task is still running on another page (only one task can run at a time)."), parent=self.win)
            return
        self.manual = False
        self.handoff_warning = ""
        self.other_shiny = False
        if not self.app.require_rom(self.G.GAMES[self.game.get()][1], self.win):
            return
        if mode in ("capture", "search") and not self.target_key:
            messagebox.showinfo(L("先选宝可梦", "Pick a Pokémon first"), L("请先在左边「宝可梦」里选要刷的那一只（会告诉你在哪刷、怎么站），"
                                "站好后再点「读取当前位置」。", "First pick the one to hunt under “Pokémon” on the left (it tells you where to go and how to stand), then click “Read current position” once you are in place."), parent=self.win)
            return
        try:
            if mode == "manual":
                args = ["--game", self.paths()[0], "--static", "--manual-open"]
                if self.target_key:
                    args += ["--target", self.target_key]
            else:
                args = self.criteria_args(running_selected=mode == "run")
        except ValueError as e:
            messagebox.showerror(L("条件有误", "Invalid conditions"), str(e), parent=self.win)
            return
        extra = self.G.reset_options(self, mode, extra)
        if extra is None:
            return
        if mode in ("search", "capture", "manual"):
            self.rows = []
            self.tree.delete(*self.tree.get_children())
            self.tools.summary.config(text="")
            self.tools.filter_context=None
            self.executing = None
        if mode == "search":
            args += ["--search-only", "--table"]
        if mode in ("search", "run") and self.target_key:
            args += ["--target", self.target_key]
        elif mode == "capture":
            args += ["--capture-current", "--search-only", "--table", "--target", self.target_key]
        args += extra or []
        if "--checkpoint-every" not in args:
            args += ["--checkpoint-every", self.app.checkpoint_interval()]
        self.reset_search = "--reset-seed" in args or "--auto-reseed" in args
        self.mode = mode
        self.out.begin(mode)
        self.wait_progress.begin(args)
        self.log("\n" + "─" * 60 + L("\n条件: ", "\nConditions: ") + " ".join(a for a in args if not a.startswith("{")) + "\n")
        env = child_env(dict(os.environ, PYTHONIOENCODING="utf-8"))
        self.tools.begin(mode,args,env)
        import worker_control
        worker_log = os.path.join(ROOT, "logs", "worker_" + uuid.uuid4().hex + ".log")
        open(worker_log, "wb").close()
        self.proc = worker_control.spawn(worker_control.command(worker_log) + args,
                                     cwd=ROOT, env=env, creationflags=self.G.NOFLAGS)
        threading.Thread(target=self.app.reader.__func__, args=(self, self.proc, worker_log), daemon=True).start()
        if mode in ("manual", "capture"):
            self.app.invalidate_other_page(self)
        self.busy(True, {"manual": L("正在打开游戏…", "Opening the game…"), "capture": L("正在识别目标并列出目标…", "Recognising the target and listing targets…"),
                         "search": L("正在按条件重新计算目标…", "Recalculating targets with the conditions…"), "run": L("正在执行目标…不要动模拟器", "Running the target… do not touch the emulator")}[mode])

    def searching(self):
        return bool(self.proc) and self.mode in ("capture","search") and not getattr(self.proc,"cancelled",False) and not getattr(self,"reset_search",False)

    def run_selected(self):
        if getattr(self,"pending_run",None) or (self.proc and not self.searching()):
            return
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo(L("提示", "Note"), L("先点「读取当前位置」列出目标，再在表格里选中一行。", "Click “Read current position” to list targets first, then select a row in the table."), parent=self.win)
            return
        row = self.rows[int(sel[0])]
        reason = self.row_unavailable(row)
        if reason:
            self.status.config(text=reason)
            return
        if not messagebox.askyesno(L("执行目标", "Run target"), L("预计过帧 ","Est. wait ")+self.tools.estimate(row)+"\n"+L(f"执行这个目标？\n\n帧数 {row['wait']}   PID {row['pid']}\n"
                                   f"{ZH.get(row['species_id'], row['species'])} Lv{row['level']}  {row['nature']}  "
                                   f"IV {'/'.join(map(str, row['ivs']))}", f"Run this target?\n\nFrames {row['wait']}   PID {row['pid']}\n{ZH.get(row['species_id'], row['species'])} Lv{row['level']}  {row['nature']}  IV {'/'.join(map(str, row['ivs']))}") + (L("  ★闪光", "  ★ shiny") if row["shiny"] else ""),
                                   parent=self.win):
            return
        if not self.tree.exists(sel[0]) or self.rows[int(sel[0])] is not row:
            return
        extra = ["--target-wait", str(row["wait"]), "--ready-id", row["ready_id"],
                           "--target-row", self.G.selected_identity(row),
                           "--target-snapshot", json.dumps(row["snapshot"], ensure_ascii=False)]
        if self.searching():
            from worker_control import cancel
            self.pending_run = extra,int(sel[0])
            self.wait_progress.end()
            cancel(self.proc,target=dict(row["snapshot"]))
            self.status.config(text=L("正在结束搜索并核对所选目标…","Finishing search and checking your selection…"))
            return
        self.executing=int(sel[0])
        self.start("run",extra)

    def row_unavailable(self, row, current=None):
        from automation.static_hunt import snapshot, unavailable_reason
        if self.proc and not self.searching():
            return L("任务进行中", "A task is running")
        _, code, rom = self.paths()
        return row.get("unavailable") or unavailable_reason(row.get("snapshot"), current if current is not None else snapshot(rom, code))

    def refresh_status(self):
        if self.rows and not self.proc:
            from automation.static_hunt import snapshot
            _, code, rom = self.paths()
            current = snapshot(rom, code)
            for i, row in enumerate(self.rows):
                reason = self.row_unavailable(row, current)
                item = str(i)
                if not self.tree.exists(item):
                    continue
                self.tree.set(item, "status", reason or L("可执行", "Ready to run"))
                self.tree.item(item, tags=self.tools.style(i,reason))
                if reason and item in self.tree.selection():
                    self.tree.selection_remove(item)
        sel = self.tree.selection()
        ok = (not self.proc or self.searching()) and bool(sel) and not self.row_unavailable(self.rows[int(sel[0])])
        self.G.run_button_state(self.b_run, ok)

    def add_row(self, r):
        i = len(self.rows)
        self.rows.append(r)
        g = {"M": "♂", "F": "♀", "-": "—"}.get(r.get("gender") or "", "")
        self.tree.insert("", "end", iid=str(i), tags=("a" if i % 2 == 0 else "b",), values=(
            L("验证中", "Checking"), f"{r['wait']:,}", r["pid"], self.G.species_cell(ZH.get(r["species_id"], r["species"]), r["shiny"]),
            r.get("level") or "", g, r["nature"], self.G.abilities.name(r.get("ability_id")),
            "/".join(map(str, r["ivs"])), "★" if r["shiny"] else ""))
        self.tools.insert(i,r)

    def pick_target(self):
        """Game first, then the Pokemon: remember it (读取当前位置 checks the position
        against it), show where / how, and the 「要哪只」 box if it has one."""
        key = self.guide_keys.get(self.guide.get())
        if not key:
            return
        if self.target_key != key:
            self.discard_predictions()
        self.target_key = key
        self.show_choice(key)
        from automation import static_hunt as S
        t = S.T[key]
        self.cond_title.config(text=L("当前目标：", "Target: ") + t["name"])
        self.ball_lbl.config(text="")
        self.show_guide(key)

    def change_prize(self, _=None):
        self.discard_predictions()
        self.update_abilities(self.target_key)

    def update_abilities(self, key, species=None):
        from automation import static_hunt as S
        _, code, rom = self.paths()
        if not species and key in ("prize", "hoenn_starter"):
            i = self.prize_box.current()
            options = S.choices(code)
            if 0 <= i < len(options):
                species = options[i][0]
        if not species:
            species = S.T.get(key, {}).get("species")
        self.G.abilities.choices(self, rom, [species] if species else [])

    def show_choice(self, key, species=None):
        """The 「要哪只」 box only matters for the Game Corner prizes and the
        Hoenn starters: hidden for every other target."""
        self.update_abilities(key, species)
        widgets = (self.prize_lbl, self.prize_box, self.prize_hint)
        if key in ("prize", "hoenn_starter"):
            self.prize_lbl.config(text=L("要换哪只", "Which prize") if key == "prize" else L("要哪只御三家", "Which starter"))
            for w in widgets:
                w.grid()
        else:
            for w in widgets:
                w.grid_remove()

    def show_target(self, d):
        self.show_choice(d.get("key"), d.get("species"))
        self.target_key = d.get("key") or self.target_key
        self.cond_title.config(text=L("当前目标：", "Target: ") + d["name"])
        self.ball_lbl.config(text=f"TID {d['tid']:05d}   SID {d['sid']:05d}")

    def show_guide(self, key):
        """「在哪刷 / 怎么刷」: place, stand, conditions, note, verification and
        a screenshot of the ready position (assets/static_shots/<key>.png)."""
        if not key:
            return
        from automation import static_hunt as S
        G = self.G
        t = S.T[key]
        code = self.paths()[1]
        emerald_castform = key == "castform" and code == "BPEE"
        d = tk.Toplevel(self.win, bg=G.BG)
        d.title(t["name"] + L(" — 在哪刷 / 怎么刷", " — where / how"))
        d.transient(self.win)
        shot_key = "castform_after_battle" if emerald_castform else key
        if key in ("latias","latios") and code.startswith(("AXV","AXP")):
            shot_key = key + "_rs"
        if key in S.TV_ROAMERS:
            shot_key = "tv_roamer"
        shot = os.path.join(ROOT, "assets", "static_shots", shot_key + ".png")
        if os.path.isfile(shot):
            try:
                img = tk.PhotoImage(file=shot).zoom(2)
                lab = tk.Label(d, image=img, bg=G.BG)
                lab.image = img
                lab.pack(padx=12, pady=(12, 2))
                caption = (
                    L("与海洋队女干部战斗结束后的画面", "After defeating the Team Aqua admin")
                    if emerald_castform else
                    L("站好位置时的画面（主角面朝目标）", "The screen when standing in place (player facing the target)")
                )
                if key == "hooh_e":
                    caption = L("停在这里，不要再往上走。", "Stop here before the final step north.")
                if key == "deoxys":
                    caption = L("解谜后，面朝最后的红色三角形，不要再按 A。", "After solving the puzzle, face the final red triangle without pressing A.")
                if key == "deoxys_e":
                    caption = L("初始站位，面朝三角形，不要按 A。", "Starting position. Face the triangle without pressing A.")
                if key == "mew":
                    caption = L("站位示例，梦幻藏在主角正前方的草丛里。", "Example position. Mew is hidden in the grass directly ahead.")
                if key in S.TV_ROAMERS:
                    caption = L("红色和蓝色都出现时停手，保留选色菜单。", "Leave both color choices on screen.")
                if key == "sudowoodo":
                    caption = L("停在「USE」这一项，不要按 A 确认。", "Stop with the cursor on USE. Do not press A.")
                tk.Label(d, text=caption, bg=G.BG, fg="#6b7599", font=(G.FONT, 9)).pack()
            except tk.TclError:
                pass
        codes = t.get("codes", S.FRLG_CODES)
        where, how = t["where"], t["how"]
        if emerald_castform:
            where, how = emerald_castform_guide()
        rows = [(L("地点", "Location"), where), (L("怎么站", "How to stand"), how)]
        if user_need(t):
            rows.append((L("需要", "Needs"), user_need(t)))
        if key in ("latias","latios") and code.startswith("BPE"):
            rows.append((L("说明", "Notes"), t["note"]))
        if key == "deoxys_e" or key in S.TV_ROAMERS:
            rows.append((L("说明", "Notes"), t["note"]))
        if user_tip(key):
            rows.append((L("说明", "Notes"), user_tip(key)))
        if code not in codes:
            rows.append((L("注意", "Note"), L("当前选的游戏里没有这个目标", "This target is not in the selected game")))
        box = tk.Frame(d, bg=G.PANEL, padx=12, pady=8)
        box.pack(fill="x", padx=12, pady=10)
        for i, (k, v) in enumerate(rows):
            tk.Label(box, text=k, bg=G.PANEL, fg=G.NAVY_DK, font=(G.FONT, 10, "bold"), anchor="nw").grid(
                row=i, column=0, sticky="nw", pady=2)
            tk.Label(box, text=v, bg=G.PANEL, fg="#2b2f45", font=(G.FONT, 10), justify="left", wraplength=400,
                     anchor="w").grid(row=i, column=1, sticky="w", padx=(8, 0), pady=2)
        instruction = L("站好后（不要按 A）回到这里点「读取当前位置」。",
                        "Once in place (do not press A), come back here and click “Read current position”.")
        if key in S.TV_ROAMERS:
            instruction = L("列出预测目标后，选中一行，再点「刷选中目标」。",
                            "Select a prediction, then click Hunt selected target.")
        elif key == "sudowoodo":
            instruction = L("停在喷壶的「使用」菜单，回到工具点「读取当前位置」。",
                            "Leave the cursor on USE in the Pail menu and click Read current position.")
        elif key == "hooh_e":
            instruction = L("停在触发剧情的前一步，回到工具点「读取当前位置」。", "Stop here and click Read current position.")
        elif emerald_castform:
            instruction = L("队伍留一个空位。列出预测目标后，选中一行，点击「刷选中目标」。",
                            "Keep a party slot free. Select a prediction and click Hunt selected target.")
        tk.Label(d, text=instruction, bg=G.BG, fg=G.NAVY_DK,
                 font=(G.FONT, 10, "bold")).pack(pady=(0, 6))
        G.flat_button(d, L("关闭", "Close"), d.destroy).pack(pady=(0, 12))

    def show_all(self):
        """Every supported / unsupported static target with how to stand."""
        from automation import static_hunt as S
        G = self.G
        d = tk.Toplevel(self.win, bg=G.BG)
        d.title(L("全部定点目标与刷法", "All static targets and how to hunt them"))
        d.geometry("1180x640")
        detail = tk.Label(d, text=L("点选一行查看完整说明", "Click a row to see the full instructions"), bg=G.PANEL, fg=G.NAVY_DK, font=(G.FONT, 10),
                          justify="left", wraplength=1140, anchor="w", padx=8, pady=6)
        detail.pack(side="bottom", fill="x", padx=10, pady=(0, 8))
        cols = [("name", L("目标", "Target"), 170), ("lv", L("等级", "Level"), 50), ("where", L("地点", "Location"), 250), ("how", L("站位 / 朝向", "Position / facing"), 380),
                ("need", L("需要", "Needs"), 200)]
        tree = ttk.Treeview(d, columns=[c[0] for c in cols], show="headings", style="T.Treeview")
        for key, title, width in cols:
            tree.heading(key, text=title)
            tree.column(key, width=width, anchor="w", stretch=key in ("how", "where"))
        for t in sorted(S.T.values(), key=lambda t: not (self.paths()[1].startswith(("BPR","BPG")) and t["key"]=="deoxys")):
            where, how = t["where"], t["how"]
            if t["key"] == "castform" and self.paths()[1] == "BPEE":
                where, how = emerald_castform_guide()
            tree.insert("", "end", values=(t["name"], t["level"] or L("按选择", "by choice"), where, how,
                                           user_need(t) or "—"))
        for name, why in S.UNSUPPORTED:
            tree.insert("", "end", values=(name, "", "", why, L("不支持", "Not supported")))
        sb = ttk.Scrollbar(d, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=sb.set)
        tree.pack(side="left", fill="both", expand=True, padx=(10, 0), pady=10)
        sb.pack(side="left", fill="y", pady=10)

        def pick(_=None):
            sel = tree.selection()
            if sel:
                v = tree.item(sel[0], "values")
                t = next((t for t in S.T.values() if t["name"] == v[0]), None)
                tip = user_tip(t["key"]) if t else ""
                detail.config(text=L(f"{v[0]}：{v[2]}。{v[3]}", f"{v[0]}: {v[2]}. {v[3]}") + (f" {tip}" if tip else ""))
        tree.bind("<<TreeviewSelect>>", pick)

        def open_guide(_=None):
            sel = tree.selection()
            if sel:
                t = next((t for t in S.T.values() if t["name"] == tree.item(sel[0], "values")[0]), None)
                if t:
                    self.show_guide(t["key"])
        tree.bind("<Double-1>", open_guide)
        tk.Label(d, text=L("双击一行查看站位和刷法", "Double-click a row to see positioning and instructions"), bg=G.BG, fg="#6b7599", font=(G.FONT, 9)).pack(side="bottom")

    def busy(self, running, text):
        self.b_reset.config(state="disabled" if running else "normal")
        self.b_auto_reseed.config(state="disabled" if running else "normal")
        for box in (self.guide_box, self.prize_box):
            box.config(state="disabled" if running else "readonly")
        for b in (self.b_import, self.b_capture, self.b_search, self.b_refresh):
            b.config(state="disabled" if running else "normal")
        self.b_stop.config(state="normal" if running else "disabled")
        self.G.set_running_dot(self, running)
        if not running:
            self.tools.disable()
            self.wait_progress.end()
            if getattr(self,"mode",None)=="run":self.tools.refresh()
            if self.hit or self.other_shiny:
                self.tools.result()
            if self.other_shiny:
                text = self.handoff_warning or L("已保留另一只闪光，未命中所选目标。请回到游戏查看。", "A different shiny was kept. Return to the game to check it.")
                self.other_shiny = False
        if not running and self.hit:
            text = self.handoff_warning or (L("★ 已命中，点击「回到游戏」继续操作", "★ Target hit. Click Return to game to continue.") if self.manual else L("★ 已命中，回到游戏后按 Ctrl+P 继续", "★ Target hit. Return to the game and press Ctrl+P."))
            self.hit = False
        self.status.config(text=text, fg=self.G.RED if self.out.issue else self.G.NAVY_DK)
        self.refresh_status()

    def discard_predictions(self):
        self.rows = []
        self.tree.delete(*self.tree.get_children())
        self.tools.summary.config(text="")
        self.tools.filter_context=None
        self.executing = None
        self.refresh_status()

    def pump(self):
        try:
            while True:
                line = self.q.get_nowait()
                if line is None and getattr(self,"pending_run",None):
                    extra,index=self.pending_run
                    self.pending_run=None
                    p,self.proc=self.proc,None
                    error=getattr(p,"handoff_error","")
                    if not getattr(p,"released",True) or (p.returncode and not getattr(p,"cancelled",False)):
                        error=L("定位已经变化，请重新读取当前位置。","Position changed. Read the position again.")
                    if not error:
                        error=self.row_unavailable(self.rows[index])
                    self.out.end("stop")
                    self.busy(False,error or "")
                    if error:
                        self.log(error+"\n","err")
                        self.discard_predictions()
                        continue
                    self.executing=index
                    self.start("run",extra)
                    continue
                if line is None:
                    if getattr(self.proc, "cancelled", False):
                        self.out.end("stop")
                        released = getattr(self.proc, "released", True)
                        self.proc = None
                        self.hit = False
                        if self.mode in ("capture", "search"):
                            self.discard_predictions()
                            self.last_note = ""
                        msg = L("已停止，可重新开始", "Stopped. Ready to restart.") if released else L("任务已停止，未确认模拟器已交还按键。请在 Lua 窗口点停止。", "Stopped. If controls are locked, click Stop in the Lua window.")
                        self.log(msg+"\n")
                        self.busy(False, msg)
                        continue
                    code = self.proc.returncode if self.proc else 0
                    if hasattr(self, "quick"):
                        self.quick.completed(self, code)
                    self.tools.ended(code)
                    self.proc = None
                    msg = None
                    if self.mode == "manual" and code == 0:
                        msg = L("请在游戏里走到目标前面、面朝它，再点「读取当前位置」", "Walk up to the target in the game and face it, then click “Read current position”")
                        from automation import static_hunt as S
                        if self.target_key in S.TV_ROAMERS:
                            msg = S.T[self.target_key]["how"]
                        elif self.post_battle_castform():
                            msg = L("打赢女干部，画面回到研究所后点「读取当前位置」。", "Defeat the admin, then click Read current position when the lab reappears.")
                    elif self.mode in ("search", "capture"):
                        if code != 0:
                            self.discard_predictions()
                        elif self.hit:
                            pass
                        elif self.rows:
                            msg = L(f"找到 {len(self.rows)} 个目标 — 点选想要的那只", f"Found {len(self.rows)} targets — pick the one you want")
                        else:
                            msg = L("没有找到目标", "No targets found")
                            if not self.tools.auto_run: messagebox.showwarning(L("没有预测目标", "No predicted targets"), (self.last_note or L("没有结果", "No results")) +
                                                   L("\n\n可以扩大「最大帧数」或放宽条件，再点「重新筛选」。", "\n\nYou can widen the “Search range” or loosen the conditions, then click “Filter again”."),
                                                   parent=self.win)
                    elif self.mode == "run" and code != 0 and self.executing is not None \
                            and self.executing < len(self.rows):
                        self.hit = False
                        msg = self.last_note or L("本次未命中，刷新后再试", "Missed this time; refresh and try again")
                        self.rows[self.executing]["unavailable"] = msg
                    if code:
                        msg = self.out.failed(self.mode, getattr(self, "last_note", ""), code)
                    else:
                        self.out.end()
                    self.last_note = ""
                    self.busy(False, msg or (L("完成", "Done") if code == 0 else L("已结束", "Finished")))
                    continue
                if line.startswith("STATIC\t"):
                    try:
                        data = json.loads(line[7:])
                    except json.JSONDecodeError:
                        # Cancellation can leave a partial final log record.
                        continue
                    self.show_target(data)
                    continue
                if line.startswith("ROW\t"):
                    try:
                        data = json.loads(line[4:])
                    except json.JSONDecodeError:
                        # Cancellation can leave a partial final log record.
                        continue
                    self.add_row(data)
                    self.status.config(text=L(f"已找到 {len(self.rows)} 个目标…", f"Found {len(self.rows)} targets…"))
                    continue
                if self.tools.feed(line):continue
                self.wait_progress.feed(line, len(self.rows))
                if line.startswith(L("[进度]", "[Progress]")):
                    self.status.config(text=line.strip().split("]", 1)[-1].strip() + L(f"，已找到 {len(self.rows)} 个", f", {len(self.rows)} found"))
                    continue
                if line.startswith((L("[重启]", "[Reset]"), L("[等待]", "[Waiting]"), L("[录制]", "[Recording]"))):
                    self.status.config(text=line.strip().split("]", 1)[-1].strip())
                    continue
                if line.startswith(L("[错误]", "[Error]")) or L("没有满足条件的目标", "no targets meet the conditions") in line:
                    self.last_note = line.strip()
                    self.note_open = line.startswith(L("[错误]", "[Error]"))
                elif getattr(self, "note_open", False) and not line.startswith("["):
                    self.last_note += "\n" + line.rstrip()   # the advice printed under an error
                else:
                    self.note_open = False
                tag = "ok" if (L("[成功]", "[Success]") in line or L("[完成]", "[Done]") in line) else \
                    "err" if (L("[错误]", "[Error]") in line or L("[失败]", "[Failed]") in line) else None
                self.log(line, tag)
                if L("[成功]", "[Success]") in line:
                    self.hit = True
                if line.startswith(L("[保留闪光]", "[Other shiny]")):
                    self.other_shiny = True
                if line.startswith(L("[按键交还]", "[Input handoff]")):
                    self.handoff_warning = line.split("]", 1)[1].strip()
                if L("[手动操作]", "[Manual]") in line:
                    self.manual = True
        except queue.Empty:
            pass
        if time.time() >= self.next_check:
            self.refresh_status()
            self.next_check = time.time() + 1
        if self.win.winfo_exists():
            self.win.after(100, self.pump)

    def stop(self):
        self.pending_run=None
        if self.proc:
            self.tools.disable()
            self.wait_progress.end()
            self.status.config(text=L("正在停止…", "Stopping…"))
            from worker_control import cancel
            self.pending_run = None
            cancel(self.proc)
            self.log(L("\n[正在停止] 等待任务退出…\n", "\n[Stopping] Waiting for worker exit…\n"))
