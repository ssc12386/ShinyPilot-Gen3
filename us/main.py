"""gba-agent: automatic Gen 3 RNG manipulation (Emerald JP Sweet Scent) on VBA-RR.

One-command run (launches VBA-RR, loads the bridge, boots the save, discovers
addresses, prepares + calibrates if needed, then hunts):

  python main.py --shiny
  python main.py --nature 固执 --min-iv atk=31 --gender M
  python main.py --any                       # first predicted encounter (acceptance test)

Other modes:
  python main.py --search-only --shiny       # just list predicted targets
  python main.py --calibrate                 # force re-calibration
"""
import argparse
import json
import os
import sys
import time

from app_paths import ROOT, initialize
initialize()
if not getattr(sys, 'frozen', False):
    sys.path.insert(0, ROOT)

from emulator.controller import Controller, BridgeError  # noqa: E402
from rng.pokemon import parse_nature, STATS  # noqa: E402
from rng.shiny_search import Criteria  # noqa: E402
from rng.wild_candidates import iv_options
from automation.wild_retry import ticket, verified_targets
import ability_names as abilities
from frame_range import DEFAULT_FRAMES
from i18n import L  # noqa: E402

VBA = os.path.join(ROOT, "emulator", "vba-rr", "vba-rr.exe")
# Supported games. boot = inputs from power-on to the overworld (Continue).
GAMES = {
    "ruby": {"rom": os.path.join(ROOT, "work", "ruby_us.gba"), "name": L("红宝石", "Ruby")},
    "sapphire": {"rom": os.path.join(ROOT, "work", "sapphire_us.gba"), "name": L("蓝宝石", "Sapphire")},
    "emerald": {"rom": os.path.join(ROOT, "work", "emerald_us.gba"), "name": L("绿宝石", "Emerald"),
                "boot": "_:300,START:3,_:400,START:3,_:200,START:3,_:150,A:3,_:300"},
    "firered": {"rom": os.path.join(ROOT, "work", "firered_us.gba"), "name": L("火红", "FireRed"),
                "boot": "_:600,START:3,_:200,A:3,_:200,B:3,_:150"},
    "leafgreen": {"rom": os.path.join(ROOT, "work", "leafgreen_us.gba"), "name": L("叶绿", "LeafGreen"),
                  "boot": "_:600,START:3,_:200,A:3,_:200,B:3,_:150"},
}
def parse_args():
    ap = argparse.ArgumentParser(description="Gen 3 Sweet Scent RNG automation")
    ap.add_argument("--game", choices=list(GAMES), default="emerald")
    ap.add_argument("--rom", help="override the ROM path of --game")
    ap.add_argument("--attach", action="store_true", help="use an already running VBA-RR+bridge")
    ap.add_argument("--manual-open", action="store_true", help="open imported save for manual positioning")
    ap.add_argument("--capture-current", action="store_true", help="capture the live Sweet Scent menu and calibrate")
    ap.add_argument("--method", choices=("scent", "fish"), help="wild page: the method picked in the window (checked)")
    ap.add_argument('--ready-id', help='require the exact ready snapshot used by the selected table row')
    ap.add_argument('--target-row', type=json.loads, help='expected encounter from the selected table row')
    ap.add_argument('--target-snapshot', help='validate table snapshot before execution')
    ap.add_argument("--any", action="store_true", help="no filter: first predicted encounter")
    ap.add_argument("--shiny", action="store_true")
    ap.add_argument("--nature")
    ap.add_argument("--ability-id", type=int, choices=range(1, len(abilities.NAMES)))
    ap.add_argument("--gender", choices=["M", "F"])
    ap.add_argument("--min-iv", action="append", default=[], help="IV >= N, e.g. atk=28 (repeatable)")
    ap.add_argument("--max-iv", action="append", default=[], help="IV <= N, e.g. spe=0 (repeatable)")
    ap.add_argument("--iv", action="append", default=[], help="IV == N exactly, e.g. hp=16 (repeatable)")
    ap.add_argument("--slot", type=int, action="append", help="allowed encounter slot 0-11")
    ap.add_argument("--species", type=int, action="append", help="allowed species id (internal)")
    ap.add_argument("--min-wait", type=int, default=30)
    ap.add_argument("--max-wait", type=int, default=DEFAULT_FRAMES, help="search range in RNG advances")
    ap.add_argument("--attempts", type=int, default=5)
    ap.add_argument("--calibrate", action="store_true", help="force calibration")
    ap.add_argument("--prepare", action="store_true", help="rebuild ready state from slot 1")
    ap.add_argument("--search-only", action="store_true")
    ap.add_argument("--limit", type=int, default=20, help="max targets listed by --search-only")
    ap.add_argument("--checkpoint-every", type=int, default=10000, help="auto-save every N frames during a long wait (0 = off)")
    ap.add_argument("--table", action="store_true", help="also print ROW<TAB>json lines (for the GUI)")
    ap.add_argument("--target-wait", type=int, help="execute the listed target with this wait value")
    ap.add_argument("--no-pause", action="store_true")
    ap.add_argument('--release-on-shiny', action='store_true', help='stop Lua and leave controls manual after a shiny hit')
    ap.add_argument("--keep-open", action="store_true", help="do not close VBA-RR at the end")
    # 表里 ID 刷取 (new game from a clean ROM)
    ap.add_argument("--tid", type=int, help="trainer ID generation: target TID 0-65535")
    ap.add_argument("--sid", type=int, help="target secret ID 0-65535 (omit for a random SID)")
    ap.add_argument("--name", default="RED", help="player name (1-7 characters)")
    ap.add_argument("--player-gender", choices=["M", "F"], default="M")
    ap.add_argument("--rival-name", default="", help="FRLG rival name (kana, 1-5 chars); empty: the list's preset")
    ap.add_argument("--out-dir", help="where the finished .sav is written")
    # 御三家刷闪 (FireRed / LeafGreen JP, standing in front of a ball in Oak's lab)
    ap.add_argument("--starter", action="store_true", help="starter shiny hunt instead of Sweet Scent")
    ap.add_argument("--reset-seed", action="store_true", help="Start with a new seed")
    ap.add_argument("--auto-reseed", action="store_true", help="Restart after each empty search")
    ap.add_argument("--static", action="store_true", help="static shiny hunt: static / gift Pokemon, auto-recognised")
    ap.add_argument("--prize", type=int, help="static hunt: Game Corner prize menu index 0-4")
    ap.add_argument("--target", help="static hunt: the target key picked in the window (checked against the position)")
    return ap.parse_args()


def run_tidsid(a):
    from automation.tid_sid import TidSidRunner, Stop
    from emulator.controller import acquire_run_lock
    import json

    def say(msg):
        print(msg, flush=True)

    def status(**k):
        print("TIDSTAT\t" + json.dumps(k, ensure_ascii=False), flush=True)
    if not acquire_run_lock():
        say(L("[错误] 已经有一个任务在运行。请等它结束或先点「停止」。", "[Error] A task is already running. Wait for it to finish or click “Stop” first."))
        sys.exit(2)
    if not 0 <= a.tid <= 65535 or (a.sid is not None and not 0 <= a.sid <= 65535):
        say(L("[错误] 表ID和里ID必须在 0～65535 之间", "[Error] The TID and SID must be between 0 and 65535"))
        sys.exit(1)
    try:
        r = TidSidRunner(a.rom, log=say, status=status)
        r.run(a.tid, a.sid, name=a.name, gender=a.player_gender, out_dir=a.out_dir, rival_name=a.rival_name)
    except (Stop, ValueError) as e:
        say(L(f"[错误] {e}", f"[Error] {e}"))
        status(phase=L("失败", "failed"), result=str(e))
        sys.exit(1)
    except BridgeError as e:
        say(L(f"[错误] 执行中断：{e}", f"[Error] Interrupted: {e}"))
        status(phase=L("中断", "interrupted"), result=str(e))
        sys.exit(1)


