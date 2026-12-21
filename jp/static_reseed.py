"""Repeat bounded searches after a real in-game reset. Never write RNG or Pokémon data."""
import time
from i18n import L
from rng.emerald_rng import advance, distance, next_state
from automation import static_hunt as S

class Boot:
    def __init__(self,c):
        self.c=c
        self.trace=[]
    def __getattr__(self,key):
        return getattr(self.c,key)
    def inputs(self,spec):
        result=self.c.inputs(spec,trace=True)
        self.trace.extend(result['trace'])
        return result

def restart(r,attempt,boot):
    c=r.c
    raw=c.call("RESTARTGAME")["trace"]
    tr=[int(x,16) for x in raw.split(",") if x]
    if 0 not in tr[:12]:
        raise RuntimeError(L("游戏未响应软重启，请确认可以正常操作。","Game did not reset. Check manual controls."))
    fr=r.code.startswith(("BPR","BPG"))
    observer=Boot(c)
    if fr:
        observer.inputs("_:%d"%(1+(attempt*37)%137))
    boot(observer,sb2_ptr=r.ram.get("sb2_ptr"),sb2_addr=r.ram.get("sb2"))
    c.inputs("B:2,_:180,B:2,_:60")
    if fr:
        full=tr+observer.trace
        candidates=[advance(y,-2) for x,y in zip(full,full[1:]) if y!=x and next_state(x)!=y and distance(x,y)>400 and advance(y,-2)<=65535]
    else:
        candidates=[y for x,y,z in zip(tr,tr[1:],tr[2:]) if x==advance(0,4) and y<=65535 and next_state(y)==z]
    if not candidates:
        raise RuntimeError(L("未识别到新的开局种子，已停止。","Could not verify the new startup seed. Stopped."))
    return candidates[-1]

def player(r):
    obj=next((o for o in r.objects() if o["local"]==255),None)
    if not obj:raise RuntimeError(L("重启后未找到主角。","Player missing after restart."))
    return obj

def face(r, direction):
    if player(r)["facing"]!=direction:
        r.c.inputs(S.DIR_KEY[direction]+":1,_:25")

def puzzle(r):
    c=r.c
    face(r,2)
    route=((11,13,1),(15,9,2),(19,13,1),(13,11,3),(17,11,4),(15,13,1),(12,14,3),(18,14,4),(15,14,1),(15,11,2))
    for index,(tx,ty,facing) in enumerate(route):
        p=player(r)
        dx,dy=S.DIRS[p["facing"]]
        if not any(o["local"]==1 and o["map"]==(2,56) and (o["x"],o["y"])==(p["x"]+dx,p["y"]+dy) for o in r.objects()):
            raise RuntimeError(L("三角形位置不符，请在初始三角形正下方存档。","Save one tile below the untouched triangle."))
        c.inputs("A:1,_:100")
        for diff,d in ((tx-p["x"],4 if tx>p["x"] else 3),(ty-p["y"],1 if ty>p["y"] else 2)):
            if diff:
                face(r,d)
                c.inputs(S.DIR_KEY[d]+":%d,_:15"%(16*abs(diff)))
        face(r,facing)
        p=player(r)
        if (p["x"],p["y"],p["facing"])!=(tx,ty,facing):
            raise RuntimeError(L("自动解谜偏离路线，请下车后存档。","Puzzle route changed. Save while on foot."))

def position(r, original, direction):
    p=player(r)
    # The player object can retain Littleroot's map even after saving on Route 101.
    # Use the same live location as identify(), while still checking the save and target.
    if tuple(r.trainer()) != (original["tid"], original["sid"]):
        raise RuntimeError(L("重启后训练家 ID 与读取时不同。请确认使用的是同一份游戏存档。",
                             "The trainer IDs changed after restart. Check that you loaded the same save."))
    if r.current_map() != tuple(original["map"]):
        raise RuntimeError(L("重启后回到了其他地图。请在目标旁用游戏菜单保存，再读取当前位置。",
                             "The game loaded a different map. Save in game by the target and read the position again."))
    if original["target"]=="deoxys" and (p["x"],p["y"])==(15,13) and any(o["local"]==1 and (o["x"],o["y"])==(15,12) for o in r.objects()):
        puzzle(r)
    else:
        if [p["x"],p["y"]]!=list(original["pos"]):
            raise RuntimeError(L("游戏存档与站位不同。请在目标前游戏内保存，再读取当前位置。","Saved position differs. Save in game at the target, then read again."))
        face(r,direction)
    target,me=r.identify()
    if tuple(me["map"]) != tuple(original["map"]) or target["key"]!=original["target"] or (target["key"]=="deoxys" and not any(o["local"]==1 and (o["x"],o["y"])==(15,10) for o in r.objects())):
        raise RuntimeError(L("重启后目标不一致，已停止。","Target changed after restart. Stopped."))

def repeat(r,a,boot,search):
    c=r.c
    old=r.cfg.copy()
    c.call("LOAD",S.SLOT_READY)
    direction=player(r)["facing"]
    seen_check={old["check_seed"]}
    round_no=0
    for seed in new_seeds(r,boot,S.SLOT_READY,old):
        position(r,old,direction)
        c.call("SAVE",S.SLOT_READY)
        r.refresh(a.prize,max(a.max_wait,max(S.CAL_WAITS)),expect=old["target"])
        if any(r.cfg[k]!=old[k] for k in ("target","species","tid","sid","level","prize_index")):
            raise RuntimeError(L("读档后目标或训练家变化，已停止。","Target or trainer changed. Stopped."))
        r.cfg["boot_seed"]=seed
        S.save_cfg(r.code,r.cfg)
        if r.cfg["check_seed"] in seen_check:
            S.say(L("[重启] 检查点重复，跳过本轮。","[Reset] Duplicate checkpoint. Skipping."))
            continue
        seen_check.add(r.cfg["check_seed"])
        round_no+=1
        S.say(L(f"[搜索] 第 {round_no} 轮 · 新开局种子 {seed:04X} · 0～{a.max_wait} 帧",f"[Search] Round {round_no} · new startup seed {seed:04X} · frames 0–{a.max_wait}"))
        if search(r) or not a.auto_reseed:
            return
        S.say(L("本轮没有符合条件的目标，继续换种子。", "No match. Trying another seed."))

def new_seeds(r,boot,slot,old):
    c=r.c
    seen=set()
    if "boot_seed" in old:seen.add(old["boot_seed"])
    attempt=0
    duplicates=0
    while True:
        attempt+=1
        S.say(L(f"[重启] 正在重启游戏（第 {attempt} 次）。",f"[Reset] Restarting the game (attempt {attempt})."))
        c.call("LOAD",slot)
        seed=restart(r,attempt,boot)
        if seed in seen:
            duplicates+=1
            if r.code.startswith(("AXV","AXP")):
                if duplicates>3:
                    raise RuntimeError(L("多次重启后种子未变化，请检查模拟器实时时钟。","Repeated seed. Check the emulator real-time clock."))
                wait=62-time.localtime().tm_sec
                S.say(L(f"[等待] 开局种子重复，等待时钟进入下一分钟（约 {wait} 秒）。",f"[Waiting] Same startup seed. Waiting {wait}s for the next minute."))
                time.sleep(wait)
            elif duplicates>15:
                raise RuntimeError(L("重启后种子连续重复，已停止。","Repeated startup seeds. Stopped."))
            continue
        seen.add(seed)
        duplicates=0
        yield seed
