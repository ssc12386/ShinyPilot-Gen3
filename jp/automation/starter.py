"""「御三家刷闪」 for FireRed / LeafGreen (JP): the player stands in Oak's lab
facing the Poké Ball they want; the program predicts the starter for every
possible press frame, then presses at the chosen frame and checks the result.

How the game makes the starter (pret pokefirered, PalletTown_ProfessorOaksLab
scripts + ScriptGiveMon/CreateMon; confirmed in VBA-RR):
  A on the ball -> Oak turns, picture + cry, YES/NO message (YES is the
  default) -> hidemonpic, removeobject, msgbox "この ポケモンは ほんとに
  げんきが いいぞ!" -> after A closes it: givemon SPECIES, 5.
  CreateMon(..., fixedIV 32 = random, OT_ID_PLAYER_ID): personality =
  Random32() (low half first), then two Random() for the IVs = Method 1.

Measured (logs/starter_*.jsonl, config/starter_<code>.json):
  * After "げんきが いいぞ!" is shown the script is locked, every NPC is
    frozen and the RNG advances exactly once per frame (3000/3000 frames).
  * The generation seed is the seed at the start of the frame A is pressed
    there, advanced 2 times (offset 2, every trial; the program re-measures it
    on every refresh and refuses to list targets if the trials disagree).
So everything is decided by one wait at that message: the program reaches it
with fixed inputs (A on the ball, A, A on YES) and keeps that point as a
savestate (the "checkpoint"); the frame count of a target is counted from it.

Only reads memory, presses buttons, advances frames and uses savestates.
"""
import datetime
import hashlib
import json
import os
import struct
import uuid

from app_paths import ROOT
from emulator.controller import BridgeError
from rng.emerald_rng import advance, distance, next_state
from rng.pk3 import decode
from rng.pokemon import is_shiny, gender_of, fmt_ivs, nature_name, nature_short, ivs_from_words, STATS
from i18n import L  # noqa: E402

# Savestate slots of the game's ROM stem. 2/10 belong to Sweet Scent (10 is
# also the success slot here, as there), 3/4 are the starter's own.
SLOT_READY, SLOT_CHECK, SLOT_SUCCESS = 3, 4, 10

GAMES = {
    # Same RAM layout for both (observed): RNG, SaveBlock pointers, party.
    "BPRJ": {"name": L("火红", "FireRed"), "rng": 0x03005040, "sb1_ptr": 0x03005048, "sb2_ptr": 0x0300504C,
             "party": 0x020241E4},
    "BPGJ": {"name": L("叶绿", "LeafGreen"), "rng": 0x03005040, "sb1_ptr": 0x03005048, "sb2_ptr": 0x0300504C,
             "party": 0x020241E4},
}
LAB = (4, 3)                       # MAP_PALLET_TOWN_PROFESSOR_OAKS_LAB
BALLS = {8: 1, 9: 7, 10: 4}        # ball x (y = 4) -> species: Bulbasaur, Squirtle, Charmander
BALL_ZH = {1: L("妙蛙种子", "Bulbasaur"), 7: L("杰尼龟", "Squirtle"), 4: L("小火龙", "Charmander")}
# A on the ball, A (first page), A on はい, then the "げんきが いいぞ" text.
# Generous waits so even the slow text speed has finished each message.
TO_CHECKPOINT = ["INPUTS A:1", "IDLE 500", "INPUTS A:1", "IDLE 500", "INPUTS A:1", "IDLE 500"]
OFFSET = 2
CAL_WAITS = (0, 1, 2, 9, 40, 177)


def cfg_path(code):
    return os.path.join(ROOT, "config", f"starter_{code}.json")


def load_cfg(code):
    try:
        with open(cfg_path(code), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_cfg(code, cfg):
    os.makedirs(os.path.dirname(cfg_path(code)), exist_ok=True)
    tmp = cfg_path(code) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=1)
    os.replace(tmp, cfg_path(code))


def state_file(rom, slot):
    return os.path.join(ROOT, "emulator", "vba-rr", "save", os.path.splitext(os.path.basename(rom))[0] + f"{slot}.sgm")