def ability_targets(rom, targets, wanted, limit):
    """Apply species-specific abilities before the row limit."""
    pairs = {}
    found = 0
    for wait, press, mon in targets:
        species = mon.species
        ability = None
        if species:
            if species not in pairs:
                pairs[species] = abilities.pair(rom, species)
            ability = abilities.resolve(pairs[species], mon.pid & 1)
        if wanted and ability != wanted:
            continue
        yield wait, press, mon, ability
        found += 1
        if limit > 0 and found >= limit:
            return


def run_starter(a, crit):
    """御三家刷闪. With --manual-open: open the imported save for the player to
    walk to a ball. With --capture-current: attach to that game, record the
    state (facing the ball), build the checkpoint, calibrate and list targets.
    --search-only alone: list targets again from the stored calibration (no
    emulator). --target-wait: execute one listed target."""
    import json
    from automation import starter as S
    from automation import manual_session as ms
    from emulator.controller import acquire_run_lock
    from rng.rom_data import RomData
    say = S.say
    if not acquire_run_lock():
        say(L("[错误] 已经有一个乱数任务在运行（可能是另一个窗口或命令行）。请等它结束或先点「停止」，再开始新的。", "[Error] An RNG task is already running (maybe another window or a command line). Wait for it to finish or click “Stop” before starting a new one."))
        sys.exit(2)
    code = RomData(a.rom).code
    if code not in S.GAMES:
        say(L("[错误] 御三家刷闪目前只支持火红、叶绿日版。", "[Error] Starter shiny hunting currently supports only FireRed and LeafGreen (JP)."))
        sys.exit(1)
    if a.manual_open:
        try:
            ms.open_manual(a.rom, code)
        except (OSError, RuntimeError, ValueError) as e:
            say(L(f"[错误] {e}", f"[Error] {e}"))
            sys.exit(1)
        say(L("[手动定位] 已打开导入的存档。请在游戏中走到大木研究所，站在想要的精灵球正下方，按 ↑ 面朝球，不要按 A。", "[Manual setup] The imported save is open. In the game, go to Oak's Lab, stand right below the Poké Ball you want, press ↑ to face it, and do not press A."))
        say(L("[手动定位] 然后回到助手点击「读取当前位置」。", "[Manual setup] Then come back and click “Read current position”."))
        return

    def list_rows(r):
        snap = S.snapshot(a.rom, code)
        cfg = r.cfg
        say("STARTER	" + json.dumps({"species": cfg["species"], "name": r.rom.name(cfg["species"]),
                                       "zh": S.BALL_ZH[cfg["species"]], "tid": cfg["tid"], "sid": cfg["sid"],
                                       "pos": cfg["pos"], "ready_id": cfg["ready_id"],
                                       "offset": cfg["calibration"]["offset"]}, ensure_ascii=False))
        say(L(f"[搜索] 开始计算预测目标（范围 {a.max_wait} 帧）…", f"[Search] Calculating predicted targets (range {a.max_wait} frames)…"))
        n = 0
        targets = r.targets(crit, 0, a.max_wait, 0,
                                     progress=lambda w_, m: say(L(f"[进度] 已搜索 {w_}/{m} 帧", f"[Progress] Searched {w_}/{m} frames")))
        for w, press, p, ability in ability_targets(r.rom, targets, a.ability_id, a.limit):
            n += 1
            say("ROW	" + json.dumps(dict(r.row(w, press, p, snap), ability_id=ability), ensure_ascii=False))
        if not n:
            say(L(f"[搜索] 在 {a.max_wait} 帧内没有满足条件的目标; 请扩大搜索范围或放宽条件", f"[Search] Within {a.max_wait} frames no targets meet the conditions; widen the search range or loosen the conditions"))
        else:
            say(L(f"[列表] 共 {n} 个目标。请在表格中选中一行，再点「刷选中目标」。", f"[List] {n} targets. Select a row in the table, then click “Hunt selected target”."))

    class Offline:          # stand-in controller for listing without an emulator
        def call(self, *args, **kw):
            return {}
    c = v = None
    try:
        if a.capture_current:
            c = ms.capture_current(a.rom, code, slot=S.SLOT_READY,
                                   hint=L("请先打开游戏，再走到精灵球前面。", "Open the game first, then walk up to the Poké Ball."))
            r = S.StarterRunner(a.rom, c)
            r.refresh()
            list_rows(r)
            c.chain(f"LOAD {S.SLOT_READY}", "QUIT")
            ms.record_ready_session(a.rom, code)
            say(L("[列表] 已恢复到站在精灵球前的状态，Lua 已停止；可以继续手动操作或选目标执行。", "[List] Back in the state standing at the Poké Ball; Lua has stopped. You can keep playing by hand or pick a target to run."))
            return
        if a.target_wait is None:
            if not S.load_cfg(code).get("calibration") or S.snapshot(a.rom, code).get("error"):
                raise RuntimeError(L("还没有读取过站在精灵球前的状态（或存档已更换），请先点「读取当前位置」。", "The state standing at the Poké Ball has not been read yet (or the save changed); click “Read current position” first."))
            r = S.StarterRunner(a.rom, Offline())
            list_rows(r)
            return
        reason = S.unavailable_reason(json.loads(a.target_snapshot or "null"), S.snapshot(a.rom, code))
        if not reason and a.ready_id and S.load_cfg(code).get("ready_id") != a.ready_id:
            reason = L("位置已刷新，请重新选择目标", "The position was refreshed; pick the target again")
        if reason:
            raise RuntimeError(reason)
        v, c = launch(a.rom)
        ms.record_ready_session(a.rom, code, v.proc.pid)
        c.on_progress = lambda i, n: say(L(f"[等待] 已推进 {i} / {n} 帧，请勿操作模拟器", f"[Waiting] Advanced {i} / {n} frames, do not touch the emulator"))
        r = S.StarterRunner(a.rom, c)
        rec = r.execute(a.target_wait, release_on_shiny=a.release_on_shiny, pause_on_success=not a.no_pause)
        a.keep_open = True
        if rec:
            say(L(f"[完成] 日志: {r.log.path}", f"[Done] Log: {r.log.path}"))
        else:
            c.chain(f"LOAD {S.SLOT_READY}", "QUIT")
            say(L(f"[结束] 未命中; 已恢复到站在精灵球前的状态。日志: {r.log.path}", f"[End] Not hit; back in the state standing at the Poké Ball. Log: {r.log.path}"))
            sys.exit(2)
    except (BridgeError, RuntimeError) as e:
        say(L(f"[错误] {e}", f"[Error] {e}"))
        if c is not None and not isinstance(c, Offline):
            # slot 3 was written by this capture / checked by the snapshot:
            # put the game back in front of the ball and give the keys back
            try:
                c.chain(f"LOAD {S.SLOT_READY}", "QUIT", timeout=10)
                a.keep_open = True
            except Exception:
                pass
            if a.capture_current:
                ms.record_ready_session(a.rom, code)   # allows another ③ in the same window
        sys.exit(1)
    finally:
        if v and not a.keep_open:
            v.kill()


