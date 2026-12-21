"""钓鱼刷闪: fishing with a rod registered to SELECT (rng/fishing_model.py).

Same pipeline as the Sweet Scent page (automation/sweet_scent.py): the
player stands facing water with a rod registered to SELECT; 「读取当前位置」
saves that as the ready state, a few real fishing trials check the model on
this spot, the seed schedule after the ready state is searched, and a target
is run by pressing SELECT at its exact seed. The bridge's REEL command plays
the fishing (A on the bite, A after the hook text) the same way every time.

Only reads memory; inputs are normal joypad presses; savestates are used to
retry. Nothing ever writes game RAM, ROM or save data.
"""
import datetime
import json
import os
import struct
import time

from emulator.controller import BridgeError
from emulator import memory_discovery as md
from automation.wild_retry import attempts as wild_attempts
from rng.wild_candidates import qualified
from rng.emerald_rng import advance
from rng.pk3 import decode
from rng.pokemon import is_shiny, fmt_ivs
from rng import fishing_model as FM
from rng.lead import from_cfg, to_cfg
from automation.sweet_scent import SweetScentRunner, Log, say, SLOT_READY, SLOT_SUCCESS
from i18n import L  # noqa: E402

REGISTERED_ITEM = {"rse": 0x496, "frlg": 0x296}      # SaveBlock1.registeredItem
DIRS = {1: (0, 1), 2: (0, -1), 3: (-1, 0), 4: (1, 0)}  # facing: down, up, left, right
ROUTE_119 = (0, 34)                                  # RSE: Feebas check before the slot roll
CAL_HOOKED = 6                                       # calibration: hooked trials wanted
CAL_MAX = 24                                         # ... out of at most this many casts


def ram(code):
    from automation.static_hunt import RAMS
    from automation.tid_sid import GAMES
    return dict(RAMS[code], tasks=GAMES[code]["tasks"], cb2=GAMES[code]["cb2"],
                cb2_overworld=GAMES[code]["cb2_overworld"])


def on_overworld(c, code):
    r = ram(code)
    return int.from_bytes(c.read(r["cb2"], 4), "little") == r["cb2_overworld"]


