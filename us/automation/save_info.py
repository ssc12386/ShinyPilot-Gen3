"""Read-only info from a Gen 3 .sav file: trainer, location, party, and which
grass map a Sweet Scent hunt will use (the save's own map, or the nearest map
with tall grass that the auto-walker would go to)."""
import hashlib
import struct

from rng.pk3 import decode
from i18n import L  # noqa: E402

SWEET_SCENT = 230


def _sections(data, slot_off):
    secs, idx = {}, None
    for i in range(14):
        off = slot_off + i * 0x1000
        if off + 0x1000 > len(data):
            return None, None
        sid, _chk, sig, sidx = struct.unpack_from("<HHII", data, off + 0xFF4)
        if sig != 0x08012025:
            return None, None
        secs[sid] = data[off:off + 0x1000]
        idx = sidx
    return secs, idx


def copy_for_emulator(src, dst):
    """Copy a save for VBA-RR. A 16-byte RTC block that mGBA and others append
    after the 128 KB / 64 KB flash image is dropped: VBA-RR only accepts the
    exact flash size and would otherwise start with no save at all."""
    with open(src, "rb") as f:
        data = f.read()
    if len(data) in (0x20000 + 16, 0x10000 + 16):
        data = data[:-16]
    from pathlib import Path
    from uuid import uuid4
    target = Path(dst)
    # A user may have saved in-game and closed VBA before exporting.
    # Keep that progress before another launch replaces the battery.
    if target.parent.name == "battery" and target.is_file():
        old = target.read_bytes()
        if old and old != data:
            backup = target.parent.parent / "battery-backups"
            backup.mkdir(exist_ok=True)
            with (backup / (target.stem + "_" + uuid4().hex + ".sav")).open("xb") as f:
                f.write(old)
    tmp = target.with_name(target.name + "." + uuid4().hex + ".tmp")
    try:
        with tmp.open("xb") as f:
            f.write(data)
        tmp.replace(target)
    finally:
        tmp.unlink(missing_ok=True)


def file_hash(path):
    with open(path, "rb") as source:
        return hashlib.md5(source.read()).hexdigest()


def read_save(path):
    with open(path, "rb") as source:
        data = source.read()
    best = None
    for so in (0, 0xE000):
        s, i = _sections(data, so)
        if s and (best is None or i > best[1]):
            best = (s, i)
    if not best:
        raise ValueError(L("不是有效的第三世代存档", "Not a valid Gen 3 save"))
    s = best[0]
    tid, sid = struct.unpack_from("<HH", s[0], 0x0A)
    hours, minutes = struct.unpack_from("<HB", s[0], 0x0E)
    t = s[1]
    x, y, g, n = struct.unpack_from("<hhbb", t, 0)
    # Continue-warp saves load on this destination, not the old saved map.
    if s[0][9] & 1:
        wg, wn, wid, _pad, wx, wy = struct.unpack_from("<bbbbhh", t, 0x0C)
        if wid == -1 and wg >= 0 and wn >= 0 and wx >= 0 and wy >= 0:
            g, n, x, y = wg, wn, wx, wy
    party, engine = [], None
    for off, eng in ((0x234, "rse"), (0x34, "frlg")):
        cnt = struct.unpack_from("<I", t, off)[0]
        if 1 <= cnt <= 6:
            mons = [decode(t[off + 4 + 100 * k:off + 104 + 100 * k]) for k in range(cnt)]
            if all(mons):
                party, engine = mons, eng
                break
    if engine is None:
        # Empty party (e.g. before choosing a starter): FRLG keep gameCode = 1
        # here (observed in FireRed / LeafGreen saves; Emerald has its key
        # here, Ruby / Sapphire nothing).
        engine = "frlg" if struct.unpack_from("<I", s[0], 0xAC)[0] == 1 else "rse"
    return {"tid": tid, "sid": sid, "play": f"{hours}:{minutes:02d}", "map": (g, n), "pos": (x, y),
            "rs_mirage_high": struct.unpack_from('<H', s[2], (0x1340 + 2 * 0x24) % 0xF80)[0],
            "engine": engine, "party": party,
            "sweet_scent": any(m and SWEET_SCENT in m["moves"] and not m["is_egg"] for m in party)}


def hunt_map(rom, info):
    """(group, num, how) where the hunt will happen for this save, or None."""
    from automation.navigator import MapData, find_map_groups, plan_maps, has_grass
    frlg = rom.code[:3] in ("BPR", "BPG")
    m = MapData(rom.rom, find_map_groups(rom.rom), frlg=frlg)
    g, n = info["map"]
    if rom.code in ("AXVE", "AXPE") and (g, n) == (0, 45) and any(
            (mon['pid'] & 0xFFFF) == info.get('rs_mirage_high') for mon in info['party'] if mon):
        m.set_layout_id(g, n, 46)
    if info.get("pos"):
        from automation.navigator import tile_kind
        try:
            if tile_kind(m, g, n, *info["pos"]) == "water" and rom.water_table(g, n):
                return g, n, L("当前位置（冲浪水面）", "current position (Surf water)")
        except Exception:
            pass
    if has_grass(m, g, n):
        return g, n, L("当前地图", "current map")
    hops = plan_maps(m, (g, n))
    if not hops:
        return None
    dg, dn = hops[-1][2]
    return dg, dn, L(f"自动走过去（{len(hops)} 段路）", f"walk there automatically ({len(hops)} legs)")
