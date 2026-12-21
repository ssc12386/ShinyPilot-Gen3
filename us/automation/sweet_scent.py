"""End-to-end Sweet Scent RNG automation for Pokemon Emerald (JP, BPEE) on VBA-RR.

Pipeline:  discover addresses -> (prepare ready state) -> calibrate delay ->
search target -> wait for exact press seed -> press A -> wait for encounter ->
read & verify the generated Pokemon -> pause emulator on success.

Only reads memory; inputs are normal joypad presses; savestates are used to
retry. Nothing ever writes game RAM, ROM or save data.
"""
import datetime
import json
import os
import struct
import time
from collections import Counter

from emulator.controller import Controller, BridgeError
from emulator import memory_discovery as md
from automation.wild_retry import attempts as wild_attempts
from rng.wild_candidates import rejected_outcome
from rng.emerald_rng import distance, advance
from rng.pk3 import decode
from rng.encounter_predictor import generate_wild
from rng.pokemon import is_shiny, gender_of, fmt_ivs, nature_name
from rng.rom_data import RomData
from rng import sweet_scent_model as model
from automation.calibration import locate_generation
from rng.lead import to_cfg as lead_to_cfg

from app_paths import ROOT
from i18n import L  # noqa: E402
LOG_DIR = os.path.join(ROOT, "logs")
SLOT_OVERWORLD, SLOT_READY, SLOT_TEMP, SLOT_SUCCESS = 1, 2, 9, 10

# Verified menu path on the tested save: START -> ポケモン -> party slot -> あまいかおり.
# The start-menu cursor is remembered by the game; prepare() verifies the result
# with a real test encounter instead of trusting the sequence.
def menu_sequence(party_index, field_move_row=1, code=None, safari=False):
    """START -> POKéMON -> the Sweet Scent user -> cursor on SWEET SCENT.
    FireRed / LeafGreen / Emerald list SUMMARY first and the field moves
    after it; US Ruby / Sapphire list the field moves first (seen live)."""
    if code in ("AXVE", "AXPE"):
        field_move_row -= 1
    # Safari's RETIRE precedes the Pokedex and the menu takes longer to load.
    seq = (["START:2", "_:50", "DOWN:2", "_:18", "DOWN:2", "_:15", "A:2", "_:150"]
           if safari else ["START:2", "_:30", "DOWN:2", "_:15", "A:2", "_:90"])
    for _ in range(party_index):
        seq += ["DOWN:2", "_:15"]
    seq += ["A:2", "_:30"]
    for _ in range(field_move_row):
        seq += ["DOWN:2", "_:20"]
    return ",".join(seq)



TRACE_CHUNK = 20000             # frames recorded per step when the RNG is irregular
SLOT_TRACE = 8                  # savestate at the end of the last recorded chunk


class LazySchedule:
    """The seed at the start of each frame after the ready state, recorded
    only as far as the search actually reads (TRACE_CHUNK frames at a time,
    cached on disk). A search that stops early -- enough targets found, or a
    target near the start -- no longer waits for the whole range."""

    def __init__(self, runner, seeds, frames, cache):
        self.runner, self.seeds, self.frames, self.cache = runner, list(seeds), frames, cache
        self.resume = False

    def __len__(self):
        return self.frames + 1

    def __getitem__(self, i):
        if isinstance(i, slice):
            return [self[j] for j in range(*i.indices(len(self)))]
        if i < 0:
            i += len(self)
        if not 0 <= i < len(self):
            raise IndexError(i)
        while i >= len(self.seeds):
            k = min(TRACE_CHUNK, self.frames + 1 - len(self.seeds))
            self.runner._trace_more(self.seeds, k, self.cache, self.resume)
            self.resume = True
            say(L(f"[录制] 已录制 {len(self.seeds) - 1} / {self.frames} 帧", f"[Recording] Recorded {len(self.seeds) - 1} / {self.frames} frames"))
        return self.seeds[i]

    def __iter__(self):
        for i in range(len(self)):
            yield self[i]


class Log:
    def __init__(self, name):
        os.makedirs(LOG_DIR, exist_ok=True)
        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        self.path = os.path.join(LOG_DIR, f"{name}_{stamp}.jsonl")

    def write(self, kind, **data):
        data = {"t": datetime.datetime.now().isoformat(timespec="seconds"), "kind": kind, **data}
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(json.dumps(data, ensure_ascii=False) + "\n")


def say(msg):
    print(msg, flush=True)


