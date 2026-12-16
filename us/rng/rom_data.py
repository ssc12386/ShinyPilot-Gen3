"""Read-only lookups in a Gen 3 ROM image: base stats, wild encounter tables, names.

Nothing here hard-codes ROM offsets: every table is located by a pattern
search and sanity-checked, so a wrong guess fails loudly instead of silently.
"""
import struct

# Bulbasaur base stats: HP Atk Def Spe SpA SpD, type1 type2 (Grass/Poison), catch rate, exp
BULBASAUR = bytes([45, 49, 49, 45, 65, 65, 0x0C, 0x03, 45, 64])
BASE_STATS_SIZE = 28
# Japanese Gen 3 charset (0x01..0xA0) - verified at runtime by finding "フシギダネ".
_HIRA = ("あいうえおかきくけこさしすせそたちつてとなにぬねのはひふへほまみむめもやゆよらりるれろわをん"
         "ぁぃぅぇぉゃゅょがぎぐげござじずぜぞだぢづでどばびぶべぼぱぴぷぺぽっ")
_KATA = ("アイウエオカキクケコサシスセソタチツテトナニヌネノハヒフヘホマミムメモヤユヨラリルレロワヲン"
         "ァィゥェォャュョガギグゲゴザジズゼゾダヂヅデドバビブベボパピプペポッ")
_CHARMAP = {0: "　"}
for _i, _c in enumerate(_HIRA):
    _CHARMAP[1 + _i] = _c
for _i, _c in enumerate(_KATA):
    _CHARMAP[0x51 + _i] = _c
_CHARMAP.update({0xA1: "０", 0xAE: "ー", 0xB0: "…"})
for _i in range(10):
    _CHARMAP[0xA1 + _i] = str(_i)
_ENC = {v: k for k, v in _CHARMAP.items()}


def jp_encode(s):
    return bytes(_ENC[c] for c in s)


def jp_decode(b):
    out = []
    for x in b:
        if x == 0xFF:
            break
        out.append(_CHARMAP.get(x, "?"))
    return "".join(out)


# International (US) Gen 3 charset, the subset that appears in names.
_EN = {0x00: " ", 0xAB: "!", 0xAC: "?", 0xAD: ".", 0xAE: "-", 0xB0: "…", 0xB1: "“", 0xB2: "”",
       0xB3: "‘", 0xB4: "'", 0xB5: "♂", 0xB6: "♀", 0xB8: ",", 0xBA: "/", 0x1B: "é", 0xF0: ":"}
for _i in range(10):
    _EN[0xA1 + _i] = str(_i)
for _i in range(26):
    _EN[0xBB + _i] = chr(65 + _i)
    _EN[0xD5 + _i] = chr(97 + _i)
_EN_ENC = {v: k for k, v in _EN.items()}


def en_encode(s):
    return bytes(_EN_ENC[c] for c in s)


def en_decode(b):
    out = []
    skip = 0
    for x in b:
        if skip:
            skip -= 1
            continue
        if x == 0xFF:
            break
        if x == 0xFC:                 # control code + 2 bytes (the gap in RS map names)
            out.append(" ")
            skip = 2
            continue
        out.append(_EN.get(x, "?"))
    return "".join(out)


def _u32(rom, off):
    return struct.unpack_from("<I", rom, off)[0]


def _ptr(rom, off):
    p = struct.unpack_from("<I", rom, off)[0]
    if 0x08000000 <= p < 0x08000000 + len(rom):
        return p - 0x08000000
    return None


