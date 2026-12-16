"""「表里 ID 刷取」: start a brand-new game from a clean ROM and get the trainer
ID (TID) and secret ID (SID) the user asked for, only through normal button
presses, frame timing and savestates. Game memory is only read.

How the games make the IDs (pret pokefirered / pokeemerald, confirmed in VBA-RR):
  * The player naming screen starts hardware Timer1. When the name is confirmed
    and the screen has faded out, SeedRngAndSetTrainerId() reads Timer1: that
    value is the TID and also becomes the new RNG state.
  * The RNG then advances once per frame. After the professor's last line and
    the shrink animation, NewGameInitData() draws one Random(): its value is
    the SID.

So the search runs in two stages:
  1. TID: from a checkpoint on the naming screen (cursor on OK), try pressing A
     on successive frames. Timer1 at the press frame is read directly; the fade
     adds a cycle count d that varies from frame to frame but stays in a
     measured window, so only frames whose Timer1 + d could equal the target
     are tried (save, press, read the reseed, load back). The bridge does this
     loop itself (TIDSCAN).
  2. SID: from a checkpoint on the professor's last line, the RNG sequence is
     known exactly; two calibration presses give the fixed delay between the A
     press and the SID draw, so the waiting time for the wanted SID is computed,
     not searched.
Then the intro is finished, the game is saved with the in-game save menu, the
written .sav is parsed and booted again, and the IDs are checked once more.
"""
import datetime
import json
import os
import shutil
import struct
import time

from app_paths import ROOT
from i18n import L  # noqa: E402

MUL, ADD = 0x41C64E6D, 0x6073

# Observed in VBA-RR with the Japanese ROMs (see logs/tid_shots for the screens).
GAMES = {
    "BPRE": {
        "name": L("火红", "FireRed"),
        "rng": 0x03005000, "cb2": 0x030030F4, "tasks": 0x03005090, "sb2_ptr": 0x0300500C,
        "cb2_speech": 0x0812EB11, "cb2_naming": 0x0809FB71, "cb2_overworld": 0x080565B5,
        "task_gender": 0x0812FFA5, "task_name_confirm": 0x08130555, "task_rival_list": 0x08130325,
        "task_final": 0x081308D1, "task_shrink": 0x08130BA9,
        # rival list: option 0 = 「NEW NAME」 (opens the naming screen);
        # the rival's name is kept in SaveBlock1 +0x3A4C (observed live)
        "sb1_ptr": 0x03005008, "rival_name": 0x3A4C,
        # US: the last line of the speech closes by itself; the checkpoint is
        # the page before it (see search_sid_auto)
        "final_auto": True,
        "boot": "START:3,_:60",
        "kbd_x": 0x0202066A, "kbd_y": 0x0202066C,     # naming cursor cell (US FireRed, tools/tid_findcursor.py)
        # start menu of a new game: バッグ / name / レポート / せってい / とじる
        "save_menu": "START:3,_:60,DOWN:3,_:20,DOWN:3,_:30,A:3,_:60",
    },
}
# Emerald JP: Birch intro, no rival naming; the main menu and the speech share
# one screen callback. Observed with tools/tid_explore.py (logs/tid_shots/emtask.png).
GAMES["BPEE"] = {
    "name": L("绿宝石", "Emerald"),
    "rng": 0x03005D80, "cb2": 0x030022C4, "tasks": 0x03005E00, "sb2_ptr": 0x03005D90,
    "cb2_speech": 0x0802F6B1, "cb2_naming": 0x080E4F59, "cb2_overworld": 0x08085E5D,
    "task_gender": 0x08030E39, "task_name_confirm": 0x08031189, "task_rival_list": None,
    "task_final": 0x080314C5, "task_shrink": None,
    "boot": "START:3,_:60",
    "kbd_x": 0x0202065E, "kbd_y": 0x02020660,     # US Emerald (tools/tid_findcursor.py)
    "save_menu": "START:3,_:60,DOWN:3,_:20,DOWN:3,_:30,A:3,_:60",
    "save_wait": 900,                              # the truck ride locks the controls first
}

# LeafGreen JP: same RAM layout; its code is 0x28 bytes lower for every
# routine used here (observed with tools/tid_explore.py, logs/tid_shots).
GAMES["BPGE"] = dict(GAMES["BPRE"], name=L("叶绿", "LeafGreen"),
                     cb2_speech=0x0812EAE9, cb2_naming=0x0809FB45, cb2_overworld=0x080565B5,
                     task_gender=0x0812FF7D, task_name_confirm=0x0813052D, task_rival_list=0x081302FD,
                     task_final=0x081308A9, task_shrink=0x08130B81)

# Ruby / Sapphire JP (observed with tools/tidlab.py, logs/tid_shots/f_sheet.png,
# h_sheet.png): no Timer1. pret pokeruby InitPlayerTrainerId:
# (Random() << 16) | Random() in CB2_NewGame, after A on Birch's last line
# 「では また あとで あおう!」. Measured: from the RNG state of the press
# frame, advance 76 -> SID (high half), 77 -> TID; +1 per frame there
# (3000/3000). So TID and SID are consecutive outputs of one sequence: a
# chosen TID is one wait on that line (no search over the naming screen);
# a chosen TID *and* SID is practically unreachable. The save blocks are at
# fixed addresses. The naming keyboard is the FireRed one (same codes, same
# cells) but opens on the katakana page and its buttons are column 19.
GAMES["AXVE"] = {
    "name": L("红宝石", "Ruby"), "rs": True,
    "rng": 0x03004818, "cb2": 0x03001774, "tasks": 0x03004B20, "sb2_addr": 0x02024EA4,
    "cb2_speech": 0x080096C5, "cb2_naming": 0x080B5AA1, "cb2_overworld": 0x080543A5,
    "task_gender": 0x0800A7D5, "task_name_confirm": 0x0800AB71, "task_rival_list": None,
    "task_final": 0x0800AED5, "task_shrink": None,
    "boot": "START:3,_:60",
    "kbd_x": 0x02020032, "kbd_y": 0x02020034,     # US Ruby / Sapphire (tools/tid_findcursor.py)
    "save_menu": "START:3,_:60,DOWN:3,_:20,DOWN:3,_:30,A:3,_:60",
    "save_wait": 900,                              # the truck ride, as in Emerald
}
GAMES["AXPE"] = dict(GAMES["AXVE"], name=L("蓝宝石", "Sapphire"), cb2_overworld=0x080543A9)