def verify_encounter(row, pid, species, level, ivs, shiny):
    if (row["pid"] != f"{pid:08X}" or row["species_id"] != species or
            row["level"] != level or row["shiny"] != shiny or
            [ivs[key] for key in STATS] not in (row.get("iv_options") or [row["ivs"]])):
        raise RuntimeError(L("重新预测的宝可梦与所选行不一致，已停止。请重新读取当前位置。",
                             "Prediction changed. Stopped before executing. Read the current position again."))


class SelectedCriteria(Criteria):
    def __init__(self, row):
        super().__init__()
        self.row = row
        self.original = Criteria(**row["retry"]["criteria"]) if row.get("retry") else None

    def match(self, candidate):
        if self.row.get("iv_verified"):
            # A different possible IV roll of this same PID is not the selected one.
            if [candidate.ivs[k] for k in STATS] != self.row["ivs"]:
                return False
        if self.original is not None and not self.original.match(candidate):
            return False
        verify_encounter(self.row, candidate.pid, candidate.species, candidate.level,
                         candidate.ivs, candidate.shiny)
        return True


def verify_static_row(cfg, code, wait, row):
    from rng.emerald_rng import advance
    from automation.starter import method1
    from rng.pokemon import is_shiny
    if cfg.get("per_frame") == "1":
        seed = advance(int(cfg["check_seed"], 16), wait)
    else:
        path = os.path.join(ROOT, "work", f"static_{code}_{cfg['check_seed']}.bin")
        try:
            with open(path, "rb") as stream:
                stream.seek(wait * 4)
                data = stream.read(4)
                if len(data) != 4 or os.fstat(stream.fileno()).st_size % 4:
                    raise OSError("Incomplete seed schedule")
            seed = int.from_bytes(data, "little")
        except OSError as exc:
            raise RuntimeError(L("定点帧记录缺失或不完整，请重新读取当前位置。",
                                 "Missing or incomplete frame data. Read the current position again.")) from exc
    if row["press"] != f"{seed:08X}":
        raise RuntimeError(L("所选帧的种子已变化，请重新读取当前位置。",
                             "The selected frame seed changed. Read the current position again."))
    pid, ivs = method1(advance(seed, cfg["calibration"]["offset"]))
    verify_encounter(row, pid, cfg["species"], cfg["level"], ivs, is_shiny(pid, cfg["tid"], cfg["sid"]))