def snapshot(rom, code):
    """What a listed target depends on: same idea as automation.target_status."""
    try:
        cfg = load_cfg(code)
        if cfg.get("rom") != os.path.basename(rom):
            return {"error": L("御三家数据属于另一个游戏文件，请刷新", "The starter data belongs to another game file; please refresh")}
        out = {"code": code, "ready_id": cfg.get("ready_id")}
        for key, slot in (("ready", SLOT_READY), ("check", SLOT_CHECK)):
            if not os.path.isfile(state_file(rom, slot)):
                return {"error": L("御三家就绪存档缺失，请刷新", "The starter ready save is missing; please refresh")}
            with open(state_file(rom, slot), "rb") as f:
                out[key] = hashlib.sha256(f.read()).hexdigest()
        with open(os.path.splitext(rom)[0] + ".sav", "rb") as f:
            out["save"] = hashlib.sha256(f.read()).hexdigest()
        out["calibration"] = hashlib.sha256(json.dumps(cfg.get("calibration"), sort_keys=True).encode()).hexdigest()
        return out
    except (OSError, ValueError):
        return {"error": L("无法读取御三家就绪数据，请刷新", "Cannot read the starter ready data; please refresh")}


def unavailable_reason(expected, current):
    if not expected or expected.get("error"):
        return L("目标未验证，请刷新", "Target not verified; please refresh")
    if current.get("error"):
        return current["error"]
    for key, reason in [("code", L("游戏已切换", "Game switched")), ("ready_id", L("位置已刷新", "Position refreshed")), ("ready", L("就绪存档已改变", "Ready save changed")),
                        ("check", L("检查点已改变", "Checkpoint changed")), ("save", L("导入存档已改变", "Imported save changed")), ("calibration", L("校准数据已改变", "Calibration data changed"))]:
        if expected.get(key) != current.get(key):
            return reason + L("，请刷新", "; please refresh")
    return ""


class Pred:
    __slots__ = ("pid", "ivs", "nature", "shiny", "gender", "species")

    def __init__(self, pid, ivs, tid, sid, species, ratio):
        self.pid, self.ivs = pid, ivs
        self.nature = pid % 25
        self.shiny = is_shiny(pid, tid, sid)
        self.gender = gender_of(pid, ratio)
        self.species = species


def method1(gen_seed):
    """(pid, ivs) of Method 1 from the seed before the first call."""
    s1 = next_state(gen_seed)
    s2 = next_state(s1)
    s3 = next_state(s2)
    s4 = next_state(s3)
    pid = ((s2 >> 16) << 16) | (s1 >> 16)
    return pid, ivs_from_words(s3 >> 16, s4 >> 16)


def criteria_match(crit, p):
    if crit.shiny and not p.shiny:
        return False
    if crit.nature is not None and p.nature != crit.nature:
        return False
    if crit.gender and p.gender != crit.gender:
        return False
    for k, v in (crit.min_ivs or {}).items():
        if p.ivs[k] < v:
            return False
    for k, v in (crit.max_ivs or {}).items():
        if p.ivs[k] > v:
            return False
    return True


def iter_targets(check_seed, offset, min_wait, max_wait, crit, tid, sid, species, ratio, schedule=None,
                 progress=None):
    """Yield (wait, press_seed, Pred) for every press frame in [min_wait,
    max_wait] whose starter matches. schedule = recorded seeds per frame from
    the checkpoint (None: exactly one advance per frame)."""
    press = advance(check_seed, min_wait)
    for w in range(min_wait, max_wait + 1):
        if schedule is not None:
            if w >= len(schedule):
                return
            press = schedule[w]
        pid, ivs = method1(advance(press, offset))
        p = Pred(pid, ivs, tid, sid, species, ratio)
        if criteria_match(crit, p):
            yield w, press, p
        if schedule is None:
            press = next_state(press)
        if progress and w and w % 50000 == 0:
            progress(w, max_wait)


class Log:
    def __init__(self, code):
        os.makedirs(os.path.join(ROOT, "logs"), exist_ok=True)
        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        self.path = os.path.join(ROOT, "logs", f"starter_{code}_{stamp}.jsonl")

    def write(self, kind, **data):
        data = {"t": datetime.datetime.now().isoformat(timespec="seconds"), "kind": kind, **data}
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(json.dumps(data, ensure_ascii=False) + "\n")


def say(msg):
    print(msg, flush=True)