class RomData:
    def __init__(self, path):
        with open(path, "rb") as source:
            self.rom = source.read()
        self.code = self.rom[0xAC:0xB0].decode("ascii", "replace")
        self.version = self.rom[0xBC]
        self.us = self.code[3] == "E"          # international charset, 11-byte names
        self._dec = en_decode if self.us else jp_decode
        self._enc = en_encode if self.us else jp_encode
        self.base_stats = self._find_base_stats()
        self.names = self._find_names()
        self.wild_headers = self._find_wild_headers()

    # ---- base stats -------------------------------------------------
    def _find_base_stats(self):
        off = self.rom.find(BULBASAUR)
        if off < 0:
            raise RuntimeError("base stats table not found")
        base = off - BASE_STATS_SIZE
        # sanity: entry 0 is empty, Bulbasaur gender byte = 31 (12.5% female)
        assert self.rom[base:base + 6] == bytes(6), "base stats entry 0 not empty"
        assert self.rom[off + 16] == 31, "Bulbasaur gender ratio mismatch"
        return base

    def gender_ratio(self, species):
        return self.rom[self.base_stats + BASE_STATS_SIZE * species + 16]

    def ability(self, species, bit):
        """Ability id (base stats +22 / +23), like GetAbilityBySpecies: the
        second one when the bit is set (0 = none if the species has one)."""
        a = self.rom[self.base_stats + BASE_STATS_SIZE * species + 22: self.base_stats + BASE_STATS_SIZE * species + 24]
        return a[1] if bit else a[0]

    def types(self, species):
        """(type1, type2) from base stats +6 / +7 (any u16, like the game)."""
        off = self.base_stats + BASE_STATS_SIZE * species + 6
        if off + 2 > len(self.rom):
            return (0xFF, 0xFF)
        return self.rom[off], self.rom[off + 1]

    # ---- names ------------------------------------------------------
    def _find_names(self):
        if self.us:
            key = en_encode("BULBASAUR") + b"\xff"
            off = self.rom.find(key)
            while off >= 0:
                if en_decode(self.rom[off + 11:off + 22]) == "IVYSAUR":
                    return off - 11
                off = self.rom.find(key, off + 1)
            return None
        if self.code[3] != "J":
            return None
        key = jp_encode("フシギダネ")
        off = self.rom.find(key)
        while off >= 0:
            # JP name entries are 6 bytes (5 chars + terminator); entry 0 is "??????"-like
            if self.rom[off + 5] == 0xFF and jp_decode(self.rom[off + 6:off + 12]) == "フシギソウ":
                return off - 6
            off = self.rom.find(key, off + 1)
        return None

    def name(self, species):
        """Species name in the display language (English, or the ROM's Japanese;
        the US ROMs: English, or Chinese where the window knows it)."""
        from i18n import LANG
        if self.us:
            from .names_en import species_en
            if LANG != "en":
                from .names_zh import species_zh
                zh = species_zh(species)
                if zh:
                    return zh
            return species_en(species) or self.name_jp(species)
        if LANG == "en":
            from .names_en import species_en
            en = species_en(species)
            if en:
                return en
        return self.name_jp(species)

    def name_jp(self, species):
        """The ROM's own text (Japanese, or upper-case English on the US ROMs)."""
        if self.names is None:
            return f"#{species}"
        n = 11 if self.us else 6
        return self._dec(self.rom[self.names + n * species:self.names + n * species + n])

    # ---- wild encounters --------------------------------------------
    def _find_wild_headers(self):
        """gWildMonHeaders: {u8 group, u8 num, u16 pad, ptr land, ptr water, ptr rock, ptr fish}
        terminated by group=0xFF num=0xFF. Locate by scanning for a long run of valid entries."""
        rom = self.rom
        best = None
        for start in range(0, len(rom) - 20, 4):
            if rom[start + 2:start + 4] != b"\0\0" or rom[start] > 40:
                continue
            n, off = 0, start
            while off + 20 <= len(rom):
                g, m = rom[off], rom[off + 1]
                if g == 0xFF and m == 0xFF:
                    break
                if rom[off + 2:off + 4] != b"\0\0" or g > 40:
                    n = 0
                    break
                ptrs = [struct.unpack_from("<I", rom, off + 4 + 4 * k)[0] for k in range(4)]
                if not any(ptrs) or any(p and not (0x08000000 <= p < 0x09000000) for p in ptrs):
                    n = 0
                    break
                n += 1
                off += 20
            if n > 80:
                best = start
                break
        return best

    # ---- map names --------------------------------------------------
    def _map_name_table(self):
        """Locate the region-map-section name table, verified by anchor names.
        FRLG: u32 pointers indexed by (mapsec - 0x58), entries 0x58..0x5A are
        Pallet / Viridian / Pewter. RSE: 8-byte entries {x,y,w,h,ptr}
        indexed by mapsec, entry 0 is Littleroot."""
        if hasattr(self, "_mnt"):
            return self._mnt
        rom = self.rom
        self._mnt = None

        dec, enc = self._dec, self._enc

        def name_at(p):
            q = p - 0x08000000
            return dec(rom[q:q + 24]) if 0 <= q < len(rom) else None
        towns = ("PALLET TOWN", "VIRIDIAN CITY", "PEWTER CITY") if self.us else ("マサラタウン", "トキワシティ", "ニビシティ")
        try:
            anchors = [enc(s) for s in towns]
        except KeyError:
            return None
        o = rom.find(anchors[0] + b"\xff")
        while o >= 0 and self._mnt is None:
            ptr = struct.pack("<I", 0x08000000 + o)
            a = rom.find(ptr)
            while a >= 0:
                if name_at(_u32(rom, a + 4)) == towns[1] and name_at(_u32(rom, a + 8)) == towns[2]:
                    self._mnt = ("frlg", a, 0x58)
                    break
                a = rom.find(ptr, a + 1)
            o = rom.find(anchors[0] + b"\xff", o + 1)
        if self._mnt is None:
            import re
            # US Ruby / Sapphire write "LITTLEROOT{FC 00 00}TOWN" (a control code for the gap)
            first = (re.compile(re.escape(en_encode("LITTLEROOT")) + b"(?:\x00|\xfc..)" + re.escape(en_encode("TOWN"))
                                + b"\xff", re.S) if self.us else re.compile(re.escape(jp_encode("ミシロタウン") + b"\xff")))
            hits = [m.start() for m in first.finditer(rom)]
            for o in hits:
                ptr = struct.pack("<I", 0x08000000 + o)
                a = rom.find(ptr)
                while a >= 0:
                    if a >= 4 and rom[a - 4] < 40:   # x,y,w,h before the pointer
                        self._mnt = ("rse", a - 4, 0)
                        break
                    a = rom.find(ptr, a + 1)
                if self._mnt:
                    break
            o = -1
            while o >= 0 and self._mnt is None:
                ptr = struct.pack("<I", 0x08000000 + o)
                a = rom.find(ptr)
                while a >= 0:
                    if a >= 4 and rom[a - 4] < 40:   # x,y,w,h before the pointer
                        self._mnt = ("rse", a - 4, 0)
                        break
                    a = rom.find(ptr, a + 1)
                o = rom.find(enc("LITTLEROOT TOWN" if self.us else "ミシロタウン") + b"\xff", o + 1)
        return self._mnt

    def map_name(self, group, num):
        """Japanese display name of a map (e.g. '2ばん どうろ'), or 'g-n'."""
        try:
            from automation.navigator import find_map_groups
            if not hasattr(self, "_groups"):
                self._groups = find_map_groups(self.rom)
            gp = _u32(self.rom, self._groups + 4 * group) - 0x08000000
            hdr = _u32(self.rom, gp + 4 * num) - 0x08000000
            mapsec = self.rom[hdr + 0x14]
            t = self._map_name_table()
            if t is None:
                raise ValueError
            kind, base, first = t
            from i18n import LANG
            if LANG == "en" or self.us:
                from .names_en import mapsec_en
                en = mapsec_en(kind, mapsec)
                if en:
                    return en
            if kind == "frlg":
                p = _u32(self.rom, base + 4 * (mapsec - first))
            else:
                p = _u32(self.rom, base + 8 * mapsec + 4)
            q = p - 0x08000000
            return self._dec(self.rom[q:q + 24]).replace("　", "")
        except Exception:
            return f"{group}-{num}"

    def land_table(self, group, num):
        """Return [(species, min, max, gender_ratio)] * 12, or None."""
        return self._wild_table(group, num, 4, 12)

    def water_table(self, group, num):
        """Surfing table: [(species, min, max, gender_ratio)] * 5, or None
        (wild header +8 = waterMonsInfo)."""
        return self._wild_table(group, num, 8, 5)

    def fishing_table(self, group, num):
        """Fishing table: [(species, min, max, gender_ratio)] * 10, or None
        (wild header +16 = fishingMonsInfo). Slots 0-1 Old Rod, 2-4 Good Rod,
        5-9 Super Rod."""
        return self._wild_table(group, num, 16, 10)

    def wild_species_raw(self, group, num, field, count):
        """Species of `count` consecutive 4-byte entries of a wild table, even
        past its end (Static on water scans 12 entries of the 5-entry table)."""
        if self.wild_headers is None:
            return None
        off = self.wild_headers
        while self.rom[off] != 0xFF:
            if self.rom[off] == group and self.rom[off + 1] == num:
                info = _ptr(self.rom, off + field)
                if info is None:
                    return None
                mons = _ptr(self.rom, info + 4)
                return [struct.unpack_from("<H", self.rom, mons + 4 * i + 2)[0] for i in range(count)]
            off += 20
        return None

    def _wild_table(self, group, num, field, count):
        if self.wild_headers is None:
            return None
        off = self.wild_headers
        while True:
            g, m = self.rom[off], self.rom[off + 1]
            if g == 0xFF:
                return None
            if g == group and m == num:
                info = _ptr(self.rom, off + field)
                if info is None:
                    return None
                mons = _ptr(self.rom, info + 4)
                out = []
                for i in range(count):
                    lo, hi, sp = struct.unpack_from("<BBH", self.rom, mons + 4 * i)
                    out.append((sp, lo, hi, self.gender_ratio(sp)))
                return out
            off += 20