def run_static(a, crit):
    """定点刷闪 (automation/static_hunt.py): same steps as run_starter, but the
    target is recognised from the live position (map, tile, facing, object)."""
    import json
    from automation import static_hunt as S
    from automation import manual_session as ms
    from emulator.controller import acquire_run_lock
    from rng.rom_data import RomData
    say = S.say
    if not acquire_run_lock():
        say(L("[错误] 已经有一个乱数任务在运行（可能是另一个窗口或命令行）。请等它结束或先点「停止」，再开始新的。", "[Error] An RNG task is already running (maybe another window or a command line). Wait for it to finish or click “Stop” before starting a new one."))
        sys.exit(2)
    code = RomData(a.rom).code
    if code not in S.CODES:
        say(L("[错误] 定点刷闪目前只支持日版的红宝石、蓝宝石、绿宝石、火红、叶绿。", "[Error] Static shiny hunting currently supports only the JP Ruby, Sapphire, Emerald, FireRed and LeafGreen."))
        sys.exit(1)
    if a.manual_open:
        try:
            ms.open_manual(a.rom, code)
        except (OSError, RuntimeError, ValueError) as e:
            say(L(f"[错误] {e}", f"[Error] {e}"))
            sys.exit(1)
        if a.target in S.TV_ROAMERS:
            say(S.T[a.target]["how"])
        else:
            say(L("[手动定位] 已打开导入的存档。请在游戏中走到要刷的定点宝可梦前面，面朝它，不要按 A（刷法见「全部定点目标与刷法」）。", "[Manual setup] The imported save is open. In the game, walk up to the static Pokémon you want, face it and do not press A (see “All static targets and how to hunt them”)."))
            say(L("[手动定位] 然后回到助手点击「读取当前位置」。", "[Manual setup] Then come back and click “Read current position”."))
        return

    auto_reseed = getattr(a, "auto_reseed", False)
    reseeding = a.reset_seed or auto_reseed

    def list_rows(r):
        snap = S.snapshot(a.rom, code)
        cfg = r.cfg
        t = S.T[cfg["target"]]
        say("STATIC	" + json.dumps({"key": t["key"], "name": t["name"], "species": cfg["species"],
                                      "jp": r.rom.name(cfg["species"]), "level": cfg["level"], "tid": cfg["tid"],
                                      "sid": cfg["sid"], "pos": cfg["pos"], "where": t["where"], "how": t["how"],
                                      "note": t["note"], "offset": cfg["calibration"]["offset"],
                                      "per_frame": cfg["per_frame"], "verified": S.verify_note(t["key"], code)},
                                     ensure_ascii=False))
        say(L(f"[搜索] 开始计算预测目标（范围 {a.max_wait} 帧）…", f"[Search] Calculating predicted targets (range {a.max_wait} frames)…"))
        n = 0
        def report(w,m):
            say(L(f"[进度] 已搜索 {w}/{m} 帧", f"[Progress] Searched {w}/{m} frames"))
        if getattr(r,"segment_capture",False) and cfg.get("per_frame")=="recorded" and cfg["sched_len"]<=a.max_wait:
            targets=r.incremental(crit,a.max_wait,report)
        else:
            targets=r.targets(crit,a.max_wait,0,progress=report)
        matches = ability_targets(r.rom, targets, a.ability_id, a.limit)
        for w, press, p, ability in matches:
            n += 1
            say("ROW	" + json.dumps(dict(r.row(w, press, p, snap), ability_id=ability), ensure_ascii=False))
        if not n and auto_reseed:
            return 0
        if not n:
            say(L(f"[搜索] 在 {a.max_wait} 帧内没有满足条件的目标; 请扩大搜索范围或放宽条件", f"[Search] Within {a.max_wait} frames no targets meet the conditions; widen the search range or loosen the conditions"))
        else:
            say(L(f"[列表] 共 {n} 个目标。请在表格中选中一行，再点「刷选中目标」。", f"[List] {n} targets. Select a row in the table, then click “Hunt selected target”."))

        return n

    if reseeding and (a.target_wait is not None or not a.search_only or not code.startswith(("BPR","BPG","AXV","AXP")) or not 1<=a.max_wait<=5000000 or not a.target):
        say(L("[错误] 重启换种子需要选择支持的目标和有效的帧数。","[Error] Choose a supported target and valid frame range."))
        sys.exit(1)
    from static_reseed import repeat
    class Offline:
        def call(self, *args, **kw):
            return {}
    c = v = None
    try:
        if a.capture_current:
            post_battle = a.target == "castform" and code == "BPEE"
            close_menus = a.target not in ("castform", "sudowoodo") + S.TV_ROAMERS
            if post_battle:
                close_menus = lambda bridge: S.StaticRunner(a.rom, bridge).check_castform_scene()
            c = ms.capture_current(a.rom, code, slot=S.SLOT_READY,
                                   hint=L("请先打开游戏，再走到目标附近。",
                                          "Open the game first, then walk near the target."),
                                   close_menus=close_menus)
            r = S.StaticRunner(a.rom, c)
            previous_seed=r.cfg.get("boot_seed") if r.cfg else None
            r.segment_capture = not reseeding
            first = min(20000,a.max_wait) if r.segment_capture else a.max_wait
            r.refresh(a.prize, max(first, max(S.CAL_WAITS)), expect=a.target)
            if previous_seed is not None and reseeding:
                r.cfg["boot_seed"] = previous_seed
            if a.reset_seed or (not list_rows(r) and auto_reseed):
                repeat(r, a, boot_to_overworld, list_rows)
            c.chain(f"LOAD {S.SLOT_READY}", "QUIT")
            ms.record_ready_session(a.rom, code)
            if a.target in S.TV_ROAMERS:
                say(L("[列表] 已回到电视选色画面。选中预测表中的一行，再点「刷选中目标」。",
                      "[List] Back at the TV color menu. Select a prediction and click Hunt selected target."))
            elif a.target == "sudowoodo":
                say(L("[列表] 已回到喷壶的「使用」菜单。请选中一行，再点「刷选中目标」。",
                      "[List] Back at the Wailmer Pail action menu. Select a row and click Hunt selected target."))
            elif post_battle:
                say(L("[列表] 已回到战后对白。请勿操作游戏，选中预测目标后点击「刷选中目标」。",
                      "[List] Back at the post-battle dialogue. Leave the game alone, select a row and click Hunt selected target."))
            else:
                say(L("[列表] 已恢复到站在目标前的状态，Lua 已停止；可以继续手动操作或选目标执行。", "[List] Back in the state standing at the target; Lua has stopped. You can keep playing by hand or pick a target to run."))
            return
        # Both offline filtering and execution use the captured menu sequence.
        # Never silently substitute a different encounter or menu entry.
        check_interrupted_capture(code)
        saved = S.load_cfg(code)
        saved_target = saved.get("target")
        if a.target and saved_target != a.target:
            raise RuntimeError(L("目标已切换，请先点「读取当前位置」。", "Target changed. Read the current position first."))
        if (saved_target in ("prize", "hoenn_starter") and a.prize is not None
                and saved.get("prize_index") != a.prize):
            raise RuntimeError(L("御三家或兑换奖品已切换，请重新点击「读取当前位置」。",
                                 "Starter or prize changed. Read the current position again."))
        if a.target_wait is None:
            if not saved.get("calibration") or S.snapshot(a.rom, code).get("error"):
                raise RuntimeError(L("还没有读取过站在目标前的状态（或存档已更换），请先点「读取当前位置」。", "The state standing at the target has not been read yet (or the save changed); click “Read current position” first."))
            if not reseeding and a.max_wait > saved.get("sched_len", 10 ** 9) - 1 and saved.get("per_frame") != "1":
                a.max_wait = saved["sched_len"] - 1
                say(L(f"[搜索] 这里的种子序列只录制了 {a.max_wait} 帧；更大的范围请重新点「读取当前位置」。", f"[Search] The seed sequence here was recorded for only {a.max_wait} frames; click “Read current position” again for a larger range."))
            r = S.StaticRunner(a.rom, Offline())
            short = saved.get("per_frame")!="1" and a.max_wait >= saved.get("sched_len",0)
            if not a.reset_seed and not short and list_rows(r):
                return
            if not reseeding:
                return
            def verify_live(bridge):
                live = S.StaticRunner(a.rom,bridge)
                target, me = live.identify()
                if target["key"] != saved_target or list(me["map"])!=saved["map"] or [me["x"],me["y"]]!=saved["pos"] or tuple(live.trainer())!=(saved["tid"],saved["sid"]):
                    raise RuntimeError(L("站位已变化，请重新读取当前位置。","Position changed. Read the current position again."))
                return False
            c = ms.capture_current(a.rom, code, slot=S.SLOT_READY, close_menus=verify_live)
            r = S.StaticRunner(a.rom,c)
            if short:
                r.refresh(a.prize,max(a.max_wait,max(S.CAL_WAITS)),expect=a.target)
            if a.reset_seed or not short or not list_rows(r):
                repeat(r,a,boot_to_overworld,list_rows)
            c.chain(f"LOAD {S.SLOT_READY}","QUIT")
            ms.record_ready_session(a.rom,code)
            return
        reason = S.unavailable_reason(json.loads(a.target_snapshot or "null"), S.snapshot(a.rom, code))
        if not reason and a.ready_id and S.load_cfg(code).get("ready_id") != a.ready_id:
            reason = L("位置已刷新，请重新选择目标", "The position was refreshed; pick the target again")
        if reason:
            raise RuntimeError(reason)
        if a.target_row:
            verify_static_row(saved, code, a.target_wait, a.target_row)
        v, c = launch(a.rom)
        ms.record_ready_session(a.rom, code, v.proc.pid)
        c.on_progress = lambda i, n: say(L(f"[等待] 已推进 {i} / {n} 帧，请勿操作模拟器", f"[Waiting] Advanced {i} / {n} frames, do not touch the emulator"))
        r = S.StaticRunner(a.rom, c)
        rec = r.execute(a.target_wait, release_on_shiny=a.release_on_shiny,
                        pause_on_success=not a.no_pause, stop_bridge=v.stop_hunt_bridge)
        a.keep_open = True
        if rec:
            say(f"HUNTGAME {v.proc.pid} {v.main}")
            say(L(f"[完成] 日志: {r.log.path}", f"[Done] Log: {r.log.path}"))
        else:
            c.chain(f"LOAD {S.SLOT_READY}", "QUIT")
            say(L(f"[结束] 未命中; 已恢复到站在目标前的状态。日志: {r.log.path}", f"[End] Not hit; back in the state standing at the target. Log: {r.log.path}"))
            sys.exit(2)
    except (BridgeError, RuntimeError, OSError, ValueError) as e:
        say(L(f"[错误] {e}", f"[Error] {e}"))
        if c is not None and not isinstance(c, Offline):
            try:
                c.chain(f"LOAD {S.SLOT_READY}", "QUIT", timeout=10)
                a.keep_open = True
            except Exception:
                pass
            if a.capture_current or reseeding:
                # A failed capture may have overwritten slot 3, but the
                # calibration and checkpoint can still belong to the old target.
                with open(ms.SESSION, encoding="utf-8") as stream:
                    session = json.load(stream)
                if session.get("code") == code and session.get("phase") == "captured":
                    session["phase"] = "manual"
                    ms.save_session(session)
        sys.exit(1)
    finally:
        if v and not a.keep_open:
            v.kill()


def build_criteria(a):
    lo, hi = {}, {}

    def parse(items, flag):
        out = []
        for item in items:
            k, _, v = item.partition("=")
            if k not in STATS or not v.isdigit():
                sys.exit(f"{flag}: expected stat=N with stat in {STATS}, got {item}")
            out.append((k, int(v)))
        return out
    for k, v in parse(a.min_iv, "--min-iv"):
        lo[k] = max(lo.get(k, 0), v)
    for k, v in parse(a.max_iv, "--max-iv"):
        hi[k] = min(hi.get(k, 31), v)
    for k, v in parse(a.iv, "--iv"):
        lo[k], hi[k] = v, v
    return Criteria(shiny=a.shiny, nature=parse_nature(a.nature), gender=a.gender,
                    min_ivs=lo or None, max_ivs=hi or None, slots=a.slot, species=a.species)


