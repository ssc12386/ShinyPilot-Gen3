"""Gen 3 Pokemon structure (100-byte party / 80-byte box) decoding. Read-only."""
import struct

# Substructure order for PID % 24: G=growth A=attacks E=EVs M=misc
ORDERS = ["GAEM", "GAME", "GEAM", "GEMA", "GMAE", "GMEA",
          "AGEM", "AGME", "AEGM", "AEMG", "AMGE", "AMEG",
          "EGAM", "EGMA", "EAGM", "EAMG", "EMGA", "EMAG",
          "MGAE", "MGEA", "MAGE", "MAEG", "MEGA", "MEAG"]


def decode(raw: bytes):
    """Decode a 80/100 byte Gen3 mon. Returns dict or None if checksum invalid/empty."""
    if len(raw) < 80:
        return None
    pid, otid = struct.unpack_from("<II", raw, 0)
    if pid == 0 and otid == 0:
        return None
    checksum = struct.unpack_from("<H", raw, 0x1C)[0]
    key = pid ^ otid
    data = bytearray()
    for i in range(12):
        w = struct.unpack_from("<I", raw, 0x20 + 4 * i)[0] ^ key
        data += struct.pack("<I", w)
    if sum(struct.unpack("<24H", bytes(data))) & 0xFFFF != checksum:
        return None
    order = ORDERS[pid % 24]
    sub = {order[i]: bytes(data[12 * i:12 * i + 12]) for i in range(4)}
    species, item = struct.unpack_from("<HH", sub["G"], 0)
    if species == 0 or species > 440:
        return None
    exp = struct.unpack_from("<I", sub["G"], 4)[0]
    moves = list(struct.unpack_from("<4H", sub["A"], 0))
    ivword = struct.unpack_from("<I", sub["M"], 4)[0]
    ivs = [(ivword >> (5 * i)) & 31 for i in range(6)]  # HP Atk Def Spe SpA SpD
    out = {
        "pid": pid, "otid": otid, "tid": otid & 0xFFFF, "sid": otid >> 16,
        "species": species, "item": item, "exp": exp, "moves": moves,
        "ivs": {"hp": ivs[0], "atk": ivs[1], "def": ivs[2],
                "spe": ivs[3], "spa": ivs[4], "spd": ivs[5]},
        "is_egg": bool((ivword >> 30) & 1),
        "ability_bit": (ivword >> 31) & 1,
        "nature": pid % 25,
    }
    if len(raw) >= 100:
        out["level"] = raw[0x54]
    return out


def find_mons(buf: bytes, base: int = 0, step: int = 4):
    """Scan a memory dump for checksum-valid 100-byte mon structs."""
    hits = []
    for off in range(0, len(buf) - 100, step):
        m = decode(buf[off:off + 100])
        if m and 1 <= m.get("level", 0) <= 100:
            hits.append((base + off, m))
    return hits