# US (international) Gen 3 character codes, as stored in SaveBlock2.
from rng.rom_data import _EN as _EN_CODES  # noqa: E402
CODECHAR = dict(_EN_CODES)
CHARCODE = {v: k for k, v in CODECHAR.items()}
NAME_MAX = 7                     # PLAYER_NAME_LENGTH (US)

# US naming keyboard, measured in the game (tools/tid_kbmap.py): three pages in
# SELECT order from the page the screen opens on; letters / symbols in the
# left columns, the PAGE / BACK / OK buttons in the last column.
PAGES = ("p0", "p1", "p2")
_layouts = {}


def keyboard_pages(code="BPRE"):
    """{page: rows x cols of glyph or None} as measured for this game."""
    if code not in _layouts:
        import json
        path = os.path.join(ROOT, "config", f"keyboard_{code}.json")
        if not os.path.exists(path):
            path = os.path.join(ROOT, "config", "keyboard_BPRE.json")    # same keyboard in LeafGreen
        with open(path, encoding="utf-8") as source:
            doc = json.load(source)
        _layouts[code] = {p: [[CODECHAR.get(int(c, 16)) if c else None for c in row] for row in doc[p]]
                          for p in PAGES}
    return _layouts[code]


def button_col(code="BPRE"):
    """First column with no character on any page (the button strip)."""
    pages = keyboard_pages(code)
    w = len(next(iter(pages.values()))[0])
    for x in range(w):
        if all(row[x] is None for rows in pages.values() for row in rows):
            return x
    return w


def page_label(code, page):
    """「ABC」 / 「abc」 / 「!?」 from the page's contents."""
    chars = "".join(g for row in keyboard_pages(code)[page] for g in row if g)
    if any(c.isupper() for c in chars):
        return "ABC"
    if any(c.islower() for c in chars):
        return "abc"
    return "123 / !?"


def normalize_name(name):
    return name


def name_keys(name, code="BPRE"):
    """For each character: the list of (page, row, col) cells that type it.
    Raises ValueError for characters the keyboard does not have."""
    if not 1 <= len(name) <= NAME_MAX:
        raise ValueError(L(f"名字需要 1～{NAME_MAX} 个字符", f"The name needs 1-{NAME_MAX} characters"))
    where = {}
    for p, rows in keyboard_pages(code).items():
        for y, row in enumerate(rows):
            for x, g in enumerate(row):
                if g:
                    where.setdefault(g, []).append((p, y, x))
    keys = []
    for ch in name:
        cells = where.get(ch)
        if not cells:
            raise ValueError(L(f"「{ch}」不能用：游戏的命名键盘上没有这个字符", f"“{ch}” cannot be used: it is not on the game's naming keyboard"))
        keys.append(cells)
    return keys


def keyboard_inputs(name, code="BPRE"):
    """Validation only (the real typing is closed-loop, see TidSidRunner.type_name)."""
    return name_keys(name, code)


def encode_name(name):
    out = [CHARCODE[ch] for ch in name]
    return bytes(out + [0xFF] * (8 - len(out)))[:8]


def decode_name(raw):
    s = ""
    for b in raw:
        if b == 0xFF:
            break
        s += CODECHAR.get(b, "?")
    return s


def lc_next(s):
    return (s * MUL + ADD) & 0xFFFFFFFF


class Stop(RuntimeError):
    """A failure with a user-facing Chinese message."""


