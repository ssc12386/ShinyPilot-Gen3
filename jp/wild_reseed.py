"""Reopen the wild encounter setup after a real soft reset."""
import uuid
from i18n import L
from static_reseed import face,new_seeds
from automation import static_hunt as S
from automation.sweet_scent import SLOT_READY,say
from emulator import memory_discovery as md

def party_signature(r):
    return tuple((m["pid"],m["species"],tuple(m["moves"]),m["is_egg"]) if m else None for m in r.party())

def repeat_wild(r,a,fishing,boot,search):
    c=r.c
    code=r.rom.code
    c.call("LOAD",SLOT_READY)
    original=(r.location(),r.trainer(),party_signature(r))
    checks={c.seed()}
    if fishing:
        rod,spot,direction=r.check_ready(),r.spot(),r.player()["facing"]
    adapter=S.StaticRunner(a.rom,c)
    for seed in new_seeds(adapter,boot,SLOT_READY,r.cfg):
        r.discover()
        if (r.location(),r.trainer(),party_signature(r))!=original:
            raise RuntimeError(L("读档后站位、训练家或队伍不同。请在刷取地点用游戏内菜单保存后再试。","Position, trainer or party changed. Save in game at the hunting spot first."))
        if fishing:
            face(adapter,direction)
            if r.check_ready()!=rod or r.spot()!=spot:
                raise RuntimeError(L("钓竿或钓点不同，请登记钓竿后在水边保存。","Rod or fishing spot changed. Register your rod and save by the water."))
            r.cfg["fishing"]={"rod":rod}
        c.call("SAVE",SLOT_READY)
        if not fishing:
            r.prepare(from_slot=SLOT_READY)
        c.call("LOAD",SLOT_READY)
        check=c.seed()
        if check in checks:
            say(L("就绪种子重复，跳过本轮。","Duplicate ready seed. Skipping."))
            continue
        checks.add(check)
        r.cfg.pop("calibration",None)
        r.cfg.update(ready_id=uuid.uuid4().hex,boot_seed=seed)
        md.save_cfg(code,r.cfg)
        say(L(f"[搜索] 新开局种子 {seed:04X} · 搜索上限 {a.max_wait} 帧",f"[Search] New startup seed {seed:04X} · up to {a.max_wait} frames"))
        r.calibrate()
        if fishing or code.startswith(("AXV","AXP")):
            r.validate_rs_calibration()
        if search(r):
            return
        say(L("本轮没有符合条件的目标，继续换种子。","No match. Trying another seed."))