class StarterRunner:
    def __init__(self, rom_path, ctrl):
        from rng.rom_data import RomData
        self.rom_path = rom_path
        self.rom = RomData(rom_path)
        self.code = self.rom.code
        if self.code not in GAMES:
            raise RuntimeError(L("御三家刷闪目前只支持火红、叶绿日版。", "Starter shiny hunting currently supports only FireRed and LeafGreen (JP)."))
        self.g = GAMES[self.code]
        self.c = ctrl
        self.cfg = load_cfg(self.code)
        self.log = Log(self.code)
        self.c.call("SETRNG", "%08X" % self.g["rng"])

    # ------------------------------------------------------------ reading
    def u32(self, addr):
        return int.from_bytes(self.c.read(addr, 4), "little")

    def trainer(self):
        tid, sid = struct.unpack("<HH", self.c.read(self.u32(self.g["sb2_ptr"]) + 0x0A, 4))
        return tid, sid

    def location(self):
        x, y, g, n = struct.unpack("<hhbb", self.c.read(self.u32(self.g["sb1_ptr"]), 6))
        return g, n, x, y

    def first_mon(self):
        return decode(self.c.read(self.g["party"], 100))

    def seed(self):
        return int(self.c.call("SEED")["seed"], 16)

    # ------------------------------------------------------------ ready point
    def check_ready(self):
        """The live state must be Oak's lab, below a ball, before any starter."""
        g, n, x, y = self.location()
        if (g, n) != LAB:
            raise RuntimeError(L(f"当前不在大木研究所（在 {self.rom.map_name(g, n)}）。"
                               "请走到研究所桌上精灵球的正下方，面朝精灵球，再点读取。", f"You are not in Oak's Lab (you are at {self.rom.map_name(g, n)}). Walk right below a Poké Ball on the lab table, face it, then click Read."))
        if y != 5 or x not in BALLS:
            raise RuntimeError(L("现在不在精灵球正下方。请站在想要的那颗球下面一格、面朝球（按一下 ↑），"
                               "不要按 A，再点读取。", "You are not right below a Poké Ball. Stand one tile below the ball you want, face it (tap ↑) without pressing A, then click Read."))
        if self.first_mon():
            raise RuntimeError(L("队伍里已经有宝可梦：御三家已经选过了。请用选御三家之前的存档。", "There are already Pokémon in the party: the starter has been chosen. Use a save from before choosing the starter."))
        species = BALLS[x]
        tid, sid = self.trainer()
        return species, tid, sid, (x, y)

    def build_checkpoint(self):
        """From the ready slot, the fixed inputs up to "げんきが いいぞ!"; the
        state there is kept in SLOT_CHECK. Returns the seed at that state."""
        r = self.c.chain(f"LOAD {SLOT_READY}", *TO_CHECKPOINT, f"SAVE {SLOT_CHECK}", f"LOAD {SLOT_CHECK}", "SEED",
                         timeout=300)
        if self.first_mon():
            raise RuntimeError(L("读取位置时宝可梦已经选好了。请读回选御三家之前的存档，站在球前面、不要按 A，再点「读取当前位置」。",
                                 "The Pokémon was already chosen when the position was read. Load a save from before choosing the starter, stand in front of the ball without pressing A, then click “Read current position”."))
        return int(r[-1]["seed"], 16)

    def schedule(self, frames=600):
        """None if the RNG advances exactly once per frame at the checkpoint
        (checked on `frames` frames), else the recorded seed list."""
        from emulator.controller import IPC
        tmp = os.path.join(IPC, "starter_trace.bin")
        self.c.chain(f"LOAD {SLOT_CHECK}", f"TRACEFILE {frames} {tmp}", timeout=120 + frames / 40, fast=frames > 3000)
        with open(tmp, "rb") as f:
            raw = f.read()
        seeds = list(struct.unpack("<%dI" % (len(raw) // 4), raw))
        steps = [distance(a, b) for a, b in zip(seeds, seeds[1:])]
        return None if all(s == 1 for s in steps) else seeds, steps

    # ------------------------------------------------------------ one press
    def trial(self, wait):
        """Load the checkpoint, idle `wait` frames, press A for one frame,
        wait for the party slot. Returns (press_seed, mon, frames)."""
        cmds = [f"LOAD {SLOT_CHECK}"] + ([f"IDLE {wait}"] if wait else []) + \
               ["SEED", "INPUTS A:1", f"WATCH {self.g['party']:08X} 100 600 10"]
        r = self.c.chain(*cmds, timeout=120 + wait / 40, fast=wait > 3000)
        press = int(r[-3]["seed"], 16)
        mon = decode(bytes.fromhex(r[-1]["data"]))
        return press, mon, int(r[-1]["frames"])

    def calibrate(self, species, tid, sid):
        say(L(f"[校准] 从检查点做 {len(CAL_WAITS)} 次真实选择，测量按键到生成的随机数推进次数…", f"[Calibration] Making {len(CAL_WAITS)} real choices from the checkpoint to measure the RNG advances from button press to generation…"))
        rows = []
        for w in CAL_WAITS:
            try:
                press, m, fr = self.trial(w)
            except BridgeError:
                raise RuntimeError(L("按 A 后没有得到御三家：请确认站在精灵球正下方、面朝球、没有打开菜单，"
                                   "并且是大木博士让你选宝可梦的时候。", "No starter after pressing A: check that you stand right below the Poké Ball, face it, have no menu open, and that Professor Oak is asking you to choose."))
            if not m or m["species"] != species or m["tid"] != tid or m["sid"] != sid:
                raise RuntimeError(L("生成的宝可梦与预期不符（种类或训练家 ID 不同），停止。", "The generated Pokémon is not the expected one (different species or Trainer ID); stopping."))
            offs = [o for o in range(0, 64) if method1(advance(press, o)) == (m["pid"], m["ivs"])]
            rows.append({"wait": w, "press_seed": f"{press:08X}", "pid": f"{m['pid']:08X}",
                         "ivs": fmt_ivs(m["ivs"]), "offsets": offs, "frames_to_party": fr})
            say(L(f"  等待 {w:3d} 帧  PID={m['pid']:08X} IV={fmt_ivs(m['ivs'])}  偏移候选 {offs[:4]}", f"  wait {w:3d} frames  PID={m['pid']:08X} IV={fmt_ivs(m['ivs'])}  offset candidates {offs[:4]}"))
        common = set(rows[0]["offsets"])
        for r_ in rows[1:]:
            common &= set(r_["offsets"])
        if not common:
            raise RuntimeError(L("几次实测的偏移不一致，无法可靠预测，已停止（详情见日志）。", "The measured offsets disagree, so prediction is not reliable; stopped (see the log for details)."))
        off = min(common)
        cal = {"offset": off, "trials": rows, "agreement": f"{len(rows)}/{len(rows)}",
               "date": datetime.datetime.now().isoformat(timespec="seconds")}
        self.log.write("calibration", **cal)
        say(L(f"[校准] 偏移 = {off}（{len(rows)}/{len(rows)} 次一致）", f"[Calibration] offset = {off} ({len(rows)}/{len(rows)} agree)") +
            ("" if off == OFFSET else L(f"；注意：与之前实测的 {OFFSET} 不同，以本次实测为准", f"; note: differs from the earlier measured {OFFSET}; this measurement is used")))
        return cal

    # ------------------------------------------------------------ steps
    def refresh(self, from_capture=True):
        """Ready slot -> validated checkpoint + calibration, stored in config."""
        self.c.call("LOAD", SLOT_READY)
        species, tid, sid, pos = self.check_ready()
        say(L(f"[当前位置] 大木研究所，面前的球：{BALL_ZH[species]} / {self.rom.name(species)}；"
            f"TID/SID {tid}/{sid}", f"[Position] Oak's Lab, ball in front: {BALL_ZH[species]} / {self.rom.name_jp(species)}; TID/SID {tid}/{sid}"))
        check_seed = self.build_checkpoint()
        sched, steps = self.schedule()
        if sched is not None:
            raise RuntimeError(L("检查点处随机数不是每帧固定推进，与已验证的情况不同，停止（详情见日志）。", "At the checkpoint the RNG does not advance a fixed amount per frame, unlike the verified case; stopping (see the log for details)."))
        cal = self.calibrate(species, tid, sid)
        self.cfg = {"ready_id": uuid.uuid4().hex, "rom": os.path.basename(self.rom_path), "species": species, "tid": tid, "sid": sid, "pos": list(pos),
                    "check_seed": f"{check_seed:08X}", "calibration": cal,
                    "per_frame": "1 (checked 600 frames)"}
        save_cfg(self.code, self.cfg)
        self.log.write("refresh", **self.cfg)
        return self.cfg

    def targets(self, crit, min_wait, max_wait, limit=0, progress=None):
        cfg = self.cfg
        species = cfg["species"]
        ratio = self.rom.gender_ratio(species)
        it = iter_targets(int(cfg["check_seed"], 16), cfg["calibration"]["offset"], min_wait, max_wait, crit,
                          cfg["tid"], cfg["sid"], species, ratio, progress=progress)
        n = 0
        for row in it:
            yield row
            n += 1
            if limit and n >= limit:
                return

    def row(self, w, press, p, snap):
        return {"wait": w, "press": f"{press:08X}", "pid": f"{p.pid:08X}", "nature": nature_short(p.nature),
                "ivs": [p.ivs[k] for k in STATS], "species": self.rom.name(p.species), "species_id": p.species,
                "level": 5, "gender": p.gender, "shiny": p.shiny, "ready_id": self.cfg["ready_id"],
                "snapshot": snap, "starter": True}

    def describe(self, pid, ivs, tid, sid, species):
        return (L(f"PID={pid:08X} {nature_name(pid % 25)} IV={fmt_ivs(ivs)} {self.rom.name(species)} Lv5 "
                f"性别{gender_of(pid, self.rom.gender_ratio(species))}", f"PID={pid:08X} {nature_name(pid % 25)} IV={fmt_ivs(ivs)} {self.rom.name(species)} Lv5 gender {gender_of(pid, self.rom.gender_ratio(species))}") + (L(" 闪光", " shiny") if is_shiny(pid, tid, sid) else ""))

    def execute(self, wait, release_on_shiny=True, pause_on_success=True):
        cfg = self.cfg
        tid, sid, species, off = cfg["tid"], cfg["sid"], cfg["species"], cfg["calibration"]["offset"]
        check_seed = int(self.c.chain(f"LOAD {SLOT_CHECK}", "SEED")[1]["seed"], 16)
        if f"{check_seed:08X}" != cfg["check_seed"]:
            raise RuntimeError(L("检查点存档与列表不一致，请刷新后重新选择。", "The checkpoint save differs from the list; refresh and pick again."))
        expect_press = advance(check_seed, wait)
        pid, ivs = method1(advance(expect_press, off))
        say(L(f"[目标] 等待 {wait} 帧 → 按键种子 {expect_press:08X} → 预测 {self.describe(pid, ivs, tid, sid, species)}", f"[Target] Wait {wait} frames → press seed {expect_press:08X} → predicted {self.describe(pid, ivs, tid, sid, species)}"))
        press, m, fr = self.trial(wait)
        actual = self.describe(m["pid"], m["ivs"], m["tid"], m["sid"], m["species"]) if m else L("无法读取", "unreadable")
        say(L(f"          实际: {actual}", f"          Actual: {actual}"))
        ok = bool(m) and press == expect_press and m["pid"] == pid and m["ivs"] == ivs and \
            m["species"] == species and (m["tid"], m["sid"]) == (tid, sid)
        rec = {"wait": wait, "check_seed": cfg["check_seed"], "press_seed": f"{press:08X}",
               "expect_press": f"{expect_press:08X}", "pred_pid": f"{pid:08X}", "pred_ivs": fmt_ivs(ivs),
               "actual_pid": m and f"{m['pid']:08X}", "actual_ivs": m and fmt_ivs(m["ivs"]),
               "species": m and m["species"], "shiny": bool(m) and is_shiny(m["pid"], tid, sid), "success": ok}
        self.log.write("execute", **rec)
        if not ok:
            say(L("[失败] 实际生成与预测不一致；已记录到日志。", "[Failed] The real Pokémon does not match the prediction; written to the log."))
            return None
        shiny = is_shiny(m["pid"], tid, sid)
        say(L("[成功] 实际生成与预测完全一致", "[Success] The real Pokémon matches the prediction exactly") + (L(" — 闪光!", " — shiny!") if shiny else ""))
        self.c.call("SAVE", SLOT_SUCCESS)
        if release_on_shiny and shiny:
            self.c.call("QUIT")
            say(L(f"[手动操作] 闪光御三家已保存到即时存档槽 {SLOT_SUCCESS}，Lua 脚本已停止，模拟器继续运行，"
                "请接着游戏（取名字、存档）。", f"[Manual] The shiny starter is saved in save-state slot {SLOT_SUCCESS}; the Lua script has stopped and the emulator keeps running. Carry on with the game (name it, save)."))
        elif pause_on_success:
            self.c.call("OVERLAY", "TARGET HIT - paused")
            self.c.call("PAUSE")
            say(L(f"[暂停] 模拟器已暂停；成功状态保存在即时存档槽 {SLOT_SUCCESS}", f"[Paused] The emulator is paused; the success state is saved in save-state slot {SLOT_SUCCESS}"))
        return rec