def boot_to_overworld(c, max_rounds=25, sb2_ptr=None, static_save=None, sb2_addr=None):
    """Power-on -> Continue -> overworld without fixed timings: keep pressing
    START / A until the save's party appears in RAM, then B to skip the FRLG
    recap. Works for any intro length."""
    from emulator.memory_discovery import scan_party_structs
    from automation.sweet_scent import say
    c.inputs("_:200")
    import struct

    def player_on_map():
        # gMain.callback2 is CB2_Overworld only while walking around
        # (not on the title / Continue menu)
        from automation.tid_sid import GAMES as TG
        g = TG.get(c.read(0x080000AC, 4).decode("latin-1"))
        return bool(g) and int.from_bytes(c.read(g["cb2"], 4), "little") == g["cb2_overworld"]

    def ticking(addr):
        """Play time (h, m, s, frames at SaveBlock2+0x0E) only ticks in the
        game. At the 999:59 cap it stops for good: then look for the player
        on the map instead."""
        t0 = c.read(addr, 5)
        c.inputs("_:30")
        if c.read(addr, 5) != t0:
            return True
        h, mi, se = struct.unpack_from("<HBB", t0)
        return h >= 999 and mi >= 59 and se >= 59 and player_on_map()

    def in_game():
        if sb2_addr:
            # Ruby / Sapphire: SaveBlock2 at a fixed address; the play time
            # only ticks in the game (works with an empty party too)
            return ticking(sb2_addr + 0x0E)
        # FRLG copy the save (party included) into RAM already at the title
        # screen, so presence of data proves nothing. The play-time counter in
        # SaveBlock2 (+0x0E: h, m, s, frames) only ticks while actually playing.
        if static_save:
            from emulator.memory_discovery import static_save_blocks
            try:
                blocks = static_save_blocks(c, static_save)
            except RuntimeError:
                return False
            return ticking(int(blocks["sb2_addr"], 16) + 0x0E)
        if sb2_ptr:
            # pointer already verified for this ROM (config): the save blocks
            # are relocated at random on map loads, so use it directly
            sb2 = int.from_bytes(c.read(sb2_ptr, 4), "little")
            if 0x02000000 <= sb2 < 0x02040000:
                if ticking(sb2 + 0x0E):
                    return True
        hits = scan_party_structs(c)
        if not hits:
            return False
        words = struct.unpack("<8192I", c.dump(0x03000000, 0x8000, "iw_boot.bin"))
        pid0 = hits[0][1]["pid"]
        for a, m in hits[1:]:
            if m["pid"] != pid0:
                continue
            for off in (0x238, 0x38):
                ptrs = [0x03000000 + 4 * i for i, w in enumerate(words) if w == a - off]
                if ptrs:
                    sb2 = int.from_bytes(c.read(ptrs[0] + 4, 4), "little")
                    if not 0x02000000 <= sb2 < 0x02040000:
                        continue
                    return ticking(sb2 + 0x0E)
        return False
    for i in range(max_rounds):
        # START skips the intro / opens the title menu, A picks "Continue".
        # B is pressed only once we are in the game (B on the menu would go
        # back to the title): it skips the FRLG "previously" recap.
        c.inputs("START:3,_:150")
        if in_game():
            break
        c.inputs("A:3,_:300")
        if in_game():
            break
    else:
        raise RuntimeError(L("开机后没能进入游戏，请确认存档文件存在", "Could not get into the game after power-on; check that the save file exists"))
    c.inputs("B:3,_:150")
    say(L(f"[启动] 已读档进入游戏（第 {i + 1} 轮）", f"[Start] Loaded the save and entered the game (round {i + 1})"))
    return
    raise RuntimeError(L("开机后没能进入游戏（没有读到队伍数据），请确认存档文件存在", "Could not get into the game after power-on (no party data); check that the save file exists"))


def walk_to_grass(c, rom_path, cfg):
    """If the save was made off-grass, walk (normal D-pad input) to the nearest
    tall grass on the current map, using ROM map data."""
    from automation.navigator import MapData, find_map_groups, is_grass, Walker, walk_to_nearest_grass
    from automation.sweet_scent import say
    from rng.rom_data import RomData
    ptr = cfg.get("sb1_ptr") or cfg.get("sb1_addr")
    if not ptr:
        return  # discovery not done yet; prepare/calibrate will report problems
    rom = RomData(rom_path)
    frlg = rom.code[:3] in ("BPR", "BPG")
    m = MapData(rom.rom, find_map_groups(rom.rom), frlg=frlg)
    wk = Walker(c, m, int(ptr, 16), sb1_direct="sb1_addr" in cfg)
    x, y, g, n = wk.pos()
    _, _, cells = m.layout(g, n)
    if is_grass((x, y), cells):
        return
    from automation.navigator import tile_kind
    if tile_kind(m, g, n, x, y) == "water" and rom.water_table(g, n):
        return                       # saved while surfing: hunt on the water here
    say(L("[启动] 存档不在可遇敌的位置（草丛/洞窟/室内）, 按 ROM 地图数据自动走到最近的遇敌格…", "[Start] The save is not at an encounter spot (grass/cave/indoors); walking to the nearest encounter tile using the ROM map data…"))
    r = walk_to_nearest_grass(wk, log=say)
    if not r or not is_grass(r[:2], m.layout(r[2], r[3])[2]):
        raise RuntimeError(L("走不到可遇敌的位置, 请在草丛或洞窟里存档后再试", "Cannot walk to an encounter spot; save in grass or a cave and try again"))
    say(L("[启动] 已走到能遇敌的地方", "[Start] Reached a spot with wild encounters"))


def kill_stale_emulators():
    """Close leftover VBA-RR instances of THIS project's copy only (they would
    share the IPC files and steal commands). The user's own VBA install is
    never touched."""
    from automation.manual_session import process_path
    from emulator.launcher import close_for_relaunch, running_vba_pids
    from app_paths import canonical_path
    exe = canonical_path(VBA)
    try:
        pids = running_vba_pids()
    except OSError as exc:
        raise OSError(L("无法检查正在运行的 VBA，请关闭本工具的 VBA 后重试。",
                        "Could not check for a running VBA. Close this tool's VBA and retry.")) from exc
    for pid in pids:
        path = process_path(pid)
        if path and canonical_path(path) == exe:
            close_for_relaunch(pid, exe)


def launch(rom, sav=None):
    from emulator.launcher import VbaProcess
    from emulator.controller import IPC
    batt = os.path.join(ROOT, "emulator", "vba-rr", "battery")
    os.makedirs(batt, exist_ok=True)
    dst = os.path.join(batt, os.path.splitext(os.path.basename(rom))[0] + ".sav")
    sav = sav or os.path.splitext(rom)[0] + ".sav"
    kill_stale_emulators()
    if os.path.exists(sav):
        from automation.save_info import copy_for_emulator
        copy_for_emulator(sav, dst)   # always boot from the project's current save copy
    c = Controller(timeout=900)
    c.reset_ipc()
    v = VbaProcess(VBA, rom, ROOT).start()
    time.sleep(0.5)
    v.run_lua(os.path.join(ROOT, "emulator", "lua_bridge.lua"))
    open(os.path.join(IPC, "vba.pid"), "w").write(str(v.proc.pid))
    c.wait_ready()
    return v, c


def check_interrupted_capture(code):
    # The worker holds run.lock. A remaining "captured" session cannot
    # belong to an active capture and may mix a new slot with old calibration.
    from automation.manual_session import SESSION
    try:
        with open(SESSION, encoding="utf-8") as stream:
            state = json.load(stream)
    except FileNotFoundError:
        return  # Older validated snapshots have no transient session.
    except (OSError, ValueError):
        state = None
    if isinstance(state, dict) and state.get("code") == code and state.get("phase") == "manual":
        raise RuntimeError(L("手动定位后，请先在当前页面点击「读取当前位置」。",
                             "After manual setup, read the current position on this page first."))
    if (not isinstance(state, dict) or not state.get("code") or
            (state.get("code") == code and state.get("phase") != "ready")):
        raise RuntimeError(L("上次读取位置未完成，请重新打开游戏并点击「读取当前位置」。",
                             "Position capture was interrupted. Open the game and read the current position again."))


