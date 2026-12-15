"""Find game addresses by observation instead of trusting addresses from the web.

* RNG state: a 32-bit IWRAM/EWRAM word that, frame after frame, moves forward
  along the Gen 3 LCRNG sequence.
* Party structures: checksum-valid 100-byte Pokemon structs in EWRAM.
Results are cached in config/addresses_<GAMECODE>.json together with the
evidence that validated them.
"""
import json
import os
import struct

from rng.emerald_rng import next_state
from rng.pk3 import find_mons

from app_paths import ROOT
from i18n import L  # noqa: E402
CFG_DIR = os.path.join(ROOT, "config")


def _words(buf):
    return struct.unpack("<%dI" % (len(buf) // 4), buf)


def _lc_steps(a, b, maxn):
    s = a
    for n in range(maxn + 1):
        if s == b:
            return n
        s = next_state(s)
    return None


def find_rng_address(c, rounds=4, region=(0x03000000, 0x8000), max_steps=40):
    base, size = region
    prev = _words(c.dump(base, size, "iwram0.bin"))
    candidates = None
    evidence = {}
    for r in range(rounds):
        c.frames(1)
        cur = _words(c.dump(base, size, "iwram%d.bin" % (r + 1)))
        hits = set()
        for i, (a, b) in enumerate(zip(prev, cur)):
            if a != b:
                n = _lc_steps(a, b, max_steps)
                if n:
                    hits.add(i)
                    evidence.setdefault(base + 4 * i, []).append(n)
        candidates = hits if candidates is None else candidates & hits
        prev = cur
    return [(base + 4 * i, evidence[base + 4 * i]) for i in sorted(candidates or [])]


def load_cfg(code):
    p = os.path.join(CFG_DIR, f"addresses_{code}.json")
    if os.path.exists(p):
        return json.load(open(p, encoding="utf-8"))
    return {}


def save_cfg(code, cfg):
    os.makedirs(CFG_DIR, exist_ok=True)
    p = os.path.join(CFG_DIR, f"addresses_{code}.json")
    json.dump(cfg, open(p, "w", encoding="utf-8"), indent=2, ensure_ascii=False)
    return p


def scan_party_structs(c, region=None):
    if region is None:
        # RS keeps the live parties in IWRAM; E/FRLG use EWRAM.
        return (scan_party_structs(c, (0x02000000, 0x40000)) +
                scan_party_structs(c, (0x03000000, 0x8000)))
    base, size = region
    buf = c.dump(base, size, "party_%08X.bin" % base)
    return find_mons(buf, base)


def save_block_address(c, cfg, number):
    direct = cfg.get("sb%d_addr" % number)
    if direct:
        return int(direct, 16)
    return int.from_bytes(c.read(int(cfg["sb%d_ptr" % number], 16), 4), "little")


def static_save_blocks(c, save_path):
    """Locate RS fixed save blocks by matching this save, never guessed addresses.

    Trainer identity excludes the ticking clock. Party matching uses encrypted
    boxed data (80 bytes), excluding battle stats that may change in memory.
    """
    from automation.save_info import _sections
    with open(save_path, "rb") as source:
        data = source.read()
    slots = [_sections(data, off) for off in (0, 0xE000)]
    slots = [(s, i) for s, i in slots if s and 0 in s and 1 in s]
    if not slots:
        raise RuntimeError(L("无有效存档区块", "No valid save block"))
    sections, _ = max(slots, key=lambda item: item[1])
    ram = c.dump(0x02000000, 0x40000, "rs_save_blocks.bin")

    def matches(pattern, memory=None):
        memory = ram if memory is None else memory
        found, start = [], 0
        while True:
            at = memory.find(pattern, start)
            if at < 0:
                return found
            if at % 4 == 0:
                found.append(at)
            start = at + 1

    # The continue-warp flag at +9 is cleared immediately after loading.
    sb2 = [p for p in matches(sections[0][:9])
           if ram[p+10:p+14] == sections[0][10:14]]
    count = struct.unpack_from("<I", sections[1], 0x234)[0]
    if len(sb2) != 1 or not 1 <= count <= 6:
        raise RuntimeError(L("无法唯一定位红蓝宝石存档，请先读档并确认队伍非空", "Cannot locate the Ruby/Sapphire save uniquely; load the save first and make sure the party is not empty"))
    party = matches(sections[1][0x238:0x238 + 80])
    party = [p for p in party if all(
        ram[p + 100*k:p + 100*k + 80] == sections[1][0x238 + 100*k:0x238 + 100*k + 80]
        for k in range(count))]
    copies = [p for p in party if p >= 0x238 and
              ram[p - 0x238 + 0x490:p - 0x238 + 0x4B0] == sections[1][0x490:0x4B0] and
              struct.unpack_from("<I", ram, p - 4)[0] == count]
    iw = c.dump(0x03000000, 0x8000, "rs_party_iwram.bin")
    live = [p for p in matches(sections[1][0x238:0x238+80], iw) if all(
        iw[p+100*k:p+100*k+80] == sections[1][0x238+100*k:0x238+100*k+80]
        for k in range(count))]
    if len(copies) != 1 or len(live) != 1:
        raise RuntimeError(L("红蓝宝石队伍/存档区块不唯一，请重新从原存档启动", "The Ruby/Sapphire party / save block is not unique; start again from the original save"))
    return {"sb1_addr": "%08X" % (0x02000000 + copies[0] - 0x238),
            "sb2_addr": "%08X" % (0x02000000 + sb2[0]),
            "player_party": "%08X" % (0x03000000 + live[0])}