class SweetScentRunner:
    def __init__(self, rom_path, ctrl=None):
        self.rom = RomData(rom_path)
        self.save_path = os.path.splitext(rom_path)[0] + ".sav"
        self.c = ctrl or Controller(timeout=900)
        self.log = Log("sweet_scent")
        self.cfg = md.load_cfg(self.rom.code)
        self.profile = model.profile_for(self.rom.code)

    # ------------------------------------------------------------ discovery
    def discover(self, force=False):
        c = self.c
        info = c.call("INFO")
        if info["code"] != self.rom.code:
            raise RuntimeError(f"running game {info['code']} != ROM file {self.rom.code}")
        if self.rom.code not in model.PROFILES:
            say(L(f"警告: {self.rom.code} 没有实测过的模型, 结果需要校准验证", f"Warning: {self.rom.code} has no measured model; results need calibration to be checked"))
        cfg = self.cfg
        if force or "rng" not in cfg:
            say(L("[发现] 观察 IWRAM 寻找 RNG 状态字...", "[Discover] Watching IWRAM for the RNG state word..."))
            cands = md.find_rng_address(c)
            if len(cands) != 1:
                raise RuntimeError(f"RNG address ambiguous/not found: {cands}")
            addr, ev = cands[0]
            seed = int.from_bytes(c.read(addr, 4), "little")
            cfg["rng"] = {"addr": f"{addr:08X}", "evidence": {
                "lcrng_steps_per_frame": ev, "index_from_seed0": distance(0, seed),
                "frame": int(info["frame"])}}
        c.call("SETRNG", cfg["rng"]["addr"])
        if self.rom.code in ("AXVE", "AXPE"):
            if force or not all(k in cfg for k in ("sb1_addr", "sb2_addr", "player_party")):
                cfg.update(md.static_save_blocks(c, self.save_path))
            cfg.setdefault("enemy_party", None)
        elif force or "player_party" not in cfg:
            say(L("[发现] 扫描 EWRAM 中校验和有效的宝可梦结构...", "[Discover] Scanning EWRAM for Pokémon structures with valid checksums..."))
            hits = md.scan_party_structs(c)
            if not hits:
                raise RuntimeError("no party structures found - load a save in the overworld first")
            # the live party is the first run of structs; SaveBlock1 keeps a copy of
            # it at +0x238 (RSE) or +0x38 (FRLG). The SaveBlock1 pointer in IWRAM
            # is found by value, and SaveBlock2's pointer follows it.
            first = hits[0][0]
            pids = [m["pid"] for _, m in hits[:6]]
            iw = c.dump(0x03000000, 0x8000, "iw.bin")
            words = struct.unpack("<8192I", iw)
            # validate: SaveBlock2 (pointer right after SaveBlock1's) must hold a
            # trainer ID that matches the OT of the player's own party members
            ots = {(m["tid"], m["sid"]) for _, m in hits[:6]}
            sb1, ptr = None, []
            for a, m in hits[1:]:
                if m["pid"] != pids[0] or a == first:
                    continue
                for off in (0x238, 0x38):
                    cand = [0x03000000 + 4 * i for i, w in enumerate(words) if w == a - off]
                    for p in cand:
                        sb2 = words[(p + 4 - 0x03000000) // 4]
                        if 0x02000000 <= sb2 < 0x02040000 and \
                                struct.unpack("<HH", c.read(sb2 + 0x0A, 4)) in ots:
                            ptr, sb1 = [p], a - off
                            break
                    if ptr:
                        break
                if ptr:
                    break
            if not ptr:
                raise RuntimeError("SaveBlock1 pointer not found")
            cfg["player_party"] = f"{first:08X}"
            cfg["enemy_party"] = None  # resolved by the first real encounter (calibrate)
            cfg["sb1_ptr"] = f"{ptr[0]:08X}"
            cfg["sb2_ptr"] = f"{ptr[0] + 4:08X}"
            cfg["party_evidence"] = {"pids": [f"{p:08X}" for p in pids], "sb1": f"{sb1:08X}",
                                     "party_copy_offset": f"{off:X}"}
        md.save_cfg(self.rom.code, cfg)
        self.trainer()
        self.profile = model.profile_for(self.rom.code)
        return cfg

    def find_enemy_party(self):
        """Trigger one real Sweet Scent from the ready state and locate the new
        checksum-valid struct whose OT is the player (the wild Pokemon)."""
        say(L("[发现] 触发一次甜甜香气, 定位敌方宝可梦结构...", "[Discover] Triggering one Sweet Scent to locate the enemy Pokémon structure..."))
        party_pids = {m["pid"] for m in self.party() if m}
        self.c.chain(f"LOAD {SLOT_READY}", "INPUTS A:1", "FRAMES 700")
        for a, m in md.scan_party_structs(self.c):
            if m["tid"] == self.tid and m["sid"] == self.sid and m["pid"] not in party_pids:
                self.cfg["enemy_party"] = f"{a:08X}"
                self.cfg["enemy_evidence"] = {"species": m["species"], "level": m["level"],
                                              "pid": f"{m['pid']:08X}",
                                              "relative_to_party": a - int(self.cfg["player_party"], 16)}
                md.save_cfg(self.rom.code, self.cfg)
                say(L(f"[发现] 敌方结构 @{a:08X} (相对队伍 {a - int(self.cfg['player_party'], 16):+d})", f"[Discover] Enemy structure @{a:08X} (relative to party {a - int(self.cfg['player_party'], 16):+d})"))
                return a
        raise RuntimeError(L("没有出现野生宝可梦：请确认站在能遇敌的地方（草丛 / 洞窟 / 冲浪水面），光标停在甜甜香气上，再点「读取当前位置」。",
                             "No wild Pokémon appeared: make sure you stand where wild Pokémon appear (grass / cave / surfing water) with the cursor on Sweet Scent, then click “Read current position”."))

    # ------------------------------------------------------------ seed schedule
    def schedule(self, frames):
        """Seeds at the start of each frame after loading the ready state.
        Returns None when the menu advances exactly 1/frame (checked on 600
        frames), otherwise a recorded list for this exact ready state."""
        from automation.target_status import snapshot
        ready = int(self.c.chain(f"LOAD {SLOT_READY}", "SEED")[1]["seed"], 16)
        state = snapshot(self.save_path, self.rom.code).get("state")
        cache = os.path.join(ROOT, "work", f"schedule_{self.rom.code}_{ready:08X}_{state or 'live'}.bin")
        seeds = []
        if state:
            try:
                with open(cache, "rb") as f:
                    raw = f.read()
                if 601*4 <= len(raw) <= 5000001*4 and len(raw) % 4 == 0 and int.from_bytes(raw[:4], "little") == ready:
                    seeds = list(struct.unpack(f"<{len(raw)//4}I", raw))
            except OSError:
                pass
        if not seeds:
            seeds = self._trace(600, cache)
            if seeds[0] != ready:
                raise RuntimeError(L("甜甜香气的起始种子已变化，请重新读取当前位置。", "Sweet Scent seed changed. Read the position again."))
        if all(distance(a, b) == 1 for a, b in zip(seeds[:601], seeds[1:601])):
            return None
        if len(seeds) < frames + 1:
            say(L(f"[搜索] 这里 RNG 每帧推进不固定（附近有走动的人等），边搜索边录制真实种子序列（每段 {TRACE_CHUNK} 帧，录过的会缓存）…",
                  f"[Search] The RNG does not advance a fixed amount per frame here (people walking nearby, etc.); recording the real seed sequence while searching ({TRACE_CHUNK} frames at a time, cached)…"))
            return LazySchedule(self, seeds, frames, cache)
        return seeds

    def _trace(self, frames, cache):
        from emulator.controller import IPC
        tmp = os.path.join(IPC, "trace.bin")
        self.c.chain(f"LOAD {SLOT_READY}", f"TRACEFILE {frames} {tmp}", timeout=120 + frames / 40, fast=frames > 3000)
        raw = self._read_trace(tmp, frames)
        self._write_trace(cache, raw)
        return list(struct.unpack(f"<{frames+1}I", raw))

    @staticmethod
    def _read_trace(path, frames):
        with open(path, "rb") as f:
            raw = f.read()
        if len(raw) != 4*(frames+1):
            raise RuntimeError(L("帧记录不完整，请重新读取当前位置。", "Incomplete frame trace. Read the position again."))
        return raw

    @staticmethod
    def _write_trace(cache, raw):
        with open(cache+".tmp", "wb") as f:
            f.write(raw)
        os.replace(cache+".tmp", cache)

    def _trace_more(self, seeds, frames, cache, resume):
        """Append `frames` frames to the recorded seeds. resume: SLOT_TRACE
        holds the state at the last recorded frame (saved by the previous
        chunk in this session); otherwise replay from the ready state."""
        from emulator.controller import IPC
        tmp = os.path.join(IPC, "trace.bin")
        have = len(seeds) - 1
        if resume:
            cmds = [f"LOAD {SLOT_TRACE}", f"TRACEFILE {frames} {tmp}", f"SAVE {SLOT_TRACE}"]
            skip = 1                                  # the first value is the last one we have
        else:
            cmds = [f"LOAD {SLOT_READY}", f"TRACEFILE {have + frames} {tmp}", f"SAVE {SLOT_TRACE}"]
            skip = have + 1
        n = frames + (0 if resume else have)
        self.c.chain(*cmds, timeout=120 + n / 40, fast=n > 3000)
        raw = self._read_trace(tmp, n)
        new = struct.unpack(f"<{n+1}I", raw)
        if new[skip - 1] != seeds[-1] or (not resume and new[:skip] != tuple(seeds)):
            raise RuntimeError(L("录制的种子序列接不上，请重新点「读取当前位置」。", "The recorded seed sequence does not line up; click “Read current position” again."))
        seeds.extend(new[skip:])
        self._write_trace(cache, struct.pack(f"<{len(seeds)}I", *seeds))

    def trainer(self):
        sb2 = md.save_block_address(self.c, self.cfg, 2)
        tid, sid = struct.unpack("<HH", self.c.read(sb2 + 0x0A, 4))
        self.tid, self.sid = tid, sid
        return tid, sid

    def location(self):
        sb1 = md.save_block_address(self.c, self.cfg, 1)
        x, y, g, n = struct.unpack("<hhbb", self.c.read(sb1, 6))
        return g, n, x, y

    def map_data(self):
        if getattr(self, "_map", None) is None:
            from automation.navigator import MapData, find_map_groups
            self._map = MapData(self.rom.rom, find_map_groups(self.rom.rom),
                                frlg=self.rom.code[:3] in ("BPR", "BPG"))
        return self._map

    def table_at(self, g, n, x, y):
        """(kind, slots): the wild table Sweet Scent uses on this tile —
        surfing table on water, land table otherwise."""
        from automation.navigator import tile_kind
        try:
            kind = tile_kind(self.map_data(), g, n, x, y)
        except Exception:
            kind = None
        if kind == "water":
            return "water", self.rom.water_table(g, n)
        from rng.unown import with_letters
        return "land", with_letters(self.rom.code, g, n, self.rom.land_table(g, n))

    def slots_here(self):
        g, n, x, y = self.location()
        return self.table_at(g, n, x, y)[1]

    def safari_mode(self):
        # FLAG_SYS_SAFARI_MODE is cleared on Continue, even on the very
        # same map. A map name, coordinates or a .sav alone are insufficient.
        family = self.rom.code[:3]
        if family == "BPE":
            flags, flag = 0x1270, 0x88C
        elif family in ("AXV", "AXP"):
            flags, flag = 0x1220, 0x82C
        elif family in ("BPR", "BPG"):
            flags, flag = 0xEE0, 0x800
        else:
            return False
        sb1 = md.save_block_address(self.c, self.cfg, 1)
        return bool(self.c.read(sb1 + flags + flag // 8, 1)[0] & (1 << (flag % 8)))

    def _check_feeders(self, n):
        # sPokeblockFeeders, 10 x 16 bytes in the supported JP/US ROMs.
        # GetPokeblockFeederWithinRange uses map coordinates plus the
        # seven-tile border, mutating x,y for each feeder on this map.
        addr = {"BPEE": 0x0203A054, "BPEJ": 0x02039D20,
                "AXVE": 0x0203880C, "AXPE": 0x0203880C,
                "AXVJ": 0x02038508, "AXPJ": 0x02038508}[self.rom.code]
        raw = self.c.read(addr, 160)
        _, _, x, y = self.location()
        x, y = x + 7, y + 7
        for fx, fy, num in struct.iter_unpack("<hhb11x", raw):
            if num == n:
                x, y = abs(x - fx), abs(y - fy)
                if x + y <= 5:
                    raise RuntimeError(L("附近的宝可方块会改变野生宝可梦的性格。请远离已投放方块的喂食器，再点「读取当前位置」。",
                                         "A nearby Pokéblock affects wild Pokémon natures. Move away from the filled feeder and click Read current position again."))

    def lead_at(self, kind, g, n):
        """Emerald lead ability acting here (rng/lead.py), from party slot 1
        of the state that is loaded now (the ready state)."""
        from rng.lead import lead_for
        mon = next((m for m in self.party() if m), None)
        lead = lead_for(self.rom, mon, kind, g, n)
        if self.rom.code[:3] in ("BPE", "AXV", "AXP") and self.safari_mode():
            from dataclasses import replace
            from rng.lead import Lead
            self._check_feeders(n)
            return replace(lead, safari=True) if lead else Lead(0, 0, "-", safari=True)
        return lead

    def lead(self):
        """The lead recorded with the calibration."""
        from rng.lead import from_cfg
        return from_cfg(self.cfg.get("calibration", {}).get("lead"))

    def party(self):
        raw = self.c.read(int(self.cfg["player_party"], 16), 600)
        return [decode(raw[i * 100:(i + 1) * 100]) for i in range(6)]

    # ------------------------------------------------------------ ready state
    def prepare(self, from_slot=SLOT_OVERWORLD):
        """Create the ready state (cursor on あまいかおり) from an overworld state."""
        party = self.party()
        idx = next((i for i, m in enumerate(party) if m and 230 in m["moves"] and not m["is_egg"]), None)
        if idx is None:
            raise RuntimeError(L("队伍里没有会甜甜香气的宝可梦。", "Nobody in the party knows Sweet Scent."))
        rows = sum(1 for mv in party[idx]["moves"] if mv == 230)  # field moves listed after SUMMARY
        if self.rom.code in ("AXVE", "AXPE"):
            rows = 0  # RS lists the field move before SUMMARY.
        self.c.call("LOAD", from_slot)
        seq = menu_sequence(idx, rows, self.rom.code, safari=self.safari_mode())
        self.c.chain("INPUTS " + seq, f"SAVE {SLOT_READY}")
        say(L(f"[准备] 已生成就绪存档 slot {SLOT_READY} (甜甜香气在队伍第 {idx + 1} 位)", f"[Prepare] Created the ready save in slot {SLOT_READY} (Sweet Scent is party member {idx + 1})"))
        self.log.write("prepare", party_index=idx)

    # ------------------------------------------------------------ one trial
    # ------------------------------------------------------------ auto-save
    # During a long wait the emulator keeps a memory savestate every
    # `checkpoint_every` frames after the ready state. A retry of the same
    # target (adjacent frames) or a later run of a target from the same ready
    # state continues from the nearest one instead of waiting from frame 0.
    # The states live in the Lua bridge (lost when the emulator closes); their
    # frames are listed in <ipc>/checkpoints.json.
    checkpoint_every = 10000

    def _cp_index(self):
        try:
            return json.load(open(os.path.join(self.c.ipc, "checkpoints.json"), encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def _cp_store(self, key, frames):
        idx = {key: sorted(set(self._cp_index().get(key, [])) | set(frames))}  # one ready state at a time
        with open(os.path.join(self.c.ipc, "checkpoints.json"), "w", encoding="utf-8") as f:
            json.dump(idx, f)

    NEAR = 300           # extra auto-save this many frames before the target

    def _trial_checkpointed(self, press_seed, target_frame, max_wait, enemy):
        every = self.checkpoint_every or 0
        if not every or target_frame <= 2 * self.NEAR:
            return self.trial(press_seed=press_seed, max_wait=max_wait)
        near = target_frame - self.NEAR
        r0 = self.c.call("LOAD", SLOT_READY)
        key = f"cp_{r0['seed']}_{r0['frame']}"           # identifies this ready state
        # the press may move a few frames (measured offset): keep 20 frames of room
        have = [f for f in self._cp_index().get(key, []) if f <= target_frame - 20]
        start = max(have) if have else 0
        tail = [f"WATCH {enemy} 100 3000 30"]
        while True:
            rest = max_wait - start
            first = f"MLOAD {key}_{start}" if start else f"LOAD {SLOT_READY}"
            if start:
                say(L(f"          从第 {start} 帧的自动存档继续（不用从头等）", f"          Continuing from the auto-save at frame {start} (no need to wait from the start)"))
            try:
                r = self.c.chain(first, f"PRESSAT {press_seed:08X} A 1 {rest} {every} {key} {start} {near}",
                                 *tail, timeout=120 + rest / 40, fast=rest > 3000)
                break
            except BridgeError as e:
                if start and "no memory state" in str(e):   # emulator was reopened: states are gone
                    with open(os.path.join(self.c.ipc, "checkpoints.json"), "w", encoding="utf-8") as f:
                        json.dump({}, f)
                    start = 0
                    continue
                raise
        reached = start + int(r[1].get("waited", 0))
        self._cp_store(key, [f for f in range(every, reached + 1, every) if f > start] +
                       ([near] if start < near <= reached else []))
        w = r[-1]
        mon = decode(bytes.fromhex(w["data"]))
        trace = [int(x, 16) for x in w["trace"].split(",") if x != "-"]
        return {"press_seed": int(r[1]["press_seed"], 16), "frames_to_encounter": int(w["frames"]), "mon": mon,
                "trace": trace}

    def trial(self, wait_frames=None, press_seed=None, max_wait=200000, target_frame=None):
        """Load ready state, press A (after N frames or at an exact seed), wait
        for the encounter. Returns dict with press seed, trace and Pokemon."""
        enemy = self.cfg["enemy_party"]
        if press_seed is not None and target_frame:
            return self._trial_checkpointed(press_seed, target_frame, max_wait, enemy)
        if press_seed is not None:
            cmds = [f"LOAD {SLOT_READY}", f"PRESSAT {press_seed:08X} A 1 {max_wait}"]
        else:
            cmds = [f"LOAD {SLOT_READY}", f"FRAMES {wait_frames}" if wait_frames else "PING",
                    "SEED", "INPUTS A:1"]
        cmds.append(f"WATCH {enemy} 100 3000 30")
        r = self.c.chain(*cmds, timeout=120 + max_wait / 40,
                         fast=(wait_frames or 0) > 3000 or (press_seed is not None and max_wait > 3000))
        if press_seed is not None:
            press = int(r[1]["press_seed"], 16)
        else:
            press = int(r[2]["seed"], 16)
        w = r[-1]
        mon = decode(bytes.fromhex(w["data"]))
        trace = [int(x, 16) for x in w["trace"].split(",") if x != "-"]
        return {"press_seed": press, "frames_to_encounter": int(w["frames"]), "mon": mon,
                "trace": trace}

    # ------------------------------------------------------------ calibration
    def calibrate(self, delays=(0, 1, 2, 5, 17, 40, 77, 120)):
        if not self.cfg.get("enemy_party"):
            self.find_enemy_party()
        say(L(f"[校准] 从就绪存档做 {len(delays)} 次真实甜甜香气, 测量按键到生成的 RNG 消耗...", f"[Calibration] Using Sweet Scent {len(delays)} times for real from the ready save to measure the RNG used from button press to generation..."))
        offsets, rows = [], []
        from rng.unown import chamber
        try:
            g_, n_, *_ = self.location()
            in_chamber = chamber(self.rom.code, g_, n_) is not None
        except Exception:
            in_chamber = False
        # FireRed/LeafGreen Tanoby Chambers: pokefirered UnlockedTanobyOrAreNotInTanoby()
        # blocks every wild encounter there until the ruins are unlocked in the story.
        locked = (L("Tanoby 遗迹的石室（せきしつ）要在剧情中解开遗迹之谜后才会出现野生宝可梦；"
                  "这个存档还没有解开，所以甜甜香气不会遇敌。", "Wild Pokémon only appear in the Tanoby Chambers after the ruins puzzle is solved in the story; this save has not solved it, so Sweet Scent finds nothing.")) if in_chamber else ""
        self.c.call("LOAD", SLOT_READY)
        g0, n0, x0, y0 = self.location()
        kind0, slots0 = self.table_at(g0, n0, x0, y0)
        lead = self.lead_at(kind0, g0, n0)
        # Several offsets can yield identical PID and IVs after rerolls.
        # In Ruby/Sapphire also require the observed encounter slot's species and level.
        verify_slot = self.profile is model.RS_PROFILE or (lead and lead.safari)
        if lead:
            say(L(f"[校准] 遇敌条件：{lead.describe()}，已计入预测", f"[Calibration] Encounter modifiers: {lead.describe()}, included in the prediction"))
        for d in delays:
            try:
                t = self.trial(wait_frames=d)
            except BridgeError:
                if locked:
                    raise RuntimeError(locked)
                raise
            m = t["mon"]
            if not m or m["tid"] != self.tid or m["sid"] != self.sid:
                raise RuntimeError(locked or L("试用甜甜香气时没有遇到野生宝可梦：请确认站在能遇敌的地方，光标停在甜甜香气上，再点「读取当前位置」。",
                                               "No wild Pokémon appeared when Sweet Scent was tried: make sure you stand where wild Pokémon appear with the cursor on Sweet Scent, then click “Read current position”."))
            loc = locate_generation(t["press_seed"], t["trace"], m, self.tid, self.sid, slots=slots0, lead=lead)
            offs = loc["all_offsets"] if loc else []
            if verify_slot:
                # A later offset can reproduce the same PID/IVs but roll
                # the wrong slot or level. Never calibrate from that alias.
                offs = [o for o in offs if model.matches_encounter(
                    model.predict(advance(t["press_seed"], o), self.tid, self.sid, slots0, self.profile, lead),
                    m, self.tid, self.sid)]
            rows.append({"delay": d, "press_seed": f"{t['press_seed']:08X}", "pid": f"{m['pid']:08X}",
                         "ivs": fmt_ivs(m["ivs"]), "species": m["species"], "level": m["level"],
                         "frames_to_encounter": t["frames_to_encounter"], "offsets": offs})
            offsets.append(offs)
            say(L(f"  delay={d:4d} PID={m['pid']:08X} IV={fmt_ivs(m['ivs'])} 候选偏移={offs[:6]}", f"  delay={d:4d} PID={m['pid']:08X} IV={fmt_ivs(m['ivs'])} offset candidates={offs[:6]}"))
        # the offset is the value shared by (almost) all trials. On some maps a
        # wandering NPC occasionally uses an extra random number during the
        # animation (e.g. 505 instead of 504 for one press frame), so accept
        # the most common value if >= 75% of trials agree, and check shifted
        # trials with their own nearby offset.
        # Some maps split between two neighbouring values (e.g. Emerald Route
        # 101: 262 x5, 261 x3), so a trial counts for `o` when it fits o-1..o+2:
        # exactly the neighbour frames hunt() retries. Ties: most exact hits.
        counts = Counter(o for offs in offsets for o in set(offs))

        def cover(o):
            return sum(1 for offs in offsets if any(o - 1 <= x <= o + 2 for x in offs))

        def exact(o):
            # ties (e.g. Tanoby Unown: the letter loop makes nearby offsets of
            # one parity give the same PID): the offset the model explains as is
            return sum(1 for row in rows if any(
                f"{v.pid:08X}" == row["pid"] and fmt_ivs(v.ivs) == row["ivs"] for v in model.predict(
                    advance(int(row["press_seed"], 16), o), self.tid, self.sid, slots0, self.profile, lead).variants))
        top = max(((cover(o), counts[o]) for o in counts), default=None)
        tied = [o for o in counts if (cover(o), counts[o]) == top]
        # still tied (a chamber with one letter in 11 slots shows only the
        # parity): the measured offset of this kind of encounter
        if any(e and len(e) > 4 for e in slots0 or []):          # Tanoby Unown only
            expect = model.UNOWN_PROFILE["offset"]
            off = max(tied, key=lambda o: (exact(o), -abs(o - expect), -o)) if tied else None
        else:                                                     # unchanged elsewhere
            off = max(tied, key=lambda o: -o) if tied else None
        n_cov = cover(off) if off is not None else 0
        n_off = counts.get(off, 0)
        if off is None or n_cov < 0.75 * len(offsets):
            raise RuntimeError(L(f"校准没有通过：几次实测的结果对不上（最多 {n_cov}/{len(offsets)} 次一致）。请确认模拟器没有暂停、光标停在甜甜香气上，再点「读取当前位置」重试。",
                                 f"Calibration failed: the test runs did not agree (at most {n_cov}/{len(offsets)} agree). Make sure the emulator is not paused and the cursor is on Sweet Scent, then click “Read current position” again."))
        for row in rows:
            near = [o for o in row["offsets"] if abs(o - off) <= 3]
            row["offset"] = off if off in row["offsets"] else (min(near, key=lambda o: abs(o - off)) if near else None)
        # check the interrupt model against every trial
        model_ok = 0
        g, n, x, y = self.location()
        kind, slots = self.table_at(g, n, x, y)
        species_ok = 0
        for row in rows:
            # use the nearby offset at which the model explains this trial
            # (an offset shift of +1 can otherwise masquerade as an extra
            # call before the slot roll)
            press_s = int(row["press_seed"], 16)
            for o in sorted({off, off + 1, off + 2, off - 1}, key=lambda o: abs(o - off)):
                gen = advance(press_s, o)
                p = model.predict(gen, self.tid, self.sid, slots, self.profile, lead)
                if verify_slot and o not in row["offsets"]:
                    continue
                if any(f"{v.pid:08X}" == row["pid"] and fmt_ivs(v.ivs) == row["ivs"] for v in p.variants):
                    row["offset"] = o
                    break
            else:
                gen = advance(press_s, row["offset"] if row["offset"] is not None else off)
                p = model.predict(gen, self.tid, self.sid, slots, self.profile, lead)
            # the slot roll must give the species/level that really appeared,
            # using the same ROM table the window lists as options
            row["pred_species"], row["pred_level"] = p.species, p.level
            row["species_ok"] = slots is not None and p.species == row["species"] and p.level == row["level"]
            species_ok += row["species_ok"]
            row["model_ok"] = any(f"{v.pid:08X}" == row["pid"] and fmt_ivs(v.ivs) == row["ivs"]
                                  for v in p.variants)
            row["reliable"] = bool(p.reliable)
            model_ok += row["model_ok"]
            # record where the extra call really was (data for refining the profile)
            base = generate_wild(gen, self.tid, self.sid, slots, None, lead)
            row["h1_calls"] = base.calls
            row["interrupt_positions"] = [n for n in [None] + list(range(base.calls + 1))
                                          if (lambda r: f"{r.pid:08X}" == row["pid"] and fmt_ivs(r.ivs) == row["ivs"])(
                                              generate_wild(gen, self.tid, self.sid, slots, n, lead))][:3]
        cal = {"offset": off, "offset_agreement": f"{n_off}/{len(rows)}",
               "offset_shifts": sorted({r_["offset"] for r_ in rows if r_["offset"] not in (None, off)}, key=str),
               "trials": rows, "model_matches": f"{model_ok}/{len(rows)}",
               "species_matches": f"{species_ok}/{len(rows)}",
               "reliable_wrong": sum(1 for r_ in rows if r_["reliable"] and not r_["model_ok"]),
               "options": sorted({sp for sp, *_ in slots}) if slots else [],
               "map": [g, n], "pos": [x, y], "area": kind, "lead": lead_to_cfg(lead), "date": datetime.datetime.now().isoformat(timespec="seconds")}
        self.cfg["calibration"] = cal
        md.save_cfg(self.rom.code, self.cfg)
        self.log.write("calibration", **cal)
        say(L(f"[校准] 偏移 = {off} 次 RNG 推进 ({n_off}/{len(rows)} 次一致", f"[Calibration] offset = {off} RNG advances ({n_off}/{len(rows)} agree")
            + (L(f", 其余为 {cal['offset_shifts']}", f", others {cal['offset_shifts']}") if cal["offset_shifts"] else "") + L(f"); 模型完全命中 {model_ok}/{len(rows)}; "
            f"种类/等级与遭遇表一致 {species_ok}/{len(rows)}", f"); model matched exactly {model_ok}/{len(rows)}; species/level match the encounter table {species_ok}/{len(rows)}"))
        if off != self.profile["offset"]:
            say(L(f"[校准] 注意: 实测偏移 {off} 与内置配置 {self.profile['offset']} 不同, 以实测为准", f"[Calibration] Note: the measured offset {off} differs from the built-in {self.profile['offset']}; the measurement is used"))
        if model_ok < len(rows):
            say(L("[校准] 注意: 有试验与模型不符, 这些情况会被标为不可靠并在搜索中跳过", "[Calibration] Note: some trials disagree with the model; such cases are marked unreliable and skipped in the search"))
        return cal

    def validate_rs_calibration(self):
        cal = self.cfg.get("calibration", {})
        rows = cal.get("trials", [])
        if len(rows) < 8 or any(not r.get("model_ok") or not r.get("species_ok") for r in rows):
            raise RuntimeError(L("这个位置还没有校准通过，请重新点「读取当前位置」。", "This position has not passed calibration yet; click “Read current position” again."))

    # Emerald can jump over a generation even on two consecutive button
    # frames. Returning to START and reopening POKéMON advances the RNG
    # outside the normal menu tick. Measure it, never assume a fixed shift.
    _REOPEN_LIMIT = 10
    _REOPEN_WINDOW = 1900

    def _scent_menu(self, *commands):
        # Compare the original menu (including the arrow) to the reopened
        # menu. Exclude animated sprites on the left. GD truecolor is ARGB.
        path = os.path.join(self.c.ipc, "scent_menu.gd")
        if not path.isascii() or ";" in path or any(ch.isspace() for ch in path):
            return None, None
        try:
            result = self.c.chain(*commands, "SHOT " + path, "SEED")
            with open(path, "rb") as f:
                data = f.read()
        finally:
            try:
                os.remove(path)
            except OSError:
                pass
        if len(data) != 153611 or struct.unpack_from(">HHH", data) != (65534, 240, 160):
            return None, None
        panel = b"".join(data[i+144*4:i+960] for i in range(11+8*960, 11+152*960, 960))
        return (panel if len(set(panel)) > 4 else None), int(result[-1]["seed"], 16)

    def _reopen_scent(self, ready_seed, frame, gen_seed, offsets):
        """Yield real encounters only after verifying the menu and press seed."""
        c = self.c
        r0 = c.call("LOAD", SLOT_READY)
        if int(r0["seed"], 16) != ready_seed:
            return
        party = self.party()
        idx = next((i for i, m in enumerate(party) if m and not m["is_egg"] and 230 in m["moves"]), None)
        if idx is None:
            return
        key = f"cp_{r0['seed']}_{r0['frame']}"
        anchor = max(0, frame - self._REOPEN_WINDOW)
        start = max((f for f in self._cp_index().get(key, []) if 0 < f <= anchor), default=0)
        if anchor - start > 10000:
            return  # no usable checkpoint: never repeat the entire long wait
        reference, _ = self._scent_menu(f"LOAD {SLOT_READY}", "FRAMES 12")
        if reference is None:
            return
        first = f"MLOAD {key}_{start}" if start else f"LOAD {SLOT_READY}"
        commands = [first]
        if anchor > start:
            commands.append(f"FRAMES {anchor - start}")
        commands += ["INPUTS B:2,_:16", "MSAVE scent_party"]
        say(L(f"[校正] 相邻帧未命中，从第 {start} 帧重新调整甜甜香气时机，目标不变。",
              f"[Retry] Adjacent frames missed. Retiming Sweet Scent from frame {start} for the same target."))
        c.chain(*commands, timeout=120 + (anchor - start) / 40, fast=anchor-start > 3000)
        elapsed = anchor + 18
        for cycle in range(1, self._REOPEN_LIMIT + 1):
            # Each pass starts in the party list. No walking, bag or save
            # actions. Only select a move if the original screen matches.
            if frame - elapsed < 164 + idx * 12 + 20 + 18 + 10:
                break
            c.chain("MLOAD scent_party", "INPUTS B:2,_:70,A:2,_:90", "MSAVE scent_party")
            elapsed += 164
            select = "DOWN:2,_:10," * idx + "A:2,_:18"
            panel, _ = self._scent_menu("MLOAD scent_party", "INPUTS " + select, "MSAVE scent_open")
            used = elapsed + idx * 12 + 20
            if panel is None or panel == reference:
                return  # unexpected cursor position before moving to a field move
            for _ in range(4):
                panel, seed = self._scent_menu("MLOAD scent_open", "INPUTS DOWN:2,_:16", "MSAVE scent_open")
                used += 18
                if panel == reference:
                    break
            else:
                say(L("[校正] 未能核对甜甜香气菜单，已停止重试。",
                      "[Retry] Could not verify the Sweet Scent menu. Stopping retries."))
                return
            left = distance(seed, gen_seed)
            waits = [(left - o, o) for o in offsets if 2 <= left - o <= self._REOPEN_WINDOW]
            if not waits:
                return
            # Keep a second memory state a few frames before the earliest
            # candidate, so trying both offsets doesn't repeat the menu work.
            skip = max(0, min(n for n, _ in waits) - 10)
            cmds = ["MLOAD scent_open"] + ([f"FRAMES {skip}"] if skip else []) + ["MSAVE scent_press", "SEED"]
            near_seed = int(c.chain(*cmds)[-1]["seed"], 16)
            if near_seed != advance(seed, skip):
                return
            say(L(f"[校正] 已重新打开队伍菜单，第 {cycle} 次核对原目标。",
                  f"[Retry] Reopened the party menu. Checking the original target, pass {cycle}."))
            for wait, off in waits:
                press = advance(gen_seed, -off)
                _, p, result = c.chain("MLOAD scent_press",
                    f"PRESSAT {press:08X} A 1 {wait - skip + 4}",
                    "WATCH {} 100 3000 30".format(self.cfg["enemy_party"]))
                if int(p["press_seed"], 16) != press or int(p["waited"]) != wait - skip:
                    return
                yield cycle, used + wait, dict(press_seed=press, mon=decode(bytes.fromhex(result["data"])),
                    frames_to_encounter=int(result["frames"]),
                    trace=[int(x, 16) for x in result["trace"].split(",") if x != "-"])

    def _scent_attempt(self, t, target, frame, reopen, matched):
        mon = t["mon"]
        trace = t["trace"]
        # Emerald's WATCH records a seed at the end of each frame. The
        # previous tick plus one is an estimate, not a slot identification.
        estimate = distance(t["press_seed"], trace[-2]) + 1 if len(trace) >= 2 else None
        self.log.write("scent_attempt", target_pid=f"{target.pid:08X}", frame=frame,
                       press_seed="%08X" % t["press_seed"], reopened=reopen, offset_estimate=estimate,
                       actual_pid=mon and "%08X" % mon["pid"], level=mon and mon["level"], success=matched)
        return estimate

    def resolve_scent(self, w, press, p, slots, ready_seed):
        """Same input and offset corrections for a trial and the final encounter."""
        off = self.cfg["calibration"]["offset"]
        gen_seed = advance(press, off)
        # primary press frame first; if the map's offset drifts (a wandering
        # NPC can use an extra random number during the animation), also
        # try the frames whose seed + (offset+1 / +2 / -1) is the SAME
        # generation seed - same target, same prediction.
        tries = [(press, w)]
        sched = getattr(self, "_sched", None)
        for k in (1, 2, -1):
            alt = advance(gen_seed, -(off + k))
            if sched is not None:
                fr = next((j for j in range(max(0, w - 8), min(len(sched), w + 8)) if sched[j] == alt), None)
            else:
                fr = w - k
            if fr is not None and fr >= 2 and alt != press:
                tries.append((alt, fr))
        emerald = self.rom.code in ("BPEJ", "BPEE")
        observed, original_wait = [], w
        measured = set()
        rejected = False
        for n_try, (tp, tw) in enumerate(tries):
            if n_try and tw not in measured:
                say(L(f"          偏移可能有变化, 试相邻帧 {tw}（同一个目标）", f"          The offset may have shifted; trying the neighbouring frame {tw} (same target)"))
            t = self.trial(press_seed=tp, max_wait=tw + 1000, target_frame=tw)
            m = t["mon"]
            ok = model.matches_encounter(p, m, self.tid, self.sid)
            if emerald:
                estimate = self._scent_attempt(t, p, tw, 0, ok)
                if estimate is not None and abs(estimate - off) <= 6:
                    observed.append(estimate)
            if ok:
                press, w = tp, tw
                break
            if rejected_outcome(p, m, self.tid, self.sid):
                rejected = True
                break
            # measure the real offset of this press (what the observed
            # Pokemon was generated from) and retry the frame it implies;
            # the retry starts from the auto-save just before the target
            loc = locate_generation(t["press_seed"], t["trace"], m, self.tid, self.sid,
                                    slots=slots, lead=self.lead()) if m else None
            near_offs = [o for o in (loc["all_offsets"] if loc else []) if abs(o - off) <= 6]
            for o in sorted(near_offs, key=lambda o: abs(o - off))[:1]:
                if len(tries) >= 8:
                    continue
                alt = advance(gen_seed, -o)
                if sched is not None:
                    fr = next((j for j in range(max(0, w - 20), min(len(sched), w + 20)) if sched[j] == alt), None)
                else:
                    fr = w + (off - o)
                if fr is not None and fr >= 2 and all(alt != x for x, _ in tries):
                    say(L(f"          实测这次的偏移是 {o}（校准值 {off}），改在第 {fr} 帧按键再试", f"          This time the measured offset was {o} (calibrated {off}); pressing at frame {fr} instead"))
                    tries.insert(n_try + 1, (alt, fr))      # try the measured frame next
                    measured.add(fr)
        if emerald and not ok and not rejected and sched is None and original_wait >= 216:
            # A speed change cannot fill a skipped RNG state. Use only
            # observed offsets, always relative to this exact generation.
            options = list(dict.fromkeys([off] + observed + [
                o for o in self.cfg["calibration"].get("offset_shifts", []) if isinstance(o, int) and abs(o - off) <= 6]))
            if len(options) == 1:
                options.extend([off + 1, off - 1])
            for cycle, actual_frame, retry in self._reopen_scent(ready_seed, original_wait, gen_seed, options):
                t, m = retry, retry["mon"]
                ok = model.matches_encounter(p, m, self.tid, self.sid)
                self._scent_attempt(t, p, actual_frame, cycle, ok)
                if ok:
                    press, w = t["press_seed"], actual_frame
                    break
                if rejected_outcome(p, m, self.tid, self.sid):
                    rejected = True
                    break
        return ok, rejected, w, press, t

    # ------------------------------------------------------------ hunt
    def hunt(self, criteria, min_wait=0, max_wait=60000, attempts=5, pause_on_success=True, release_on_shiny=False):
        off = self.cfg.get("calibration", {}).get("offset")
        if off is None:
            raise RuntimeError(L("还没有校准，请先点「读取当前位置」。", "Not calibrated yet; click “Read current position” first."))
        g, n, x, y = self.location() if self._load_overworld_for_map() else (None, None, None, None)
        slots = self.table_at(g, n, x, y)[1] if g is not None else None
        probs = criteria.problems(slots)
        if probs:
            raise RuntimeError(L("目标条件无法满足: ", "The target conditions cannot be met: ") + "; ".join(probs))
        ready_seed, cands = self.candidates(criteria, min_wait, max_wait, attempts, slots)
        say(L(f"[搜索] 就绪存档种子 {ready_seed:08X} (自开机第 {distance(0, ready_seed)} 次推进), "
            f"{self.rom.map_name(g, n)}, TID/SID {self.tid}/{self.sid}, 偏移 {off}", f"[Search] Ready-save seed {ready_seed:08X} (advance {distance(0, ready_seed)} since power-on), {self.rom.map_name(g, n)}, TID/SID {self.tid}/{self.sid}, offset {off}"))
        cands = list(cands)
        if not cands:
            say(L(f"[搜索] 在 {max_wait} 次推进内没有满足条件的目标; 请扩大 --max-wait 或放宽条件", f"[Search] Within {max_wait} advances no targets meet the conditions; raise --max-wait or loosen the conditions"))
            return None
        for i, (w, press, p) in enumerate(wild_attempts(self, criteria, cands, slots, say), 1):
            gen_seed = advance(press, off)
            desc = self._describe(p, slots)
            say(L(f"[目标 {i}] 等待 {w} 帧 → 按键种子 {press:08X} → 生成种子 {gen_seed:08X} (第 {distance(0, gen_seed)} 次推进)", f"[Target {i}] Wait {w} frames → press seed {press:08X} → generation seed {gen_seed:08X} (advance {distance(0, gen_seed)})"))
            say(L(f"          预测: {desc}", f"          Predicted: {desc}"))
            t0 = time.time()
            original_wait = w
            ok, rejected, w, press, t = self.resolve_scent(w, press, p, slots, ready_seed)
            m = t["mon"]
            actual = self._describe_mon(m, slots) if m else L("无法读取", "unreadable")
            say(L(f"          实际: {actual}   ({time.time() - t0:.0f}s)", f"          Actual: {actual}   ({time.time() - t0:.0f}s)"))
            rec = {"attempt": i, "selected_wait": original_wait, "ready_seed": f"{ready_seed:08X}", "wait": w, "press_seed": f"{press:08X}",
                   "gen_seed": f"{gen_seed:08X}", "gen_index": distance(0, gen_seed),
                   "pred_pid": f"{p.pid:08X}", "pred_ivs": fmt_ivs(p.ivs),
                   "actual_pid": m and f"{m['pid']:08X}", "actual_ivs": m and fmt_ivs(m["ivs"]),
                   "pred_species": p.species, "pred_level": p.level,
                   "actual_species": m and m['species'], "actual_level": m and m['level'],
                   "actual_tid": m and m['tid'], "actual_sid": m and m['sid'],
                   "frames_to_encounter": t["frames_to_encounter"], "success": ok}
            if ok:
                say(L("[成功] 实际生成与预测完全一致", "[Success] The real Pokémon matches the prediction exactly") + (L(" — 闪光!", " — shiny!") if is_shiny(m["pid"], self.tid, self.sid) else ""))
                self.c.call("SAVE", SLOT_SUCCESS)
                self.log.write("hunt_result", **rec)
                if release_on_shiny and is_shiny(m['pid'], self.tid, self.sid):
                    self.c.call('QUIT')
                    say(L('[手动操作] 闪光已保存到槽10，Lua脚本已停止，模拟器继续运行，可直接捕捉。', '[Manual] The shiny is saved in slot 10; the Lua script has stopped and the emulator keeps running, so you can catch it right away.'))
                elif pause_on_success:
                    self.c.call("OVERLAY", "TARGET HIT - paused")
                    self.c.call("PAUSE")
                    say(L(f"[暂停] 模拟器已暂停; 成功状态保存在 slot {SLOT_SUCCESS}", f"[Paused] The emulator is paused; the success state is saved in slot {SLOT_SUCCESS}"))
                return rec
            loc = locate_generation(t["press_seed"], t["trace"], m, self.tid, self.sid,
                                    slots=slots, lead=self.lead()) if m else None
            if rejected:
                rec["analysis"] = {"excluded_iv_roll": True}
                self.log.write("hunt_result", **rec)
                say(L("[复核] 遇到的个体值未达标，本次不计命中。",
                      "[Check] Actual IVs missed the filter. No hit recorded."))
                continue
            rec["analysis"] = {"actual_offsets": loc and loc["all_offsets"][:5],
                               "actual_interrupt_at": loc and loc["result"].interrupt_at,
                               "predicted_interrupt_at": p.interrupt_at}
            say(L(f"[失败] 误差分析: {rec['analysis']}", f"[Failed] Error analysis: {rec['analysis']}"))
            self.log.write("hunt_result", **rec)
        return None

    def candidates(self, criteria, min_wait, max_wait, limit, slots, progress=None):
        """(ready_seed, iterator of (frame_wait, press_seed, prediction))."""
        sched = self.schedule(max_wait)
        self._sched = sched
        ready_seed = int(self.c.chain(f"LOAD {SLOT_READY}", "SEED")[1]["seed"], 16)
        it = model.iter_press_seeds(ready_seed, max(min_wait, 2), max_wait, criteria, self.tid, self.sid,
                                    slots, self.cfg["calibration"]["offset"], limit=limit,
                                    progress=progress, profile=self.profile, schedule=sched, lead=self.lead())
        return ready_seed, it

    def _load_overworld_for_map(self):
        try:
            self.c.call("LOAD", SLOT_READY)
            return True
        except BridgeError:
            return False

    def _describe(self, p, slots):
        ivs = L(" 或 ", " or ").join(dict.fromkeys(fmt_ivs(v.ivs) for v in getattr(p, "variants", [p])))
        s = L(f"PID={p.pid:08X} {nature_name(p.nature)} IV={ivs} 槽位{p.slot}", f"PID={p.pid:08X} {nature_name(p.nature)} IV={ivs} slot {p.slot}")
        if slots:
            s += L(f" {self.rom.name(p.species)}{self._letter(p.species, p.pid)} Lv{p.level} 性别{p.gender}", f" {self.rom.name(p.species)}{self._letter(p.species, p.pid)} Lv{p.level} gender {p.gender}")
        s += L(" 闪光", " shiny") if p.shiny else ""
        return s

    def _describe_mon(self, m, slots):
        ratio = self.rom.gender_ratio(m["species"])
        s = (L(f"PID={m['pid']:08X} {nature_name(m['nature'])} IV={fmt_ivs(m['ivs'])} "
             f"{self.rom.name(m['species'])}{self._letter(m['species'], m['pid'])} Lv{m['level']} "
             f"性别{gender_of(m['pid'], ratio)}", f"PID={m['pid']:08X} {nature_name(m['nature'])} IV={fmt_ivs(m['ivs'])} {self.rom.name(m['species'])}{self._letter(m['species'], m['pid'])} Lv{m['level']} gender {gender_of(m['pid'], ratio)}"))
        return s + (L(" 闪光", " shiny") if is_shiny(m["pid"], self.tid, self.sid) else "")

    @staticmethod
    def _letter(species, pid):
        """ Unown letter suffix (any Unown: the letter is a function of the PID)."""
        from rng.unown import UNOWN, letter_of, letter_name
        return L(f"（{letter_name(letter_of(pid))}）", f" ({letter_name(letter_of(pid))})") if species == UNOWN else ""