class TidSidRunner:
    def __init__(self, rom_path, log=print, status=None):
        from rng.rom_data import RomData
        self.rom_path = rom_path
        self.code = RomData(rom_path).code
        if self.code not in GAMES:
            raise Stop(L(f"这个 ROM（{self.code}）暂不支持表里 ID 刷取。", f"Trainer ID generation is not supported for this ROM ({self.code}) yet."))
        self.g = GAMES[self.code]
        self.say = log
        self.status = status or (lambda **k: None)
        self.c = None
        self.v = None
        self.t0 = time.time()
        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        os.makedirs(os.path.join(ROOT, "logs"), exist_ok=True)
        self.logpath = os.path.join(ROOT, "logs", f"tidsid_{self.code}_{stamp}.jsonl")

    # ------------------------------------------------------------ helpers
    def record(self, kind, **data):
        data = {"t": datetime.datetime.now().isoformat(timespec="seconds"), "kind": kind, **data}
        with open(self.logpath, "a", encoding="utf-8") as f:
            f.write(json.dumps(data, ensure_ascii=False) + "\n")

    def u32(self, addr):
        return int.from_bytes(self.c.read(addr, 4), "little")

    def cb2(self):
        return self.u32(self.g["cb2"])

    def tasks(self):
        raw = self.c.read(self.g["tasks"], 40 * 16)
        return {struct.unpack_from("<I", raw, 40 * t)[0] for t in range(16) if raw[40 * t + 4]}

    def sb2(self):
        if self.g.get("sb2_addr"):
            return self.g["sb2_addr"]
        return self.u32(self.g["sb2_ptr"])

    def phase(self, text, pct=None):
        self.say(L(f"[阶段] {text}", f"[Stage] {text}"))
        self.status(phase=text, elapsed=int(time.time() - self.t0))
        if pct is not None:
            self.say(L(f"[进度] {pct} {text}", f"[Progress] {pct} {text}"))

    # ------------------------------------------------------------ steps
    def launch(self):
        """Fresh power-on from a ROM copy that has no battery save."""
        import main as m
        work = os.path.join(ROOT, "work", "tid")
        os.makedirs(work, exist_ok=True)
        rom = os.path.join(work, f"newgame_{self.code}.gba")
        shutil.copy(self.rom_path, rom)
        self.rom_copy = rom
        stem = os.path.splitext(os.path.basename(rom))[0]
        self.battery = os.path.join(ROOT, "emulator", "vba-rr", "battery", stem + ".sav")
        for f in (self.battery,):
            if os.path.exists(f):
                os.remove(f)
        self.v, self.c = m.launch(rom, sav=os.path.join(work, "__no_save__.sav"))
        self.c.set_fast(True)      # all automatic from here: no need to watch at 1x
        if os.path.exists(self.battery):
            raise Stop(L("模拟器带着存档启动了，无法从新游戏开始。", "The emulator started with a save, so a new game cannot be started."))
        info = self.c.call("INFO")
        if info.get("code") != self.code:
            raise Stop(L(f"模拟器里的游戏是 {info.get('code')}，不是 {self.code}。", f"The game in the emulator is {info.get('code')}, not {self.code}."))
        self.c.call("SETRNG", "%08X" % self.g["rng"])

    def to_speech(self):
        self.phase(L("跳过开机动画，进入标题画面并开始新游戏", "Skipping the intro, reaching the title screen and starting a new game"), 3)
        for _ in range(80):
            self.c.call("INPUTS", self.g["boot"])
            if self.cb2() == self.g["cb2_speech"]:
                return
        raise Stop(L("没能从标题画面进入新游戏（ROM 可能不是纯净的原版，或带有存档）。", "Could not start a new game from the title screen (the ROM may not be a clean original, or it has a save)."))

    def to_naming(self, gender):
        self.phase(L("自动推进博士开场剧情", "Advancing the professor's opening automatically"), 6)
        chosen = False
        for _ in range(120):
            if not chosen and self.g["task_gender"] in self.tasks():
                # once only: the menu task can linger a moment after the choice
                self.say(L("[开场] 选择主角性别：", "[Opening] Choosing the player's gender: ") + (L("女孩", "Girl") if gender == "F" else L("男孩", "Boy")))
                self.c.call("INPUTS", "_:30," + ("DOWN:3,_:20," if gender == "F" else "") + "A:3,_:150")
                chosen = True
                continue
            if self.cb2() == self.g["cb2_naming"]:
                return
            self.c.call("INPUTS", "A:3,_:150")
        raise Stop(L("没有到达主角命名画面。", "Did not reach the player naming screen."))

    def _cursor(self):
        return self.c.read(self.g["kbd_x"], 1)[0], self.c.read(self.g["kbd_y"], 1)[0]

    def _move_to(self, tx, ty, w=20, h=4, btn=17):
        trail = []
        for _ in range(80):
            x, y = self._cursor()
            trail.append((x, y))
            if (x, y) == (tx, ty):
                return
            # never wrap horizontally: from column `btn` on is the button strip,
            # where up/down jump between buttons instead of rows
            if y != ty and x < btn:
                down = (ty - y) % h <= (y - ty) % h
                self.c.call("INPUTS", ("DOWN" if down else "UP") + ":3,_:14")
            else:
                self.c.call("INPUTS", ("RIGHT" if tx > x else "LEFT") + ":3,_:14")
        self.record("cursor_fail", target=[tx, ty], trail=trail[-12:])
        raise Stop(L("命名键盘的光标没有移动到预期位置。", "The naming keyboard cursor did not move to the expected position."))

    def _type(self, name):
        """Closed-loop typing: the cursor cell is read back from memory after
        every move, so a dropped key press cannot type the wrong character."""
        self.c.call("INPUTS", "_:60")
        order = PAGES
        page = order[0]
        for cells in name_keys(name, self.code):
            p, ty, tx = next((cell for cell in cells if cell[0] == page), cells[0])
            while page != p:                   # SELECT cycles the pages in `order`
                self.c.call("INPUTS", "SELECT:3,_:40")
                page = order[(order.index(page) + 1) % len(order)]
            self._move_to(tx, ty, h=len(keyboard_pages(self.code)[p]), btn=button_col(self.code))
            self.c.call("INPUTS", "A:3,_:20")
        self.c.call("INPUTS", "START:3,_:40")

    def type_name(self, name):
        self.phase(L(f"输入主角姓名「{name}」", f"Typing the player name “{name}”"), 10)
        self._type(name)
        self.c.call("MSAVE", "naming")
        # Probe once: confirm, read the stored name, go back. Catches typing
        # errors before the long TID search.
        self.c.chain("MLOAD naming", "INPUTS A:1", "WAITCHANGE %08X 4 300" % self.g["cb2"])
        got = self.c.read(self.sb2(), 8)
        self.c.call("MLOAD", "naming")
        if got[:len(name) + 1] != encode_name(name)[:len(name) + 1]:
            self.record("name_mismatch", want=encode_name(name).hex(), got=got.hex())
            raise Stop(L(f"姓名输入结果是“{decode_name(got)}”，与“{name}”不一致，已停止。", f"The name came out as “{decode_name(got)}”, not “{name}”; stopped."))
        gender = self.c.read(self.sb2() + 8, 1)[0]
        self.record("name_ok", name=name, gender=gender)
        return gender

    SLOT_NAMING = 1            # file savestates (shared by the helper emulators)
    # A press within NEAR of the target TID is repeated up to NEAR_RETRIES
    # times (the same press varies by a few counts; see TIDSCAN).
    NEAR, NEAR_RETRIES = 16, 80
    NEAR_GAIN = 2              # measured speed-up of the near-miss retries (for the ETA)

    def _start_helpers(self, n, frame_skip=False):
        """frame_skip: helpers start with VBA's frameSkip=9 (they are minimised;
        emulation is identical, only drawing is skipped: ~1.8x faster frames).
        The setting is put back right after they have started."""
        import re
        import main as m
        ini = os.path.join(os.path.dirname(m.VBA), "vba.ini")
        old = open(ini, "rb").read()
        if frame_skip:
            text = old.decode("mbcs")
            open(ini, "wb").write(re.sub(r"(?m)^frameSkip=.*$", "frameSkip=9", text).encode("mbcs"))
        try:
            return self._start_helpers_inner(n)
        finally:
            if frame_skip:
                cur = open(ini, "rb").read().decode("mbcs")
                restored = re.sub(r"(?m)^frameSkip=.*$", lambda _: re.search(r"(?m)^frameSkip=.*$",
                                  old.decode("mbcs")).group(), cur)
                open(ini, "wb").write(restored.encode("mbcs"))

    def _start_helpers_inner(self, n):
        """Extra VBA-RR instances of this project's copy, each with its own IPC
        folder, for a parallel TID search. They only load savestates, press
        buttons and read memory, like the main one."""
        from emulator.controller import Controller
        from emulator.launcher import VbaProcess
        import main as m
        base0 = os.environ["GBA_AGENT_IPC_BASE"]
        helpers = []
        for i in range(1, n):
            base = os.path.join(base0, f"helper{i}")
            os.makedirs(os.path.join(base, "ipc"), exist_ok=True)
            ctl = Controller(timeout=1800, ipc=os.path.join(base, "ipc"))
            ctl.reset_ipc()
            v = VbaProcess(m.VBA, self.rom_copy, ROOT, ipc_base=base).start()
            time.sleep(0.5)
            v.run_lua(os.path.join(ROOT, "emulator", "lua_bridge.lua"))
            try:
                ctl.wait_ready(timeout=30)
            except Exception:
                v.kill()
                continue
            ctl.call("SETRNG", "%08X" % self.g["rng"])
            try:
                from emulator.launcher import u
                u.ShowWindow(v.main, 6)          # minimise: nothing to watch there
            except Exception:
                pass
            helpers.append((v, ctl))
        return helpers

    def _run_parallel(self, ctls, nchunks, chunk, make_cmds, on_result, progress=None, start_state=None):
        """Run chunk i = [i*chunk, (i+1)*chunk) of frames after the naming
        checkpoint on whichever emulator is free. make_cmds(idx, start) gives the
        commands to run from the state at `start`; on_result(idx, start, resp)
        returns True to stop everything. Each emulator keeps its own position."""
        import threading
        lock = threading.Lock()
        st = {"next": 0, "stop": False, "error": None}

        def work(idx, ctl):
            try:
                ctl.chain(f"MLOAD {start_state}" if start_state else f"LOAD {self.SLOT_NAMING}", "MSAVE pos")
                pos = 0
                while True:
                    with lock:
                        if st["stop"] or st["error"] or st["next"] >= nchunks:
                            return
                        ci = st["next"]
                        st["next"] += 1
                    start = ci * chunk
                    cmds = ["MLOAD pos"] + ([f"IDLE {start - pos}"] if start > pos else []) + make_cmds(idx, start)
                    rr = ctl.chain(*cmds, timeout=3600)[-1]
                    if on_result(idx, start, rr):
                        with lock:
                            st["stop"] = True
                        return
                    if st["stop"] or st["error"]:     # another emulator finished: send nothing more
                        return
                    ctl.call("MSAVE", "pos")          # the command ended at start + chunk
                    pos = start + chunk
            except Exception as e:                    # aborted / emulator closed
                with lock:
                    if not st["stop"] and idx == 0:
                        st["error"] = e

        threads = [threading.Thread(target=work, args=(i, ctl), daemon=True) for i, ctl in enumerate(ctls)]
        for t in threads:
            t.start()
        while any(t.is_alive() for t in threads):
            time.sleep(2)
            if progress:
                progress()
            if st["stop"] or st["error"]:
                # stop the others' current chunk and wait until every thread has
                # really ended: a thread still talking to the main emulator would
                # overwrite the next command (the TID press) and it never answers
                for ctl in ctls:
                    open(os.path.join(ctl.ipc, "abort.txt"), "w").close()
                for t in threads:
                    t.join()
                break
        for ctl in ctls:
            try:
                os.remove(os.path.join(ctl.ipc, "abort.txt"))
            except OSError:
                pass
        if st["error"]:
            raise st["error"]

    def measure_delays(self, ctls, n, chunk=400):
        """Fade delay d(k) for every frame k < n after the naming checkpoint."""
        out = [None] * n

        def cmds(idx, start):
            return ["TIDMAP %d %d %s" % (min(chunk, n - start), 2 + idx, os.path.join(ctls[idx].ipc, "dmap.bin"))]

        def got(idx, start, rr):
            raw = open(os.path.join(ctls[idx].ipc, "dmap.bin"), "rb").read()
            vals = struct.unpack("<%dH" % (len(raw) // 2), raw)
            out[start:start + len(vals)] = vals
            return False
        done = lambda: self.say(L("[进度] 13 测量命名画面的时机表：%d/%d 帧", "[Progress] 13 Measuring the naming screen's timing table: %d/%d frames") % (sum(v is not None for v in out), n))
        self._run_parallel(ctls, (n + chunk - 1) // chunk, chunk, cmds, got, done)
        return out

    def search_tid(self, target, max_minutes=90, workers=None):
        """Stage 1 on several emulators at once.

        Timer1 at a press frame is read directly; the exit fade adds a cycle
        count that varies frame to frame inside a measured window (it cannot be
        predicted: it follows the music, and VBA-RR savestates do not restore
        the sound/DMA timing, so a table measured once does not carry over).
        So each emulator walks its own range of frames and presses only where
        target - Timer1 falls in the window (about half the frames). Helper
        emulators run with frame skip (no drawing) for speed.
        target = -1 accepts the first TID tested (tests only)."""
        self.phase(L(f"搜索表 ID {target:05d}（在命名画面测试按确定的时机）", f"Searching for TID {target:05d} (testing when to press Confirm on the naming screen)"), 12)
        c = self.c
        r = c.chain("MLOAD naming", "TIDSCAN 70000 240 0 65535 9", timeout=600)[1]
        dmin, dmax = int(r["dmin"]), int(r["dmax"])
        lo, hi = dmin - 4000, dmax + 4000
        self.record("tid_window", dmin=dmin, dmax=dmax)
        c.chain("MLOAD naming", f"SAVE {self.SLOT_NAMING}")
        if workers is None:
            workers = max(1, min(8, (os.cpu_count() or 2) // 2))
        helpers = self._start_helpers(workers, frame_skip=True) if workers > 1 else []
        ctls = [c] + [h[1] for h in helpers]
        self.say(L(f"[信息] 并行搜索：{len(ctls)} 个模拟器", f"[Info] Parallel search: {len(ctls)} emulators"))
        # one test hits with probability ~1 / (window width) (the observed
        # fade spread); used for the expected remaining time shown to the user
        width = max(1000, dmax - dmin) / self.NEAR_GAIN
        chunk = 1000
        st = {"tries": 0, "frames": 0, "found": None, "last": -1, "t1": time.time()}
        deadline = time.time() + max_minutes * 60

        def cmds(idx, start):
            if time.time() > deadline:
                return ["PING"]
            return ["TIDSCAN %d %d %d %d %d %d %d" % (target, chunk, lo % 65536, hi % 65536, 2 + idx,
                                                      self.NEAR, self.NEAR_RETRIES)]

        def got(idx, start, rr):
            if "tries" not in rr:                 # past the deadline
                return True
            st["tries"] += int(rr["tries"])
            st["frames"] += chunk
            st["last"] = int(rr.get("last", -1))
            if rr["found"] == "1":
                st["found"] = {"k": start + int(rr["k"]), "slot": 2 + idx, "j": int(rr["j"]), "tid": int(rr["tid"])}
                return True
            return False

        def prog():
            el = time.time() - st["t1"]
            rate = st["tries"] / el if el > 5 else 0
            eta = L(f"，按当前速度平均约 {max(1, int(width / rate / 60))} 分钟命中（不保证）", f", about {max(1, int(width / rate / 60))} minutes on average at the current speed (no guarantee)") if rate else ""
            self.say(L(f"[进度] {14 + min(46, int(46 * el / (max_minutes * 60)))} 表ID：已测试 {st['tries']} 次"
                     f"（推进 {st['frames']} 帧，{len(ctls)} 个模拟器{eta}）", f"[Progress] {14 + min(46, int(46 * el / (max_minutes * 60)))} TID: {st['tries']} tries ({st['frames']} frames advanced, {len(ctls)} emulators{eta})"))
            self.status(tries=st["tries"], frames=st["frames"], last_tid=st["last"],
                        elapsed=int(time.time() - self.t0),
                        eta=(int(width / rate) if rate else None))
        fast = c._frameskip(9)             # the main emulator also skips drawing while searching
        try:
            self._run_parallel_from(ctls, 0, 10_000_000 // chunk, chunk, cmds, got, prog)
        finally:
            if fast:
                c._frameskip(0)
            for v, _ in helpers:
                v.kill()
        if not st["found"]:
            self.record("tid_timeout", tries=st["tries"], frames=st["frames"])
            raise Stop(L(f"{max_minutes} 分钟内没有得到表 ID {target:05d}（已测试 {st['tries']} 次）。"
                       "表 ID 只能逐帧实测，这次运气不好；可以重新开始，或换一个表 ID。", f"No TID {target:05d} within {max_minutes} minutes ({st['tries']} tries). The TID can only be tested frame by frame and luck was bad this time; start again or choose another TID."))
        f = st["found"]
        self.record("tid_found", k=f["k"], tries=st["tries"], workers=len(ctls))
        self.say(L(f"[搜索] 命名画面第 {f['k']} 帧按确定可得到表 ID {f['tid']:05d}（共测试 {st['tries']} 次）", f"[Search] Pressing Confirm at frame {f['k']} of the naming screen gives TID {f['tid']:05d} ({st['tries']} tries in total)"))
        self.tid_hit = f
        return {"k": f["k"], "tries": st["tries"], "tid": f["tid"]}

    def _run_parallel_from(self, ctls, base, nchunks, chunk, make_cmds, on_result, progress=None):
        """_run_parallel for frames base + [0, nchunks*chunk): each emulator's
        position state 'pos' is reset to the naming checkpoint + base first."""
        for ctl in ctls:
            ctl.chain(f"LOAD {self.SLOT_NAMING}", f"IDLE {base}" if base else "PING", "MSAVE pos0", timeout=3600)
        self._run_parallel(ctls, nchunks, chunk, make_cmds, on_result, progress, start_state="pos0")

    def commit_tid(self, target):
        # replay exactly what the hitting emulator tested: load its anchor file
        # slot, run j idle frames, press A
        # VBA-RR does not restore Timer1 to the exact cycle on load: the same
        # load + press gives TIDs a few counts apart (measured: 39365..39372 for
        # one state). The target is one of them, so the press is repeated from
        # the same state until the game generates exactly the target.
        f = self.tid_hit
        seen = {}
        tid = None
        for attempt in range(1, 1001):
            tid = int(self.c.call("TIDPRESS", f["slot"], f["j"])["tid"])
            seen[tid] = seen.get(tid, 0) + 1
            if tid == target:
                break
        self.record("tid_commit", k=f["k"], slot=f["slot"], j=f["j"], got=tid, attempts=attempt,
                    seen={str(k): v for k, v in seen.items()})
        if tid != target:
            raise Stop(L(f"确认姓名后表 ID 是 {tid}，与搜索结果不一致（校准失败）。", f"After confirming the name the TID is {tid}, not the search result (calibration failed)."))
        self.record("tid_commit", tid=tid)
        self.status(tid=tid, seed=L("%08X（以表 ID 重新播种）", "%08X (reseeded with the TID)") % tid)
        self.say(L(f"[结果] 表 ID 已确定：{tid:05d}", f"[Result] TID fixed: {tid:05d}"))

    def rival_stored(self):
        sb1 = self.u32(self.g["sb1_ptr"])
        return self.c.read(sb1 + self.g["rival_name"], 8)

    def name_rival(self, rival):
        """At the rival list: 「NEW NAME」, type the name on the same
        keyboard, confirm, and check what the game stored (2 tries)."""
        c, g = self.c, self.g
        c.call("INPUTS", "_:60")
        c.call("MSAVE", "rival")
        for attempt in range(2):
            c.call("MLOAD", "rival")
            c.call("INPUTS", "A:3,_:150")
            for _ in range(10):
                if self.cb2() == g["cb2_naming"]:
                    break
                c.call("INPUTS", "_:60")
            else:
                raise Stop(L("选「NEW NAME」后没有出现劲敌命名画面。", "No rival naming screen after choosing “NEW NAME”."))
            self.say(L(f"[开场] 输入劲敌名字「{rival}」", f"[Opening] Typing the rival name “{rival}”"))
            self._type(rival)
            c.call("INPUTS", "A:3,_:200")
            got = self.rival_stored()
            if got[:len(rival) + 1] == encode_name(rival)[:len(rival) + 1]:
                self.record("rival_ok", rival=rival)
                return
            self.record("rival_mismatch", want=encode_name(rival).hex(), got=got.hex(), attempt=attempt)
        raise Stop(L(f"劲敌名字输入结果是“{decode_name(got)}”，与“{rival}”不一致，已停止。", f"The rival name came out as “{decode_name(got)}”, not “{rival}”; stopped."))

    def to_final_line(self, rival_index=1, rival_name=None):
        """From the end of naming to the professor's last line; leaves memory
        state 'final' (text shown, A not pressed)."""
        self.phase(L("自动推进剩余剧情（确认姓名、劲敌名字）", "Advancing the rest of the opening (confirming the names)"), 65)
        c, g = self.c, self.g
        rival_done = False
        for _ in range(200):
            t = self.tasks()
            if g["task_rival_list"] and g["task_rival_list"] in t and not rival_done:
                if rival_name:
                    self.name_rival(rival_name)
                else:
                    c.call("INPUTS", "DOWN:3,_:20," * rival_index + "A:3,_:150")
                rival_done = True
                continue
            if g["task_final"] in t:
                if g.get("final_auto"):
                    return self._to_page_before_last()
                c.call("INPUTS", "_:60")
                c.call("MSAVE", "final")
                c.call("INPUTS", "A:3,_:150")
                t2 = self.tasks()
                if g["task_shrink"] in t2 or g["task_final"] not in t2:
                    c.call("MLOAD", "final")
                    return
                continue
            c.call("INPUTS", "A:3,_:150")
        raise Stop(L("没有到达博士的最后一句话。", "Did not reach the professor's last line."))

    def _to_page_before_last(self):
        """US FRLG: the last page of the speech closes by itself, so the SID
        depends on when A is pressed on the page before it. Saves that page
        (60 frames after it appeared) as memory state 'final'."""
        c, g = self.c, self.g
        k = 0
        while k < 16:
            c.call("INPUTS", "_:60")
            c.call("MSAVE", f"page{k}")
            c.call("INPUTS", "A:3,_:150")
            t2 = self.tasks()
            k += 1
            if g["task_shrink"] in t2 or g["task_final"] not in t2:
                break
        if k < 2:
            raise Stop(L("没有找到博士最后两句话。", "Could not find the professor's last two lines."))
        c.chain(f"MLOAD page{k - 2}", "MSAVE final", "MLOAD final")
        self.record("final_page", pages=k, used=k - 2)

    def search_sid_auto(self, target, max_wait=600_000):
        """US FRLG stage 2: calibrate the offset from the press frame's seed,
        record the page's seeds frame by frame, pick the press frame."""
        self.phase(L("校准里 ID 的生成时机", "Calibrating when the SID is generated"), 70)
        offs = []
        for w in (0, 9):
            r = self.c.chain("MLOAD final", f"IDLE {w}", "SEED", "INPUTS A:1",
                             "WAITVAL %08X %08X 8000" % (self.g["cb2"], self.g["cb2_overworld"]), timeout=900)
            press = int(r[2]["seed"], 16)
            sid = struct.unpack("<H", self.c.read(self.sb2() + 0x0C, 2))[0]
            s, off = press, None
            for n in range(1, 20000):
                s = lc_next(s)
                if s >> 16 == sid:
                    off = n
                    break
            offs.append(off)
            self.record("sid_calibration", wait=w, press=f"{press:08X}", sid=sid, offset=off)
        if offs[0] is None or offs[0] != offs[1]:
            raise Stop(L(f"里 ID 的生成时机无法唯一确定（{offs}），校准失败。", f"When the SID is generated cannot be pinned down ({offs}); calibration failed."))
        off = offs[0]
        self.say(L(f"[校准] 在倒数第二句按 A 后第 {off} 次随机数生成里 ID（2/2 一致）",
                   f"[Calibration] The SID is random number {off} after pressing A on the second-to-last line (2/2 agree)"))
        if target is None:
            return 0
        self.phase(L(f"计算里 ID {target:05d} 需要等待的帧数", f"Calculating how many frames to wait for SID {target:05d}"), 74)
        from emulator.controller import IPC
        from rng.emerald_rng import advance
        done = 0
        for frames in (100_000, max_wait):
            if frames <= done:
                continue
            self.say(L(f"[计算] 录制这句话 {frames} 帧的真实种子序列…", f"[Calculate] Recording the real seed sequence of this line for {frames} frames…"))
            tmp = os.path.join(IPC, "sid_trace.bin")
            self.c.chain("MLOAD final", f"TRACEFILE {frames} {tmp}", timeout=120 + frames / 40, fast=True)
            raw = open(tmp, "rb").read()
            seeds = struct.unpack("<%dI" % (len(raw) // 4), raw)
            for w in range(done, len(seeds)):
                if advance(seeds[w], off) >> 16 == target:
                    self.say(L(f"[计算] 在倒数第二句等待 {w} 帧后按 A，可得到里 ID {target:05d}",
                               f"[Calculate] Waiting {w} frames on the second-to-last line, then pressing A gives SID {target:05d}"))
                    self.record("sid_plan", wait=w, off=off)
                    return w
            done = len(seeds)
        raise Stop(L(f"在 {max_wait} 帧内无法得到里 ID {target}（这个表 ID 下需要更长时间）。", f"SID {target} cannot be reached within {max_wait} frames (this TID needs longer)."))

    def _press_final(self, wait):
        """Load 'final', wait `wait` frames, press A, run until the overworld.
        Returns (tid, sid, seed_at_final)."""
        g = self.g
        r = self.c.chain("MLOAD final", f"IDLE {wait}", "INPUTS A:1",
                         "WAITVAL %08X %08X 6000" % (g["cb2"], g["cb2_overworld"]), timeout=600 + wait / 40)
        sb2 = self.sb2()
        tid, sid = struct.unpack("<HH", self.c.read(sb2 + 0x0A, 4))
        return tid, sid, int(r[0]["seed"], 16)

    def search_sid(self, target, max_wait=4_000_000):
        """Stage 2. Returns the frames to wait on the last line."""
        self.phase(L("校准里 ID 的生成时机", "Calibrating when the SID is generated"), 70)
        cands = []
        s0 = None
        for w in (0, 9):
            tid, sid, s0 = self._press_final(w)
            s, offs = s0, set()
            for n in range(1, 20000):
                s = lc_next(s)
                if s >> 16 == sid and n >= w:
                    offs.add(n - w)
            cands.append(offs)
            self.record("sid_calibration", wait=w, tid=tid, sid=sid, offsets=sorted(offs))
        common = cands[0] & cands[1]
        if len(common) != 1:
            raise Stop(L(f"里 ID 的生成时机无法唯一确定（{sorted(common)}），校准失败。", f"When the SID is generated cannot be pinned down ({sorted(common)}); calibration failed."))
        off = common.pop()
        self.status(seed=L("%08X（博士最后一句话）", "%08X (professor's last line)") % s0)
        self.say(L(f"[校准] 按 A 后第 {off} 次随机数生成里 ID（2/2 一致）", f"[Calibration] The SID is random number {off} after pressing A (2/2 agree)"))
        if target is None:
            return 0
        self.phase(L(f"计算里 ID {target:05d} 需要等待的帧数", f"Calculating how many frames to wait for SID {target:05d}"), 74)
        s = s0
        for n in range(1, off):
            s = lc_next(s)
        for n in range(off, off + max_wait):
            s = lc_next(s)
            if s >> 16 == target:
                wait = n - off
                self.say(L(f"[计算] 在最后一句话等待 {wait} 帧后按 A，可得到里 ID {target:05d}", f"[Calculate] Waiting {wait} frames on the last line, then pressing A gives SID {target:05d}"))
                self.record("sid_plan", wait=wait, off=off)
                return wait
        raise Stop(L(f"在 {max_wait} 帧内无法得到里 ID {target}（这个表 ID 下需要更长时间）。", f"SID {target} cannot be reached within {max_wait} frames (this TID needs longer)."))

    def commit_sid(self, wait, tid_target, sid_target):
        self.phase(L(f"等待 {wait} 帧后按 A 生成里 ID", f"Waiting {wait} frames, then pressing A to generate the SID"), 78)

        def prog(done, total):
            self.say(L(f"[进度] {78 + int(9 * done / max(total, 1))} 里ID：在最后一句话等待 {done}/{total} 帧", f"[Progress] {78 + int(9 * done / max(total, 1))} SID: waiting on the last line {done}/{total} frames"))
            self.status(frames=done, elapsed=int(time.time() - self.t0))
        self.c.on_progress = prog
        try:
            tid, sid, _ = self._press_final(wait)
        finally:
            self.c.on_progress = None
        self.record("sid_commit", wait=wait, tid=tid, sid=sid)
        if tid != tid_target or (sid_target is not None and sid != sid_target):
            raise Stop(L(f"实际得到 表ID {tid:05d} / 里ID {sid:05d}，与目标不一致（校准失败）。", f"Got TID {tid:05d} / SID {sid:05d}, not the target (calibration failed)."))
        self.status(tid=tid, sid=sid)
        self.say(L(f"[结果] 表 ID {tid:05d}  里 ID {sid:05d}", f"[Result] TID {tid:05d}  SID {sid:05d}"))
        return tid, sid

    def _press_final_rs(self, wait):
        """Ruby / Sapphire: load 'final', wait, press A, run to the overworld.
        Returns (tid, sid, seed of the press frame)."""
        g = self.g
        r = self.c.chain("MLOAD final", f"IDLE {wait}", "SEED", "INPUTS A:1",
                         "WAITVAL %08X %08X 6000" % (g["cb2"], g["cb2_overworld"]), timeout=600 + wait / 40)
        tid, sid = struct.unpack("<HH", self.c.read(self.sb2() + 0x0A, 4))
        return tid, sid, int(r[2]["seed"], 16)

    def search_ids_rs(self, tid_target, sid_target=None, max_wait=3_000_000):
        """Ruby / Sapphire: both IDs come from consecutive RNG outputs after
        A on the last line. Calibrate the advance count with two real presses,
        then compute the wait for the target. Returns the wait."""
        self.phase(L("校准表里 ID 的生成时机", "Calibrating when the TID and SID are generated"), 40)
        cands = []
        for w in (0, 9):
            tid, sid, press = self._press_final_rs(w)
            s, offs = press, []
            for n in range(1, 3000):
                s = lc_next(s)
                if s >> 16 == sid and lc_next(s) >> 16 == tid:
                    offs.append(n)
            cands.append(set(offs))
            self.record("rs_calibration", wait=w, tid=tid, sid=sid, press=f"{press:08X}", offsets=offs)
        common = cands[0] & cands[1]
        if len(common) != 1:
            raise Stop(L(f"表里 ID 的生成时机无法唯一确定（{sorted(common)}），校准失败。", f"When the TID/SID are generated cannot be pinned down ({sorted(common)}); calibration failed."))
        off = common.pop()
        s_final = int(self.c.chain("MLOAD final", "SEED")[1]["seed"], 16)
        self.status(seed=L("%08X（博士最后一句话）", "%08X (professor's last line)") % s_final)
        self.say(L(f"[校准] 按 A 后第 {off} 次随机数是里 ID、第 {off + 1} 次是表 ID（2/2 一致）", f"[Calibration] Random number {off} after pressing A is the SID, number {off + 1} the TID (2/2 agree)"))
        what = L(f"表 ID {tid_target:05d}", f"TID {tid_target:05d}") + (L(f" + 里 ID {sid_target:05d}", f" + SID {sid_target:05d}") if sid_target is not None else "")
        self.phase(L(f"计算{what}需要等待的帧数", f"Calculating how many frames to wait for {what}"), 50)
        s = s_final
        for _ in range(off):
            s = lc_next(s)
        for w in range(max_wait):
            t = lc_next(s)
            if t >> 16 == tid_target and (sid_target is None or s >> 16 == sid_target):
                self.say(L(f"[计算] 在最后一句话等待 {w} 帧后按 A，可得到{what}（里 ID {s >> 16:05d}）", f"[Calculate] Waiting {w} frames on the last line, then pressing A gives {what} (SID {s >> 16:05d})"))
                self.record("rs_plan", wait=w, off=off, sid=s >> 16)
                return w
            s = t
            if w and w % 500000 == 0:
                self.say(L(f"[进度] {50 + int(20 * w / max_wait)} 已计算 {w}/{max_wait} 帧", f"[Progress] {50 + int(20 * w / max_wait)} Calculated {w}/{max_wait} frames"))
        if sid_target is not None:
            raise Stop(L(f"红蓝宝石的表 ID 和里 ID 是同一串随机数里连续的两个数，在 {max_wait} 帧内找不到同时满足的；"
                       "请勾选「随机里 ID」，只指定表 ID。", f"In Ruby/Sapphire the TID and SID are two consecutive numbers of one random sequence; nothing within {max_wait} frames meets both. Tick “Random SID” and choose only the TID."))
        raise Stop(L(f"在 {max_wait} 帧内找不到表 ID {tid_target:05d}。", f"TID {tid_target:05d} cannot be found within {max_wait} frames."))

    def commit_rs(self, wait, tid_target, sid_target):
        self.phase(L(f"等待 {wait} 帧后按 A 生成表里 ID", f"Waiting {wait} frames, then pressing A to generate the TID/SID"), 72)

        def prog(done, total):
            self.say(L(f"[进度] {72 + int(15 * done / max(total, 1))} 在最后一句话等待 {done}/{total} 帧", f"[Progress] {72 + int(15 * done / max(total, 1))} Waiting on the last line {done}/{total} frames"))
            self.status(frames=done, elapsed=int(time.time() - self.t0))
        self.c.on_progress = prog
        try:
            tid, sid, _ = self._press_final_rs(wait)
        finally:
            self.c.on_progress = None
        self.record("rs_commit", wait=wait, tid=tid, sid=sid)
        if tid != tid_target or (sid_target is not None and sid != sid_target):
            raise Stop(L(f"实际得到 表ID {tid:05d} / 里ID {sid:05d}，与计算不一致（校准失败）。", f"Got TID {tid:05d} / SID {sid:05d}, not the calculation (calibration failed)."))
        self.status(tid=tid, sid=sid)
        self.say(L(f"[结果] 表 ID {tid:05d}  里 ID {sid:05d}", f"[Result] TID {tid:05d}  SID {sid:05d}"))
        return tid, sid

    def save_game(self):
        self.phase(L("进入游戏，用游戏内菜单「SAVE」存档", "Entering the game and saving with the in-game SAVE menu"), 88)
        # VBA-RR writes the battery file at the moment the game saves. The
        # yes/no box appears only after the text has printed, so A is pressed
        # again every 2 s (A on text only speeds it up; on the box it is "yes")
        # until the file is written.
        before = os.path.getmtime(self.battery) if os.path.exists(self.battery) else None

        def written():
            return os.path.exists(self.battery) and os.path.getmtime(self.battery) != before
        # Controls may still be locked right after the intro (Emerald starts
        # in a moving truck): each round first closes any text with B, waits
        # longer than the round before, then opens the menu again.
        for rnd in range(5):
            self.c.call("INPUTS", "B:3,_:40,B:3,_:40,_:%d" % (self.g.get("save_wait", 240) + 300 * rnd))
            self.c.call("INPUTS", self.g["save_menu"], timeout=300)
            for _ in range(6):
                for _ in range(8):
                    if written():
                        time.sleep(0.5)
                        self.c.call("INPUTS", "_:120")
                        self.record("saved", round=rnd)
                        return
                    self.c.call("INPUTS", "_:15")
                self.c.call("INPUTS", "A:3,_:120")
        raise Stop(L("游戏内存档没有写入存档文件。", "The in-game save was not written to the save file."))

    def verify_save(self, tid, sid, name, out_dir, rival=None):
        self.phase(L("读取存档文件并重新开机验证", "Reading the save file and rebooting to verify"), 93)
        from automation.save_info import read_save
        info = read_save(self.battery)
        raw = open(self.battery, "rb").read()
        if (info["tid"], info["sid"]) != (tid, sid):
            raise Stop(L(f"存档文件里是 {info['tid']}/{info['sid']}，与 {tid}/{sid} 不一致。", f"The save file has {info['tid']}/{info['sid']}, not {tid}/{sid}."))
        os.makedirs(out_dir, exist_ok=True)
        out = os.path.join(out_dir, f"{self.g['name']}_TID{tid:05d}_SID{sid:05d}.sav")
        with open(out, "wb") as f:
            f.write(raw)
        # boot the written save once more and read the IDs from memory
        import main as m
        self.v.kill()
        self.v, self.c = m.launch(os.path.join(ROOT, "work", "tid", f"newgame_{self.code}.gba"), sav=out)
        self.c.set_fast(True)
        self.c.call("SETRNG", "%08X" % self.g["rng"])
        for _ in range(40):
            self.c.call("INPUTS", "START:3,_:60,A:3,_:120")
            if self.cb2() == self.g["cb2_overworld"]:
                break
        else:
            raise Stop(L("用新存档开机后没有进入游戏。", "Did not get into the game after booting with the new save."))
        self.c.call("INPUTS", "_:120")
        sb2 = self.sb2()
        t2, s2 = struct.unpack("<HH", self.c.read(sb2 + 0x0A, 4))
        n2 = decode_name(self.c.read(sb2, 8))
        r2 = decode_name(self.rival_stored()) if self.g.get("rival_name") else None
        self.record("verify", tid=t2, sid=s2, name=n2, rival=r2, file=out)
        if (t2, s2) != (tid, sid):
            raise Stop(L(f"重新开机读到 {t2}/{s2}，与存档不一致。", f"After rebooting it reads {t2}/{s2}, which differs from the save."))
        if rival and r2 != rival:
            raise Stop(L(f"重新开机读到劲敌名字「{r2}」，与「{rival}」不一致。", f"After rebooting the rival name reads “{r2}”, not “{rival}”."))
        self.say(L(f"[验证] 重新开机：{n2}  表ID {t2:05d}  里ID {s2:05d}", f"[Verify] Rebooted: {n2}  TID {t2:05d}  SID {s2:05d}") + (L(f"  劲敌 {r2}", f"  rival {r2}") if r2 else "") + "  ✓")
        return out

    # ------------------------------------------------------------ whole run
    def run(self, tid, sid=None, name="RED", gender="M", rival_index=1, out_dir=None, rival_name=None):
        out_dir = out_dir or os.path.join(ROOT, "output")
        rival_name = (rival_name or "").strip() or None
        self.record("start", code=self.code, tid=tid, sid=sid, name=name, gender=gender, rival=rival_name)
        keyboard_inputs(name, self.code)  # validate the name before launching
        if rival_name:
            if not self.g.get("task_rival_list"):
                raise Stop(L(f"{self.g['name']}的开场没有给劲敌起名，劲敌名字留空即可。", f"The opening of {self.g['name']} does not name a rival; leave the rival name empty."))
            rival_name = normalize_name(rival_name)
            keyboard_inputs(rival_name, self.code)
        self.launch()
        try:
            self.to_speech()
            self.to_naming(gender)
            g_byte = self.type_name(name)
            if g_byte != (1 if gender == "F" else 0):
                raise Stop(L("主角性别没有选对，已停止。", "The player's gender was not chosen correctly; stopped."))
            if self.g.get("rs"):
                stats = {"tries": 0}
                self.to_final_line(rival_index, rival_name)
                wait = self.search_ids_rs(tid, sid)
                t, s = self.commit_rs(wait, tid, sid)
            else:
                stats = self.search_tid(tid)
                self.commit_tid(tid)
                self.to_final_line(rival_index, rival_name)
                wait = self.search_sid_auto(sid) if self.g.get("final_auto") else self.search_sid(sid)
                t, s = self.commit_sid(wait, tid, sid)
            self.save_game()
            path = self.verify_save(t, s, name, out_dir, rival_name)
            elapsed = int(time.time() - self.t0)
            self.status(phase=L("完成", "Done"), tid=t, sid=s, tries=stats["tries"], elapsed=elapsed, result=L("成功", "Success"), save_name=os.path.basename(path))
            self.say(L(f"[完成] 刷取成功：{name}  表ID {t:05d}  里ID {s:05d}；用时 {elapsed // 60} 分 {elapsed % 60} 秒", f"[Done] Success: {name}  TID {t:05d}  SID {s:05d}; took {elapsed // 60} min {elapsed % 60} s"))
            self.say(L(f"[完成] 存档：{path}", f"[Done] Save: {path}"))
            self.record("done", tid=t, sid=s, file=path, elapsed=elapsed)
            # stop the script: the emulator keeps running the new save for the player
            try:
                self.c.call("QUIT")
                self.say(L("[手动操作] 脚本已自动停止，模拟器停在新存档的游戏里，可以直接继续玩。", "[Manual] The script has stopped by itself; the emulator is in the game with the new save, so you can keep playing."))
            except Exception:
                pass
            return path
        except Exception as e:
            self.record("error", detail=str(e))
            raise