def verify_wild_position(a, cfg, code, save_hash):
    """Check a GUI retry before launching VBA or changing any state files."""
    if not (a.ready_id or a.target_snapshot):
        return
    cal = cfg.get("calibration") or {}
    method = "fish" if cal.get("method") == "fish" else "scent"
    if not cal or (a.method and method != a.method):
        raise RuntimeError(L("刷取方式或校准已变化，请重新读取当前位置。",
                             "Method or calibration changed. Read the current position again."))
    if cfg.get("save_hash") != save_hash:
        raise RuntimeError(L("存档已变化，请重新打开游戏并读取当前位置。",
                             "Save changed. Open the game and read the current position again."))
    check_interrupted_capture(code)
    from automation.target_status import snapshot
    current = snapshot(a.rom, code)
    if current.get("error") or not current.get("ready_id") or current["ready_id"] != a.ready_id:
        raise RuntimeError(L("就绪存档缺失或位置已变化，请重新读取当前位置。",
                             "Ready state missing or changed. Read the current position again."))


def main():
    if len(sys.argv)==3 and sys.argv[1]=='--egg-job':
        from egg_tasks import worker
        return worker(sys.argv[2])
    a = parse_args()
    game = GAMES[a.game]
    a.rom = a.rom or game["rom"]
    import hunt_flow
    hunt_flow.configure(a)
    # US build: only a verified dump of the selected game may be driven
    from rom_check import identify, problem, describe
    want = {"firered": "BPRE", "leafgreen": "BPGE", "ruby": "AXVE", "sapphire": "AXPE", "emerald": "BPEE"}[a.game]
    if not os.path.exists(a.rom):
        print(L("缺少内置游戏文件，请关闭工具后重新打开。",
                "Bundled game missing. Close and reopen the tool."), flush=True)
        sys.exit(1)
    _info = identify(a.rom)
    _why = problem(_info, want)
    if _why:
        print(L("[错误] ", "[Error] ") + _why + "\n" + describe(_info), flush=True)
        sys.exit(1)
    if a.tid is not None:
        return run_tidsid(a)
    crit = build_criteria(a)
    if a.starter:
        return run_starter(a, crit)
    if a.static:
        return run_static(a, crit)
    from automation.sweet_scent import SweetScentRunner, SLOT_OVERWORLD, SLOT_READY, say
    from emulator import memory_discovery as md
    from rng.rom_data import RomData

    from emulator.controller import acquire_run_lock
    if not acquire_run_lock():
        say(L("[错误] 已经有一个乱数任务在运行（可能是另一个窗口或命令行）。请等它结束或先点「停止」，再开始新的。", "[Error] An RNG task is already running (maybe another window or a command line). Wait for it to finish or click “Stop” before starting a new one."))
        sys.exit(2)
    if a.manual_open:
        from automation.manual_session import open_manual
        try:
            open_manual(a.rom, RomData(a.rom).code)
        except (OSError, RuntimeError, ValueError) as e:
            say(L(f"[错误] {e}", f"[Error] {e}"))
            sys.exit(1)
        if a.method == "fish":
            say(L('[手动定位] 已打开导入的存档。请在游戏中继续游戏，把钓竿登记到 SELECT，在大地图上面朝水面站好（不开菜单）。',
                  '[Manual setup] The imported save is open. In the game, continue, register the rod to SELECT and stand on the map facing the water (no menu open).'))
        else:
            say(L('[手动定位] 已打开导入的存档。请在游戏中继续游戏，走到能遇敌的地方，打开队伍菜单，光标停在甜甜香气上，不要按 A 使用。',
                  '[Manual setup] The imported save is open. In the game, continue, walk to where wild Pokémon appear, open the party menu and leave the cursor on Sweet Scent without pressing A.'))
        say(L('[手动定位] 然后回到助手点击“读取当前位置”。无需再次在游戏中保存。', '[Manual setup] Then come back and click “Read current position”. No need to save in the game again.'))
        return
    if a.capture_current:
        a.attach = True
        a.calibrate = True
    # A different save file than last time -> the old savestates belong to the
    # old save: drop them so the game is booted from the new save.
    from automation.save_info import file_hash
    sav = os.path.splitext(a.rom)[0] + ".sav"
    code0 = RomData(a.rom).code
    if a.reset_seed or a.auto_reseed:
        if not (a.capture_current or a.ready_id) or not a.search_only or not code0.startswith(("AXV","AXP","BPR","BPG")) or not 30<=a.max_wait<=5000000:
            sys.exit(L("换种子仅支持火红、叶绿、红宝石、蓝宝石，野生搜索范围为 30～5000000 帧。","Use FireRed, LeafGreen, Ruby or Sapphire with a wild range of 30–5000000 frames."))
        a.min_wait=30
    cfg0 = md.load_cfg(code0)
    fishing = (cfg0.get("calibration") or {}).get("method") == "fish"
    if code0 in ("AXVE", "AXPE") and not a.capture_current and not fishing and not (a.ready_id or a.target_snapshot):
        from automation.save_info import read_save
        if not os.path.exists(sav):
            sys.exit(L("请先在窗口选择对应版本的 .sav 存档（队伍需有甜甜香气）", "First choose a .sav save for this version in the window (someone in the party must know Sweet Scent)"))
        info = read_save(sav)
        if info["engine"] != "rse" or not info["sweet_scent"]:
            sys.exit(L("红蓝宝石需要有宝可梦队伍且学会甜甜香气的对应版本存档，请点「选择存档」", "Ruby/Sapphire need a save of that version with a party that knows Sweet Scent; click “Choose save”"))
    if a.target_snapshot:
        import json
        from automation.target_status import snapshot, unavailable_reason
        if a.calibrate or a.prepare or a.capture_current:
            say(L('[错误] 列表已经过期，请重新点「读取当前位置」后再选目标。', '[Error] The list is out of date; click “Read current position” again, then pick a target.'))
            sys.exit(1)
        reason = unavailable_reason(json.loads(a.target_snapshot), snapshot(a.rom, code0))
        if reason:
            say(L('[错误] ', '[Error] ')+reason)
            sys.exit(1)
    if a.ready_id and cfg0.get('ready_id') != a.ready_id:
        say(L('[错误] 位置已经变了，这张列表不能再用。请重新点「读取当前位置」后再选目标。', '[Error] The position has changed, so this list can no longer be used. Click “Read current position” again, then pick a target.'))
        sys.exit(1)
    save_hash = file_hash(sav) if os.path.exists(sav) else None
    try:
        verify_wild_position(a, cfg0, code0, save_hash)
    except RuntimeError as exc:
        say(L("[错误] ", "[Error] ") + str(exc))
        sys.exit(1)
    stem = os.path.splitext(os.path.basename(a.rom))[0]
    if save_hash and cfg0.get("save_hash") != save_hash and not a.attach:
        for slot in (1, 2, 10):
            f = os.path.join(ROOT, "emulator", "vba-rr", "save", f"{stem}{slot}.sgm")
            if os.path.exists(f):
                os.remove(f)
        if cfg0.get("save_hash"):
            say(L("[启动] 检测到存档已更换, 将重新读档", "[Start] The save has changed; loading it again"))
    v = None
    if a.capture_current:
        from automation.manual_session import capture_current
        from automation.fishing import on_overworld
        seen = {}

        def overworld(c_):
            # party menu open = Sweet Scent; on the map = fishing (rod on SELECT)
            seen["fish"] = on_overworld(c_, code0)
            if a.method == "fish" and not seen["fish"]:
                raise RuntimeError(L("现在选的是「钓鱼」，但游戏里打开着菜单。请按 B 退回大地图，面朝水面站好（钓竿登记到 SELECT），再点「读取当前位置」。",
                                     "“Fishing” is selected, but a menu is open in the game. Press B back to the map, face the water (rod registered to SELECT), then click “Read current position”."))
            if a.method == "scent" and seen["fish"]:
                raise RuntimeError(L("现在选的是「甜甜香气」，但游戏里没有打开队伍菜单。请打开队伍菜单，光标停在「甜甜香气」上（不按 A），再点「读取当前位置」。",
                                     "“Sweet Scent” is selected, but the party menu is not open in the game. Open the party menu with the cursor on Sweet Scent (do not press A), then click “Read current position”."))
            return seen["fish"]
        try:
            c = capture_current(a.rom, code0, close_menus=overworld)
        except (OSError, RuntimeError, ValueError) as e:
            say(L(f'[错误] {e}', f'[Error] {e}'))
            sys.exit(1)
        fishing = seen.get("fish", False)
        say(L('[当前位置] 已记录当前位置（', '[Position] Recorded the current position (') + (L('钓鱼', 'fishing') if fishing else L('甜甜香气菜单', 'Sweet Scent menu')) + L('）；将从这里重新校准，不读取旧就绪点。', '); calibrating again from here instead of using the old ready point.'))
    elif a.attach:
        c = Controller(timeout=900)
        c.wait_ready()
    else:
        try:
            v, c = launch(a.rom)
        except OSError as exc:
            say(L(f"[错误] {exc}", f"[Error] {exc}"))
            sys.exit(1)
        if a.ready_id:
            from automation.manual_session import record_ready_session
            record_ready_session(a.rom, code0, v.proc.pid)
    code = RomData(a.rom).code
    cfg = md.load_cfg(code)
    if fishing:
        from automation.fishing import FishingRunner as SweetScentRunner  # noqa: F811
    have_states = os.path.exists(os.path.join(ROOT, "emulator", "vba-rr", "save",
                                              os.path.splitext(os.path.basename(a.rom))[0] + "2.sgm"))
    try:
        if a.capture_current:
            r = SweetScentRunner(a.rom, c)
            r.checkpoint_every = max(0, a.checkpoint_every)
            r.discover()
            if fishing:
                from rng.fishing_model import ROD_NAMES
                rod = r.check_ready()
                r.cfg["fishing"] = {"rod": rod}
                g, n, x, y = r.location()
                say(L(f'[当前位置] 钓鱼：SELECT 上登记的是{ROD_NAMES[rod]}，使用钓鱼遭遇表', f'[Position] Fishing: the {ROD_NAMES[rod]} is registered to SELECT; using the fishing table'))
            else:
                if not any(m and 230 in m['moves'] and not m['is_egg'] for m in r.party()):
                    raise RuntimeError(L('当前队伍没有会甜甜香气的宝可梦。\n（要钓鱼的话：上方刷闪方式选「钓鱼」，在游戏里按 B 退回大地图，面朝水面，'
                                       '钓竿登记到 SELECT，再点「读取当前位置」。）', 'Nobody in the party knows Sweet Scent.\n(To fish: pick “Fishing” as the method above, press B back to the map in the game, face the water, register the rod to SELECT, then click “Read current position”.)'))
                g, n, x, y = r.location()
                kind, here = r.table_at(g, n, x, y)
                if not here:
                    raise RuntimeError(L('当前位置没有野生遭遇表（草丛 / 洞窟 / 室内 / 冲浪水面）。', 'There is no wild encounter table here (grass / cave / indoors / surfing water).'))
                say(L('[当前位置] ', '[Position] ') + (L('冲浪水面：使用水上遭遇表（5 个槽位）', 'Surfing water: using the surfing table (5 slots)') if kind == 'water' else L('陆地：使用陆地遭遇表', 'Land: using the land table')))
            r.cfg.pop('calibration', None)
            import uuid
            r.cfg['ready_id'] = uuid.uuid4().hex
            r.cfg['save_hash'] = save_hash
            md.save_cfg(code0, r.cfg)
            say(L(f'[当前位置] {r.rom.map_name(g, n)}；TID/SID {r.tid}/{r.sid}', f'[Position] {r.rom.map_name(g, n)}; TID/SID {r.tid}/{r.sid}'))
        elif not have_states:
            say(L("[启动] 没有就绪存档: 自动开机读档进入大地图并保存 slot 1", "[Start] No ready save: booting, loading the save into the overworld and saving slot 1"))
            if "rng" in cfg:
                c.call("SETRNG", cfg["rng"]["addr"])
            boot_to_overworld(c, static_save=sav if code in ("AXVE", "AXPE") else None)
            r = SweetScentRunner(a.rom, c)
            r.checkpoint_every = max(0, a.checkpoint_every)
            r.discover()                      # addresses first (needs the overworld)
            walk_to_grass(c, a.rom, r.cfg)    # then walk into grass if saved elsewhere
            c.call("SAVE", SLOT_OVERWORLD)
            if save_hash:
                r.cfg["save_hash"] = save_hash
                md.save_cfg(code, r.cfg)
        else:
            c.call("LOAD", SLOT_READY if not a.prepare else SLOT_OVERWORLD)
            r = SweetScentRunner(a.rom, c)
            r.checkpoint_every = max(0, a.checkpoint_every)
            r.discover()
        say(L(f"[信息] 游戏 {code}  TID {r.tid} SID {r.sid}  RNG@{r.cfg['rng']['addr']}  "
            f"队伍@{r.cfg['player_party']}  敌方@{r.cfg['enemy_party']}", f"[Info] Game {code}  TID {r.tid} SID {r.sid}  RNG@{r.cfg['rng']['addr']}  party@{r.cfg['player_party']}  enemy@{r.cfg['enemy_party']}"))
        if not a.capture_current and (not have_states or a.prepare):
            r.prepare()
        # calibrate when asked, when never done, or when the hunting map is not
        # the map the stored calibration was measured on
        c.call("LOAD", SLOT_READY)
        if not a.reset_seed:
            g_now, n_now, x_now, y_now = r.location()
            cal = r.cfg.get("calibration")
            from rng.lead import to_cfg as _lead_cfg
            lead_now = _lead_cfg(r.lead_at(r.table_at(g_now, n_now, x_now, y_now)[0], g_now, n_now))
            if a.calibrate or not cal:
                r.calibrate()
            elif list(cal.get("map", [])) != [g_now, n_now]:
                say(L(f"[校准] 当前地图 {r.rom.map_name(g_now, n_now)} 与上次校准的 "
                    f"{r.rom.map_name(*cal['map'])} 不同, 先在这里实测 8 次再刷", f"[Calibration] The current map {r.rom.map_name(g_now, n_now)} differs from the last calibration's {r.rom.map_name(*cal['map'])}; measuring 8 times here first"))
                r.calibrate()
            elif cal.get("lead") != lead_now:
                say(L("[校准] 首位特性或狩猎模式与上次校准时不同，先在这里重新实测再刷", "[Calibration] The lead ability or Safari mode changed since the last calibration; measuring again here first"))
                r.calibrate()
            if code in ("AXVE", "AXPE") or fishing:
                r.validate_rs_calibration()
        if a.search_only:
            def search(r):
                c.call("LOAD", SLOT_READY)
                g, n, *_ = r.location()
                slots = r.slots_here()
                import json
                from automation.target_status import snapshot
                from rng.unown import UNOWN, letter_of, letter_name, letter_choices
                target_snapshot = snapshot(a.rom, code)
                say('MAP\t' + json.dumps({'map':[g,n], 'name':r.rom.map_name(g,n),
                    'pos':list(r.location()[2:]), 'tid':r.tid, 'sid':r.sid,
                    'ready_id':r.cfg.get('ready_id'), 'snapshot':target_snapshot,
                    'method': 'fish' if fishing else 'scent', 'rod': r.cfg.get('fishing', {}).get('rod') if fishing else None,
                    'feebas_tile': (r.cfg.get('fishing', {}).get('hook119', {}).get('special')
                                     if fishing and r.feebas_call() else None),
                    'lead': r.lead().describe() if r.lead() else None,
                    'species':[{'id':sp,'name':r.rom.name(sp)} for sp in dict.fromkeys(t[0] for t in slots or [] if t)],
                    'letters':[{'letter':letter_name(l),'slots':ss} for l, ss in letter_choices(slots)]},ensure_ascii=False))
                probs = crit.problems(slots)
                if probs:
                    raise RuntimeError(L("目标条件无法满足: ", "The target conditions cannot be met: ") + "; ".join(probs))
                say(L(f"[搜索] 开始计算预测目标（范围 {a.max_wait} 帧）…", f"[Search] Calculating predicted targets (range {a.max_wait} frames)…"))
                import json
                from rng.pokemon import nature_short
                n_found = 0
                ready_seed, it = r.candidates(crit, a.min_wait, a.max_wait, 0, slots,
                                     progress=lambda w, m: say(L(f"[进度] 已搜索 {w}/{m} 帧", f"[Progress] Searched {w}/{m} frames")))
                eligible = ability_targets(r.rom, it, a.ability_id, 0)
                for w, press, p, ability in verified_targets(
                        r, eligible, crit, ready_seed, slots, fishing, a.limit, say):
                    n_found += 1
                    say(f"wait={w:6d} press={press:08X} {r._describe(p, slots)}")
                    if a.table:  # machine-readable row for the GUI
                        say("ROW\t" + json.dumps({
                            "wait": w, "press": f"{press:08X}", "pid": f"{p.pid:08X}",
                            "nature": nature_short(p.nature), "ivs": [p.ivs[k] for k in STATS],
                            "iv_options": iv_options(p), "iv_verified": getattr(p, "iv_verified", False), **ticket(p, crit, a),
                            "species": r.rom.name(p.species) if p.species is not None else "",
                            "species_id": p.species, "ability_id": ability, "level": p.level, "gender": p.gender,
                            "letter": letter_name(letter_of(p.pid)) if p.species == UNOWN else None,
                            "ready_id":r.cfg.get('ready_id'),
                            "snapshot":target_snapshot,
                            "shiny": p.shiny}, ensure_ascii=False))
                return n_found
            found = 0 if a.reset_seed else search(r)
            if not found and (a.reset_seed or a.auto_reseed):
                from wild_reseed import repeat_wild
                found = repeat_wild(r, a, fishing, boot_to_overworld, search)
            if not found:
                say(L(f"[搜索] 在 {a.max_wait} 帧内没有满足条件的目标; 请扩大搜索范围或放宽条件", f"[Search] Within {a.max_wait} frames no targets meet the conditions; widen the search range or loosen the conditions"))
            if a.capture_current or a.ready_id:
                from automation.manual_session import record_ready_session
                c.chain('LOAD 2', 'QUIT')
                record_ready_session(a.rom, code)
                a.keep_open = True
                if found:
                    say(L('[列表] 搜索完成，尚未执行目标。请在表格中选中一行，再点「刷选中目标」。', '[List] Search finished; nothing has run yet. Select a row in the table, then click “Hunt selected target”.'))
            return
        c.wild_handoff = True
        if a.target_wait is not None:
            # Revalidate the selected frame first. Only conditional rows enable retries.
            selected = SelectedCriteria(a.target_row) if a.target_row else Criteria()
            result = r.hunt(selected, a.target_wait, a.target_wait, 1, pause_on_success=not a.no_pause, release_on_shiny=a.release_on_shiny)
        else:
            result = r.hunt(crit, a.min_wait, a.max_wait, a.attempts, pause_on_success=not a.no_pause, release_on_shiny=a.release_on_shiny)
        if result:
            # The engine already saved slot 10. Never close a successful encounter
            # if VBA fails to acknowledge the final release of its Lua callbacks.
            a.keep_open = True
            if v is not None and not v.stop_hunt_bridge():
                say(L("[按键交还] 已命中并保存到槽 10。请在本次 Lua 窗口点「停止」，再回游戏继续。",
                      "[Input handoff] Saved in slot 10. Click Stop in this Lua window before resuming."))
            say(L(f"[完成] 日志: {r.log.path}", f"[Done] Log: {r.log.path}"))
        else:
            say(L(f"[结束] 未命中; 日志: {r.log.path}", f"[End] Not hit; log: {r.log.path}"))
            if a.capture_current:
                from automation.manual_session import release_manual
                release_manual(c)
                say(L('[手动定位] 已返回记录的甜甜香气菜单；请扩大搜索范围或放宽条件，再点读取当前位置。', '[Manual setup] Back at the recorded Sweet Scent menu; widen the search range or loosen the conditions, then click “Read current position” again.'))
            sys.exit(2)
    except (BridgeError, RuntimeError) as e:
        if isinstance(e, BridgeError) and L('重新启动', 'restarted') in str(e):
            r.log.write('bridge_restarted', detail=str(e))
            say(L('[错误] ', '[Error] ') + str(e))
        elif a.capture_current and isinstance(e, BridgeError):
            r.log.write('manual_bridge_error', detail=str(e))
            say(L('[错误] 未能完成当前位置的遭遇验证。请确认模拟器未暂停，站在可遇敌处，光标停在甜甜香气上且尚未使用'
                '（钓鱼：在大地图上面朝水面，钓竿登记在 SELECT）。', '[Error] Could not verify encounters at the current position. Check that the emulator is not paused, you are standing where wild Pokémon appear, and the cursor is on Sweet Scent without having used it (fishing: on the map facing the water, rod registered to SELECT).'))
        elif isinstance(e, BridgeError):
            r.log.write('bridge_error', detail=str(e))
            say(L('[错误] 没有遇到宝可梦，或者和模拟器的连接断了。请重新打开游戏并站好（甜甜香气：光标停在甜甜香气上，不按 A；钓鱼：面朝水面，钓竿登记到 SELECT），再点「读取当前位置」。详情已写入日志。',
                  '[Error] No Pokémon appeared, or the connection to the emulator broke. Open the game again and set up (Sweet Scent: cursor on Sweet Scent, do not press A; Fishing: facing the water, rod registered to SELECT), then click “Read current position”. Details are in the log.'))
        else:
            say(L(f"[错误] {e}", f"[Error] {e}"))
        try:
            if a.capture_current:
                from automation.manual_session import release_manual
                release_manual(c)
                say(L('[手动定位] 已恢复到本次记录的位置。请确认站在可遇敌处，光标选中甜甜香气且尚未使用'
                    '（钓鱼：面朝水面，钓竿登记在 SELECT），然后重试。', '[Manual setup] Back at the position recorded this time. Check that you stand where wild Pokémon appear and the cursor is on Sweet Scent without having used it (fishing: facing the water, rod registered to SELECT), then try again.'))
            else:
                c.call("QUIT", timeout=5)
        except BridgeError:
            pass
        sys.exit(1)
    finally:
        if v and not a.keep_open:
            v.kill()


if __name__ == "__main__":
    main()