class FishingRunner(SweetScentRunner):
    def __init__(self, rom_path, ctrl=None):
        super().__init__(rom_path, ctrl)
        self.log = Log("fishing")
        self.ram = ram(self.rom.code)
        self.frlg = self.rom.code[:3] in ("BPR", "BPG")

    # ------------------------------------------------------------ state
    def discover(self, force=False):
        cfg = super().discover(force)
        cfg["enemy_party"] = f"{self.ram['enemy']:08X}"
        md.save_cfg(self.rom.code, cfg)
        return cfg

    def registered_rod(self):
        sb1 = md.save_block_address(self.c, self.cfg, 1)
        item = struct.unpack("<H", self.c.read(sb1 + REGISTERED_ITEM["frlg" if self.frlg else "rse"], 2))[0]
        return FM.ROD_ITEMS.get(item)

    def player(self):
        raw = self.c.read(self.ram["objects"], 16 * 0x24)
        for i in range(16):
            b = raw[0x24 * i:0x24 * (i + 1)]
            if b[0] & 1 and b[8] == 0xFF:
                x, y = struct.unpack_from("<hh", b, 0x10)
                return {"map": (b[0x0A], b[0x09]), "x": x - 7, "y": y - 7, "facing": b[0x18] & 0x0F}
        return None

    def spot(self):
        """(g, n, x, y, fx, fy) of the player and the tile in front."""
        me = self.player()
        g, n, x, y = self.location()
        if me:
            # The player object keeps the previous map ID across a seamless
            # crossing. Use SaveBlock1 for the map and live object for facing.
            x, y = me["x"], me["y"]
        dx, dy = DIRS.get(me["facing"] if me else 2, (0, -1))
        return g, n, x, y, x + dx, y + dy

    def lead_ability(self):
        m = next((m for m in self.party() if m), None)
        if not m or m["is_egg"]:
            return None
        return self.rom.ability(m["species"], m["ability_bit"])

    def check_ready(self):
        """Raise a RuntimeError with what to fix unless the player stands
        facing fishable water with a rod registered to SELECT."""
        from automation.navigator import tile_kind
        if not on_overworld(self.c, self.rom.code):
            raise RuntimeError(L("现在不在大地图上（打开了背包、菜单，或者对话还没结束）。\n"
                               "钓鱼请先按 B 退回大地图，面朝水面站好，再点「读取当前位置」。", "You are not on the map right now (bag or menu open, or a conversation not finished).\nTo fish, press B back to the map, stand facing the water, then click “Read current position”."))
        rod = self.registered_rod()
        if rod is None:
            raise RuntimeError(L("没有把钓竿登记到 SELECT 键。\n请打开背包 →「たいせつなもの」→ 选钓竿 →「とうろく」，"
                               "然后退回大地图，面朝水面站好，再点「读取当前位置」。", "No rod is registered to SELECT.\nOpen the bag → “たいせつなもの” (Key Items) → choose the rod → “とうろく” (Register), then go back to the map, stand facing the water and click “Read current position”."))
        g, n, x, y, fx, fy = self.spot()
        try:
            kind = tile_kind(self.map_data(), g, n, fx, fy)
        except Exception:
            kind = None
        if kind != "water":
            raise RuntimeError(L("面前不是可以钓鱼的水面。\n请走到水边，面朝水面（按一下方向键转身），再点「读取当前位置」。", "You are not facing water you can fish in.\nWalk to the water's edge, face the water (tap a direction to turn), then click “Read current position”."))
        if not self.rom.fishing_table(g, n):
            raise RuntimeError(L(f"{self.rom.map_name(g, n)} 没有钓鱼遭遇表。", f"{self.rom.map_name(g, n)} has no fishing table."))
        return rod

    def prepare(self, from_slot=None):
        raise RuntimeError(L("钓鱼的就绪位置要在游戏里站好后点「读取当前位置」记录（面朝水面，钓竿登记在 SELECT）。", "The fishing ready position is recorded by standing in place in the game and clicking “Read current position” (facing the water, rod registered to SELECT)."))

    # ------------------------------------------------------------ tables
    def rod(self):
        return self.cfg.get("fishing", {}).get("rod", FM.OLD)

    def table_at(self, g, n, x, y):
        t = self.rom.fishing_table(g, n)
        if not t:
            return "fish", None
        keep = {s for _thr, s in FM.ROD_SLOTS[self.rod()]}
        slots = [e if i in keep else None for i, e in enumerate(t)]
        if not self.frlg and (g, n) == ROUTE_119 and self.cfg.get("fishing", {}).get("hook119", {}).get("special"):
            slots.append((328, 20, 25, self.rom.gender_ratio(328)))
        return "fish", slots

    def feebas_call(self):
        g, n, *_ = self.location()
        return not self.frlg and (g, n) == ROUTE_119

    def model_args(self):
        f = self.cfg.get("fishing", {})
        return {"timing": f.get("timing") or FM.timing_for(self.rom.code),
                "feebas_call": self.feebas_call(), "lead_ability": f.get("lead_ability"),
                "lead": from_cfg(f.get("lead"))}

    # ------------------------------------------------------------ one cast
    def _reel(self, first, press_cmd, tail_timeout):
        rod = self.rod()
        cmds = [first, press_cmd, f"REEL {rod} {0 if self.frlg else 1} 4000 {self.ram['tasks']:08X}"]
        r = self.c.chain(*cmds, timeout=tail_timeout)
        return r

    def trial(self, wait_frames=None, press_seed=None, max_wait=200000, target_frame=None):
        """Load the ready state, press SELECT (after N frames or at an exact
        seed), fish. Returns dict(press_seed, result, mon, log)."""
        if press_seed is not None and target_frame and self.cfg.get("fishing", {}).get("hook119"):
            return dict(press_seed=press_seed, result="hooked", mon=self._confirm119(press_seed, target_frame), dots=[], frames=target_frame)
        if press_seed is not None and target_frame and self.checkpoint_every and target_frame > 2 * self.NEAR:
            return self._trial_checkpointed(press_seed, target_frame, max_wait, None)
        if press_seed is not None:
            r = self.c.chain(f"LOAD {SLOT_READY}", f"PRESSAT {press_seed:08X} SELECT 1 {max_wait}",
                             f"REEL {self.rod()} {0 if self.frlg else 1} 4000 {self.ram['tasks']:08X}",
                             timeout=180 + max_wait / 40, fast=max_wait > 3000)
            press = int(r[1]["press_seed"], 16)
        else:
            r = self.c.chain(f"LOAD {SLOT_READY}", f"FRAMES {wait_frames}" if wait_frames else "PING", "SEED",
                             "INPUTS SELECT:1", f"REEL {self.rod()} {0 if self.frlg else 1} 4000 {self.ram['tasks']:08X}",
                             timeout=180)
            press = int(r[2]["seed"], 16)
        return self._result(press, r[-1])

    def _result(self, press, rl):
        res = rl.get("result")
        mon = decode(self.c.read(self.ram["enemy"], 100)) if res == "hooked" else None
        log = [x.split(":") for x in rl.get("log", "").split(",") if x]
        dots = [int(log[i][3]) for i in range(len(log)) if log[i][2] == "4" and (i == 0 or log[i - 1][2] != "4")]
        if res == "norod":
            raise RuntimeError(L("按 SELECT 后没有开始钓鱼：请确认钓竿已登记到 SELECT，而且面朝水面。", "Pressing SELECT did not start fishing: check that the rod is registered to SELECT and you are facing water."))
        return {"press_seed": press, "result": res, "mon": mon, "dots": dots,
                "frames": int(rl.get("frames", 0))}

    def _trial_checkpointed(self, press_seed, target_frame, max_wait, _enemy):
        every = self.checkpoint_every
        near = target_frame - self.NEAR
        r0 = self.c.call("LOAD", SLOT_READY)
        key = f"cp_{r0['seed']}_{r0['frame']}"
        have = [f for f in self._cp_index().get(key, []) if f <= target_frame - 20]
        start = max(have) if have else 0
        reel = f"REEL {self.rod()} {0 if self.frlg else 1} 4000 {self.ram['tasks']:08X}"
        while True:
            rest = max_wait - start
            first = f"MLOAD {key}_{start}" if start else f"LOAD {SLOT_READY}"
            if start:
                say(L(f"          从第 {start} 帧的自动存档继续（不用从头等）", f"          Continuing from the auto-save at frame {start} (no need to wait from the start)"))
            try:
                r = self.c.chain(first, f"PRESSAT {press_seed:08X} SELECT 1 {rest} {every} {key} {start} {near}",
                                 reel, timeout=180 + rest / 40, fast=rest > 3000)
                break
            except BridgeError as e:
                if start and "no memory state" in str(e):
                    with open(os.path.join(self.c.ipc, "checkpoints.json"), "w", encoding="utf-8") as f:
                        json.dump({}, f)
                    start = 0
                    continue
                raise
        reached = start + int(r[1].get("waited", 0))
        self._cp_store(key, [f for f in range(every, reached + 1, every) if f > start] +
                       ([near] if start < near <= reached else []))
        return self._result(int(r[1]["press_seed"], 16), r[-1])

    # ------------------------------------------------------------ calibration
    def _hook119(self, delay):
        cmd = f"REEL {self.rod()} 1 4000 {self.ram['tasks']:08X} WAIT119"
        result = self.c.chain(f"LOAD {SLOT_READY}", f"FRAMES {delay}", "INPUTS SELECT:1",
                              cmd, "MSAVE fish119", "SEED", timeout=180)
        if result[3]["result"] == "ready119":
            return int(result[-1]["seed"], 16)
        return None

    def _trace119(self, count, resume=False):
        from emulator.controller import IPC
        path = os.path.join(IPC, "hook119.bin")
        start = "MLOAD fish119trace" if resume else "MLOAD fish119"
        self.c.chain(start, f"TRACEFILE {count} {path}", "MSAVE fish119trace",
                     timeout=120 + count / 40, fast=count > 3000)
        with open(path, "rb") as f:
            return struct.unpack(f"<{count+1}I", f.read())

    def _confirm119(self, seed, wait):
        rr = self.c.chain("MLOAD fish119", f"PRESSAT {seed:08X} A 1 {wait}", "FRAMES 20",
                          timeout=180 + wait / 40, fast=wait > 3000)
        if int(rr[1]["waited"]) != wait:
            raise RuntimeError(L("上钩后的时机已变化，请重新读取当前位置。", "Hook timing changed. Read the current position again."))
        return decode(self.c.read(self.ram["enemy"], 100))

    def _predict119(self, press, slots, lead, delay, special):
        # The first four advances include CheckFeebas. On a Feebas tile
        # there is no normal slot roll, so calibrate the virtual slot seed.
        seed = advance(press, delay)
        table = [(328, 20, 25, self.rom.gender_ratio(328))] * 10 if special else slots
        p = FM.predict_gen(seed, self.rod(), self.tid, self.sid, table, lead)
        if special:
            for v in p.variants:
                v.slot = 10
        p.fish = FM.FishResult(True, seed, delay)
        return p

    def _calibrate119_group(self, trace, table, lead, low):
        # An offset can have a long PID loop even when its neighbours do not.
        # Keep separate evidence so an uncertain trial never earns a match or
        # eliminates the right offset just because its PID/IVs were interrupted.
        candidates = {d: [] for d in (range(3, 20) if low else (4,))}
        special = None
        for w in range(2, len(trace) - 6):
            press = trace[w]
            if not self._steady119(trace, w) or self._low119(press) != low:
                continue
            m = self._confirm119(press, w)
            if not m or (m["tid"], m["sid"]) != (self.tid, self.sid):
                break
            if special is None:
                special = low and m["species"] == 328
            if (m["species"] == 328) != special:
                break

            for delay in list(candidates):
                pred = self._predict119(press, table, lead, delay, special)
                if not pred.reliable:
                    # Slot and level are determined before the PID loop.
                    if (pred.species, pred.level) != (m["species"], m["level"]):
                        del candidates[delay]
                    continue
                if not FM.matches(pred, m, self.tid, self.sid):
                    del candidates[delay]
                    continue
                candidates[delay].append(dict(delay=w, press_seed=f"{press:08X}", species=m["species"],
                                              level=m["level"], pid=f"{m['pid']:08X}",
                                              ivs=fmt_ivs(m["ivs"]), result="hooked"))
            if not candidates:
                break
            if len(candidates) == 1:
                offset, trials = next(iter(candidates.items()))
                if len(trials) >= 3:
                    return offset, trials, special
        raise RuntimeError(L("119号道路上钩后实测与预测不一致，已停止。请重新读取当前位置。", "Route 119 encounter check failed. Read the current position again."))

    def _calibrate119(self, table, lead):
        say(L("[校准] 119号道路：自动试钓，等待鱼上钩…", "[Calibration] Route 119: waiting for a bite…"))
        for delay in range(1, 7 * CAL_MAX, 7):
            seed = self._hook119(delay)
            if seed is not None:
                break
        else:
            raise RuntimeError(L("连续试钓未上钩，请重新读取当前位置。", "No bite. Read the current position again."))
        trace = self._trace119(180)
        high_offset, high_trials, _ = self._calibrate119_group(trace, table, lead, False)
        low_offset, low_trials, special = self._calibrate119_group(trace, table, lead, True)
        offsets = [high_offset, low_offset]
        rows = high_trials + low_trials
        f = self.cfg["fishing"]
        info = dict(delay=delay, seed=seed, offsets=offsets, special=special)
        f["hook119"] = info
        options = sorted({e[0] for e in table if e} | ({328} if special else set()))
        cal = dict(method="fish", rod=self.rod(), timing=f["timing"], hook119=info, trials=rows,
                   options=options, model_matches=f"{len(rows)}/{len(rows)}", offset=4,
                   map=list(ROUTE_119), pos=f["spot"][2:4], area="fish", lead=to_cfg(lead),
                   date=datetime.datetime.now().isoformat(timespec="seconds"))
        self.cfg["calibration"] = cal
        md.save_cfg(self.rom.code, self.cfg)
        self.log.write("calibration", **cal)
        say(L(f"[校准] 119号道路：上钩后 {len(rows)} 次实测全部吻合。", f"[Calibration] Route 119: all {len(rows)} encounters matched. ") +
            (L("当前水格可钓到丑丑鱼。", "Feebas tile confirmed.") if special else L("当前水格为普通钓点。", "Regular fishing tile.")))
        return cal

    @staticmethod
    def _steady119(trace, w):
        return advance(trace[w], 6) == trace[w+6]

    @staticmethod
    def _low119(seed):
        return (advance(seed, 4) >> 16) % 100 < 50

    def _candidates119(self, info, criteria, min_wait, max_wait, limit, slots, progress):
        from app_paths import ROOT
        seed = self._hook119(info["delay"])
        if seed != info["seed"]:
            raise RuntimeError(L("无法还原上钩时机，请重新读取当前位置。", "Hook state changed. Read the current position again."))
        lead = from_cfg(self.cfg["fishing"]["lead"])
        # Cache only the sequence tied to this exact ready state and calibration.
        import hashlib
        key = hashlib.sha256(json.dumps(self.cfg["calibration"], sort_keys=True).encode()).hexdigest()[:20]
        path = os.path.join(ROOT, "work", "route119_" + self.rom.code + ".bin")
        def it():
            seq = [seed]
            try:
                with open(path, "rb") as f:
                    if f.read(20) == key.encode():
                        raw = f.read()
                        if raw and len(raw) % 4 == 0 and struct.unpack_from("<I", raw)[0] == seed:
                            seq = list(struct.unpack(f"<{len(raw)//4}I", raw))
            except OSError:
                pass
            found = 0
            resume = False
            for w in range(max(min_wait, 2), max_wait + 1):
                if w + 6 >= len(seq):
                    end = min(max_wait+6, max(w+6, len(seq)+9999))
                    part = self._trace119(end-(len(seq)-1) if resume else end, resume)
                    if resume:
                        if part[0] != seq[-1]:
                            raise RuntimeError(L("钓鱼时机已改变，请重新读取。", "Fishing timing changed. Read again."))
                        seq.extend(part[1:])
                    else:
                        seq = list(part)
                    resume = True
                    with open(path + ".tmp", "wb") as f:
                        f.write(key.encode())
                        f.write(struct.pack(f"<{len(seq)}I", *seq))
                    os.replace(path + ".tmp", path)
                if progress and w % 10000 == 0:
                    progress(w, max_wait)
                if not self._steady119(seq, w):
                    continue
                low = self._low119(seq[w])
                p = self._predict119(seq[w], slots, lead, info["offsets"][int(low)], low and info["special"])
                p = qualified(p, criteria) if p.reliable else None
                if p is not None:
                    yield w, seq[w], p
                    found += 1
                    if limit > 0 and found >= limit:
                        return
        return seed, it()


    def calibrate(self, delays=None):
        """Cast from the ready state until CAL_HOOKED fish were hooked and
        compare every cast with the model (dots, bite, the Pokemon). If the
        stored timing does not explain them, try small shifts."""
        rod = self.check_ready()
        g, n, x, y, fx, fy = self.spot()
        lead = self.lead_at("fish", g, n)
        self.cfg["fishing"] = {"rod": rod, "lead_ability": self.lead_ability(), "spot": [g, n, x, y, fx, fy],
                               "timing": FM.timing_for(self.rom.code), "lead": to_cfg(lead)}
        if lead:
            say(L(f"[校准] 遇敌条件：{lead.describe()}，已计入预测", f"[Calibration] Encounter modifiers: {lead.describe()}, included in the prediction"))
        table = self.table_at(g, n, x, y)[1]
        if not self.frlg and (g, n) == ROUTE_119:
            return self._calibrate119(table, lead)
        say(L(f"[校准] 用{FM.ROD_NAMES[rod]}在这里实际钓 {CAL_HOOKED} 条鱼（最多甩 {CAL_MAX} 次），核对按键到生成的乱数过程…", f"[Calibration] Really catching {CAL_HOOKED} fish here with the {FM.ROD_NAMES[rod]} (at most {CAL_MAX} casts) to check the RNG from button press to generation…"))
        rows, hooked = [], 0
        for i in range(CAL_MAX):
            t = self.trial(wait_frames=1 + 7 * i)
            m = t["mon"]
            row = {"delay": 1 + 7 * i, "press_seed": f"{t['press_seed']:08X}", "result": t["result"], "dots": t["dots"]}
            if m:
                if m["tid"] != self.tid or m["sid"] != self.sid:
                    raise RuntimeError(L("钓上来的宝可梦读取异常（训练家 ID 不一致），请重新读取当前位置。", "The hooked Pokémon read back wrong (Trainer ID differs); read the current position again."))
                hooked += 1
                row.update(pid=f"{m['pid']:08X}", ivs=fmt_ivs(m["ivs"]), species=m["species"], level=m["level"],
                           mon=m)
            rows.append(row)
            say(L(f"  第 {i + 1} 次: ", f"  Cast {i + 1}: ") + (L(f"钓到 {self.rom.name(m['species'])} Lv{m['level']} PID={m['pid']:08X}", f"hooked {self.rom.name(m['species'])} Lv{m['level']} PID={m['pid']:08X}")
                                       if m else L("没有上钩", "no bite")) + L(f"  点数 {t['dots']}", f"  dots {t['dots']}"))
            if hooked >= CAL_HOOKED:
                break
        if hooked < 3:
            raise RuntimeError(L(f"甩竿 {len(rows)} 次只钓到 {hooked} 条，无法核对。请确认这里能钓到宝可梦。", f"Only {hooked} fish hooked in {len(rows)} casts; cannot check. Make sure Pokémon can be fished here."))

        base = self.cfg["fishing"]["timing"]

        def score(tm):
            ok = 0
            for row in rows:
                s, p = FM.predict(int(row["press_seed"], 16), rod, self.rom.code, self.tid, self.sid, table,
                                  tm, self.feebas_call(), self.cfg["fishing"]["lead_ability"], lead)
                good = s.dots == row["dots"] and s.ok == (row["result"] == "hooked")
                if good and s.ok:
                    good = FM.matches(p, row["mon"], self.tid, self.sid)
                ok += good
            return ok
        best = (score(base), base)
        if best[0] < len(rows):
            for dd in (0, -1, 1, -2, 2):
                for dh in range(-4, 5):
                    tm = dict(base, dots1=base["dots1"] + dd, hook=base["hook"] + dh)
                    k = score(tm)
                    if k > best[0]:
                        best = (k, tm)
        n_ok, tm = best
        for row in rows:
            row.pop("mon", None)
        cal = {"method": "fish", "rod": rod, "timing": tm, "model_matches": f"{n_ok}/{len(rows)}",
               "trials": rows, "offset": tm["hook"], "options": sorted({e[0] for e in table if e}) if table else [],
               "map": [g, n], "pos": [x, y], "area": "fish", "lead": to_cfg(lead),
               "date": datetime.datetime.now().isoformat(timespec="seconds")}
        self.cfg["fishing"]["timing"] = tm
        self.cfg["calibration"] = cal
        md.save_cfg(self.rom.code, self.cfg)
        self.log.write("calibration", **cal)
        say(L(f"[校准] {FM.ROD_NAMES[rod]}：{len(rows)} 次甩竿里模型完全对上 {n_ok} 次", f"[Calibration] {FM.ROD_NAMES[rod]}: the model matched {n_ok} of {len(rows)} casts exactly") +
            ("" if tm == base else L(f"（这里的时机与内置值不同，已按实测调整 {tm}）", f" (the timing here differs from the built-in value; adjusted to the measurement {tm})")))
        if n_ok < len(rows):
            raise RuntimeError(L(f"这里的钓鱼过程有 {len(rows) - n_ok} 次和模型对不上（可能附近有走动的 NPC），"
                               "预测会不准。请换一个附近没有人走动的水边再试。", f"The fishing here disagreed with the model {len(rows) - n_ok} times (maybe a walking NPC nearby), so predictions would be wrong. Try another spot by the water with nobody walking around."))
        return cal

    def validate_rs_calibration(self):
        cal = self.cfg.get("calibration", {})
        k, n = (cal.get("model_matches") or "0/1").split("/")
        if not self.frlg and cal.get("map") == list(ROUTE_119):
            if not cal.get("hook119") or cal["hook119"] != self.cfg.get("fishing", {}).get("hook119"):
                raise RuntimeError(L("119号道路需要重新读取当前位置。", "Read your Route 119 position again."))
        if cal.get("method") != "fish" or k != n:
            raise RuntimeError(L("这个钓鱼位置还没有通过校准，请重新点「读取当前位置」。", "This fishing spot has not passed calibration yet; click “Read current position” again."))

    # ------------------------------------------------------------ search
    def candidates(self, criteria, min_wait, max_wait, limit, slots, progress=None):
        info = self.cfg.get("fishing", {}).get("hook119")
        if info and self.feebas_call():
            return self._candidates119(info, criteria, min_wait, max_wait, limit, slots, progress)
        sched = self.schedule(max_wait)
        self._sched = sched
        ready_seed = int(self.c.chain(f"LOAD {SLOT_READY}", "SEED")[1]["seed"], 16)
        rod, code, args = self.rod(), self.rom.code, self.model_args()

        def it():
            found = 0
            mw = min(max_wait, len(sched) - 1) if sched is not None else max_wait
            s = advance(ready_seed, max(min_wait, 2))
            for w in range(max(min_wait, 2), mw + 1):
                press = sched[w] if sched is not None else s
                s = advance(s, 1)
                if progress and w % 20000 == 0:
                    progress(w, mw)
                _f, p = FM.predict(press, rod, code, self.tid, self.sid, slots, **args)
                p = qualified(p, criteria) if p is not None and p.reliable else None
                if p is None:
                    continue
                yield w, press, p
                found += 1
                if limit > 0 and found >= limit:
                    return
        return ready_seed, it()

    def _describe(self, p, slots):
        s = super()._describe(p, slots)
        f = getattr(p, "fish", None)
        if f and f.dots:
            s += L(f"  （{len(f.dots)} 轮点数 {'/'.join(map(str, f.dots))}）", f"  ({len(f.dots)} rounds of dots {'/'.join(map(str, f.dots))})")
        return s

    # ------------------------------------------------------------ hunt
    def hunt(self, criteria, min_wait=0, max_wait=60000, attempts=5, pause_on_success=True, release_on_shiny=False):
        if not self.cfg.get("calibration", {}).get("method") == "fish":
            raise RuntimeError(L("需要先在水边读取当前位置并校准", "Read the current position by the water and calibrate first"))
        self.c.call("LOAD", SLOT_READY)
        slots = self.slots_here()
        probs = criteria.problems(slots)
        if probs:
            raise RuntimeError(L("目标条件无法满足: ", "The target conditions cannot be met: ") + "; ".join(probs))
        ready_seed, cands = self.candidates(criteria, min_wait, max_wait, attempts, slots)
        rod = self.rod()
        say(L(f"[搜索] 就绪存档种子 {ready_seed:08X}，{FM.ROD_NAMES[rod]}，TID/SID {self.tid}/{self.sid}", f"[Search] Ready-save seed {ready_seed:08X}, {FM.ROD_NAMES[rod]}, TID/SID {self.tid}/{self.sid}"))
        cands = list(cands)
        if not cands:
            say(L(f"[搜索] 在 {max_wait} 帧内没有满足条件的目标; 请扩大范围或放宽条件", f"[Search] Within {max_wait} frames no targets meet the conditions; widen the range or loosen the conditions"))
            return None
        for i, (w, press, p) in enumerate(wild_attempts(self, criteria, cands, slots, say), 1):
            key = "A" if self.cfg["fishing"].get("hook119") else "SELECT"
            say(L(f"[目标 {i}] 等待 {w} 帧 → 按 {key} 的种子 {press:08X}", f"[Target {i}] Wait {w} frames → seed when pressing {key} {press:08X}"))
            say(L(f"          预测: {self._describe(p, slots)}", f"          Predicted: {self._describe(p, slots)}"))
            t0 = time.time()
            t = self.trial(press_seed=press, max_wait=w + 1000, target_frame=w)
            m = t["mon"]
            ok = FM.matches(p, m, self.tid, self.sid)
            actual = self._describe_mon(m, slots) if m else (L("没有上钩", "no bite") if t["result"] == "fail" else L("无法读取", "unreadable"))
            if self.cfg["fishing"].get("hook119"):
                say(L(f"          实际: {actual}", f"          Actual: {actual}"))
            else:
                say(L(f"          实际: {actual}  点数 {t['dots']}   ({time.time() - t0:.0f}s)", f"          Actual: {actual}  dots {t['dots']}   ({time.time() - t0:.0f}s)"))
            rec = {"attempt": i, "ready_seed": f"{ready_seed:08X}", "wait": w, "press_seed": f"{press:08X}",
                   "actual_press": f"{t['press_seed']:08X}", "pred_dots": p.fish.dots, "actual_dots": t["dots"],
                   "pred_pid": f"{p.pid:08X}", "pred_ivs": fmt_ivs(p.ivs), "pred_species": p.species,
                   "actual_pid": m and f"{m['pid']:08X}", "actual_ivs": m and fmt_ivs(m["ivs"]),
                   "actual_species": m and m["species"], "success": ok}
            self.log.write("hunt_result", **rec)
            if ok:
                shiny = is_shiny(m["pid"], self.tid, self.sid)
                say(L("[成功] 实际生成与预测完全一致", "[Success] The real Pokémon matches the prediction exactly") + (L(" — 闪光!", " — shiny!") if shiny else ""))
                self.c.call("SAVE", SLOT_SUCCESS)
                if release_on_shiny and shiny:
                    self.c.call("QUIT")
                    say(L("[手动操作] 闪光已保存到槽10，Lua脚本已停止，模拟器继续运行，可直接捕捉。", "[Manual] The shiny is saved in slot 10; the Lua script has stopped and the emulator keeps running, so you can catch it right away."))
                elif pause_on_success:
                    self.c.call("OVERLAY", "TARGET HIT - paused")
                    self.c.call("PAUSE")
                    say(L(f"[暂停] 模拟器已暂停; 成功状态保存在 slot {SLOT_SUCCESS}", f"[Paused] The emulator is paused; the success state is saved in slot {SLOT_SUCCESS}"))
                return rec
            say(L("[失败] 和预测不一致；已记录到日志。", "[Failed] Does not match the prediction; written to the log."))
        return None
