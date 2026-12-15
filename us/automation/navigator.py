"""Walk the player to the nearest tall grass using ROM map data (read-only).

Map layout / collision / metatile behaviour come from the ROM; the player's
position comes from SaveBlock1 in RAM. Movement is plain D-pad input, one tile
at a time, verified by re-reading the position. Supports Gen 3 FRLG and RSE
layouts (primary tileset size 640 for FRLG, 512 for RSE).
"""
import struct
from collections import deque
from i18n import L  # noqa: E402

MB_TALL_GRASS = 0x02
# Tiles where Sweet Scent finds land Pokemon ("GRASS" for historical reasons).
# RSE (pret metatile_behavior.c, TILE_FLAG_HAS_ENCOUNTERS and not surfable):
# tall grass 0x02, long grass 0x03, 0x05, deep sand 0x06, cave floor 0x08,
# indoor encounter 0x0B, ash grass 0x24, footprints sand 0x25.
# FRLG instead uses each metatile's encounter-type attribute (see layout()).
GRASS = {MB_TALL_GRASS}
GRASS_RSE = {0x02, 0x03, 0x05, 0x06, 0x08, 0x0B, 0x24, 0x25}
# pond / deep / waterfall / ocean / no-surfacing water (0x16 puddle, 0x17 shallow are walkable)
SURF_WATER = {0x10, 0x11, 0x12, 0x13, 0x14, 0x15, 0x19, 0x1A, 0x1B}
# one-way ledges: walking onto one in its direction jumps two tiles
LEDGE = {"RIGHT": 0x38, "LEFT": 0x39, "UP": 0x3A, "DOWN": 0x3B}
DIRS = {"UP": (0, -1), "DOWN": (0, 1), "LEFT": (-1, 0), "RIGHT": (1, 0)}


class MapData:
    def __init__(self, rom, groups_table, frlg=True):
        self.rom = rom
        self.G = groups_table
        self.frlg = frlg
        self.layout_overrides = {}
        GRASS.clear()
        GRASS.update({MB_TALL_GRASS} if frlg else GRASS_RSE)

    def P(self, o):
        return struct.unpack_from("<I", self.rom, o)[0]

    def header(self, g, n):
        return self.P(self.P(self.G + 4 * g) - 0x08000000 + 4 * n) - 0x08000000

    def layout(self, g, n):
        h = self.header(g, n)
        lay = self.layout_overrides.get((g, n), self.P(h) - 0x08000000)
        w, hh, _border, grid, prim, sec = struct.unpack_from("<iiIIII", self.rom, lay)
        blocks = struct.unpack_from("<%dH" % (w * hh), self.rom, grid - 0x08000000)
        attrs_p = self._attrs(prim)
        attrs_s = self._attrs(sec)
        nprim = 640 if self.frlg else 512
        cells = {}
        for y in range(hh):
            for x in range(w):
                b = blocks[y * w + x]
                mid, coll = b & 0x3FF, (b >> 10) & 3
                at = attrs_p if mid < nprim else attrs_s
                idx = mid if mid < nprim else mid - nprim
                beh = at(idx)
                if self.frlg and self._enc(attrs_p if mid < nprim else attrs_s, idx) == 1 \
                        and beh not in SURF_WATER and beh not in LEDGE.values():
                    # FRLG decides wild encounters by the tile's encounter-type
                    # attribute (1 = land), not by tall grass alone: cave and
                    # building floors such as the Power Plant (behaviour 0x08)
                    # are land-encounter tiles too. Mark them like tall grass.
                    beh = MB_TALL_GRASS
                if beh in SURF_WATER:   # needs Surf: not walkable even though not flagged solid
                    coll = 1
                cells[(x, y)] = (coll, beh)
        return w, hh, cells

    def set_layout_id(self, g, n, layout_id):
        """Read an alternate RSE layout (e.g. Route 130's Mirage Island).

        Locate gMapLayouts by the first three town layouts. No ROM mutation.
        """
        signature = b''.join(struct.pack('<I', self.P(self.header(0, i))) for i in range(3))
        table = self.rom.find(signature)
        if table < 0 or self.rom.find(signature, table + 1) >= 0 or not 1 <= layout_id <= 512:
            raise RuntimeError('Cannot uniquely locate RSE map layout table')
        pointer = self.P(table + 4 * (layout_id - 1))
        if not 0x08000000 <= pointer < 0x08000000 + len(self.rom):
            raise RuntimeError('Invalid alternate map layout pointer')
        self.layout_overrides[(g, n)] = pointer - 0x08000000

    def _enc(self, at, idx):
        """FRLG encounter type of a metatile (0 none, 1 land, 2 water)."""
        return (at.raw(idx) >> 24) & 7

    def _attrs(self, ts_ptr):
        ts = ts_ptr - 0x08000000
        if self.frlg:
            p = self.P(ts + 20) - 0x08000000

            def behaviour(i):
                return self.P(p + 4 * i) & 0x1FF
            behaviour.raw = lambda i: self.P(p + 4 * i)    # full 32-bit attribute word
            return behaviour
        p = self.P(ts + 16) - 0x08000000
        return lambda i: struct.unpack_from("<H", self.rom, p + 2 * i)[0] & 0xFF

    def connections(self, g, n):
        h = self.header(g, n)
        cp = self.P(h + 12)
        if not cp:
            return []
        con = cp - 0x08000000
        cnt, arr = self.P(con), self.P(con + 4) - 0x08000000
        out = []
        for i in range(cnt):
            d, off, cg, cn = struct.unpack_from("<IiBB", self.rom, arr + 12 * i)
            out.append(({1: "DOWN", 2: "UP", 3: "LEFT", 4: "RIGHT"}.get(d), off, cg, cn))
        return out


def find_map_groups(rom):
    N = len(rom)

    def P(o):
        return struct.unpack_from("<I", rom, o)[0]

    def isp(p):
        return 0x08000000 <= p < 0x08000000 + N

    def header_ok(h):
        o = h - 0x08000000
        a, b = P(o), P(o + 4)
        if not (isp(a) and isp(b)):
            return False
        e = b - 0x08000000
        return rom[e] < 64 and rom[e + 1] < 64

    for start in range(0, N - 200, 4):
        ok = 0
        while ok < 60 and isp(P(start + 4 * ok)) and isp(P(P(start + 4 * ok) - 0x08000000)) \
                and header_ok(P(P(start + 4 * ok) - 0x08000000)):
            ok += 1
        if ok >= 30:
            return start
    return None


class Walker:
    def __init__(self, ctrl, mapdata, sb1_ptr, cb2_addr=None, cb2_overworld=None, sb1_direct=False):
        self.c = ctrl
        self.m = mapdata
        self.sb1_ptr = sb1_ptr
        self.sb1_direct = sb1_direct
        # gMain.callback2 and its overworld value (found by observation):
        # anything else means a battle (or another screen) is running
        self.cb2_addr = cb2_addr
        self.cb2_overworld = cb2_overworld
        self.battles = 0

    def pos(self):
        sb1 = self.sb1_ptr if self.sb1_direct else int.from_bytes(self.c.read(self.sb1_ptr, 4), "little")
        x, y, g, n = struct.unpack("<hhbb", self.c.read(sb1, 6))
        if self.m.rom[0xAC:0xAF] in (b'AXV', b'AXP') and (g, n) == (0, 45):
            layout_id = int.from_bytes(self.c.read(sb1 + 0x32, 2), 'little')
            self.m.set_layout_id(g, n, layout_id)
        return x, y, g, n

    def in_overworld(self):
        if self.cb2_addr is None:
            return True
        return int.from_bytes(self.c.read(self.cb2_addr, 4), "little") == self.cb2_overworld

    def flee(self, max_tries=25):
        """Wild battle while walking: choose にげる (bottom-right of the battle
        menu) until back in the overworld. Normal inputs only."""
        self.battles += 1
        self.c.inputs("_:120")
        for _ in range(6):
            if self.in_overworld():
                self.c.inputs("_:30")
                return True
            self.c.inputs("RIGHT:2,_:15,DOWN:2,_:15,A:2,_:150,B:2,_:60")
        # still in battle: a trainer battle cannot be fled ("せなかは みせられない").
        # Fight it with the lead's first move (たたかう = top-left, move 1 = top-left);
        # B/A advance messages, B declines move-learning prompts.
        self.trainer_battles = getattr(self, "trainer_battles", 0) + 1
        for _ in range(max_tries * 3):
            if self.in_overworld():
                self.c.inputs("B:2,_:40,B:2,_:40")   # trainer's after-battle line
                return True
            self.c.inputs("UP:2,_:8,LEFT:2,_:8,A:2,_:40,UP:2,_:8,LEFT:2,_:8,A:2,_:240,B:2,_:60,B:2,_:60")
        raise RuntimeError(L("无法结束战斗", "Could not end the battle"))

    def check_battle(self, frames=70):
        """A step into grass can start a battle a moment later."""
        for _ in range(frames // 35):
            if not self.in_overworld():
                return self.flee()
            self.c.inputs("_:35")
        return False

    def step(self, d):
        before = self.pos()
        self.c.inputs(f"{d}:2,_:6,{d}:8,_:24")
        if not self.in_overworld():
            self.flee()
        after = self.pos()
        if after == before:  # first tap may only turn the player
            self.c.inputs(f"{d}:8,_:24")
            if not self.in_overworld():
                self.flee()
            after = self.pos()
        if after == before and self.check_battle():
            after = self.pos()
        if after == before:
            # an NPC text box (or a sign) may be open and swallowing input:
            # close it with B and try the move once more
            self.c.inputs("B:2,_:30,B:2,_:30,B:2,_:40")
            if not self.in_overworld():
                self.flee()
            self.c.inputs(f"{d}:2,_:6,{d}:8,_:24")
            if not self.in_overworld():
                self.flee()
            after = self.pos()
        return after

    def bfs(self, cells, w, h, start, goal_fn, blocked):
        q = deque([start])
        prev = {start: None}
        while q:
            cur = q.popleft()
            if goal_fn(cur):
                path = []
                while prev[cur]:
                    cur, d = prev[cur]
                    path.append(d)
                return path[::-1]
            for d, (dx, dy) in DIRS.items():
                nx, ny = cur[0] + dx, cur[1] + dy
                nxt = (nx, ny)
                if not (0 <= nx < w and 0 <= ny < h) or nxt in prev or nxt in blocked                         or (cur, nxt) in blocked:
                    continue
                coll, _ = cells[nxt]
                if coll and not goal_fn(nxt):  # warp tiles (stairs/doors) may be flagged solid
                    continue
                prev[nxt] = (cur, d)
                q.append(nxt)
        return None

    def walk_to(self, goal_fn, max_steps=200, log=print):
        blocked = set()
        x, y, g, n = self.pos()
        w, h, cells = self.m.layout(g, n)
        for _ in range(max_steps):
            x, y, g2, n2 = self.pos()
            if (g2, n2) != (g, n):
                return (x, y, g2, n2)
            if goal_fn((x, y), cells):
                return (x, y, g, n)
            path = self.bfs(cells, w, h, (x, y), lambda p: goal_fn(p, cells), blocked)
            if not path:
                return None
            d = path[0]
            nx, ny = x + DIRS[d][0], y + DIRS[d][1]
            after = self.step(d)
            if after[:2] == (x, y) and after[2:] == (g, n):
                blocked.add(((x, y), (nx, ny)))  # this move is impossible (NPC, ledge, stairs side)
        return None


def warps(m, g, n):
    h = m.header(g, n)
    ev = m.P(h + 4) - 0x08000000
    cnt = m.rom[ev + 1]
    wp = m.P(ev + 8) - 0x08000000
    out = []
    for i in range(cnt):
        x, y, _elev, _wid, dn, dg = struct.unpack_from("<hhBBBB", m.rom, wp + 8 * i)
        out.append((x, y, dg, dn))
    return out


def has_grass(m, g, n):
    try:
        _, _, cells = m.layout(g, n)
    except Exception:
        return False
    return any(beh in GRASS for _, beh in cells.values())


def plan_maps(m, start, max_depth=6, goal=None, banned=()):
    """BFS over maps (warps + edge connections) to the nearest map satisfying
    `goal` (default: has tall grass). Returns list of hops:
    ("warp", (x, y), dest) or ("edge", direction, dest). `banned` holds
    (from_map, dest_map) hops that already failed."""
    goal = goal or (lambda gn: has_grass(m, *gn))
    q = deque([start])
    prev = {start: None}
    while q:
        cur = q.popleft()
        if cur != start and goal(cur):
            hops = []
            while prev[cur]:
                cur0, hop = prev[cur]
                hops.append(hop)
                cur = cur0
            return hops[::-1]
        depth, node = 0, cur
        while prev[node]:
            node = prev[node][0]
            depth += 1
        if depth >= max_depth:
            continue
        for x, y, dg, dn in warps(m, *cur):
            if (dg, dn) not in prev and dg < 60 and (cur, (dg, dn)) not in banned:
                prev[(dg, dn)] = (cur, ("warp", (x, y), (dg, dn)))
                q.append((dg, dn))
        for d, off, cg, cn in m.connections(*cur):
            if d and (cg, cn) not in prev and (cur, (cg, cn)) not in banned:
                prev[(cg, cn)] = (cur, ("edge", d, (cg, cn)))
                q.append((cg, cn))
    return None


# ---------------------------------------------------------------- sections
# A map can be split into areas that are not connected on foot (e.g. Route 2
# north/south, joined only through Viridian Forest; Route 4 west/east of
# Mt. Moon). Planning therefore works on nodes (group, num, section), where a
# section is a connected walkable area of the map.
_SECTIONS = {}


def warps_full(m, g, n):
    h = m.header(g, n)
    ev = m.P(h + 4) - 0x08000000
    cnt = m.rom[ev + 1]
    wp = m.P(ev + 8) - 0x08000000
    # x, y, elevation, warp id, dest num, dest group
    return [struct.unpack_from("<hhBBBB", m.rom, wp + 8 * i) for i in range(cnt)]


def sections(m, g, n):
    key = (id(m), g, n)
    if key in _SECTIONS:
        return _SECTIONS[key]
    w, h, cells = m.layout(g, n)
    label, k = {}, 0
    for p0, (coll, _) in cells.items():
        if coll or p0 in label:
            continue
        q = deque([p0])
        label[p0] = k
        while q:
            x, y = q.popleft()
            for dx, dy in DIRS.values():
                nb = (x + dx, y + dy)
                if nb in cells and nb not in label and cells[nb][0] == 0:
                    label[nb] = k
                    q.append(nb)
        k += 1
    for x, y, *_ in warps_full(m, g, n):   # solid warp tiles join a neighbouring area
        if (x, y) not in label:
            for dx, dy in DIRS.values():
                if (x + dx, y + dy) in label:
                    label[(x, y)] = label[(x + dx, y + dy)]
                    break
    _SECTIONS[key] = (w, h, cells, label)
    return _SECTIONS[key]


def section_of(m, g, n, x, y):
    w, h, cells, label = sections(m, g, n)
    if (x, y) in label:
        return label[(x, y)]
    for dx, dy in DIRS.values():
        if (x + dx, y + dy) in label:
            return label[(x + dx, y + dy)]
    return None


def section_has_grass(m, node):
    g, n, c = node
    w, h, cells, label = sections(m, g, n)
    return any(lab == c and cells[p][1] in GRASS for p, lab in label.items())


def _neighbours(m, node):
    g, n, c = node
    w, h, cells, label = sections(m, g, n)
    out = {}
    for x, y, _e, wid, dn, dg in warps_full(m, g, n):
        if label.get((x, y)) != c or dg >= 60:
            continue
        try:
            dw = warps_full(m, dg, dn)
            tx, ty = dw[wid][:2] if wid < len(dw) else dw[0][:2]
            dc = section_of(m, dg, dn, tx, ty)
        except Exception:
            continue
        if dc is None:
            continue
        out.setdefault(("warp", None, (dg, dn, dc)), []).append((x, y))
    for (x, y), lab in label.items():          # ledge jumps inside this map
        if lab != c:
            continue
        for d, (dx, dy) in DIRS.items():
            ledge = cells.get((x + dx, y + dy))
            land = (x + 2 * dx, y + 2 * dy)
            if ledge and ledge[1] == LEDGE[d] and land in label and label[land] != c:
                out.setdefault(("ledge", d, (g, n, label[land])), []).append((x, y))
    for d, off, cg, cn in m.connections(g, n):
        if not d:
            continue
        try:
            nw, nh, ncells, nlabel = sections(m, cg, cn)
        except Exception:
            continue
        for (x, y), lab in label.items():
            if lab != c:
                continue
            t = None
            if d == "RIGHT" and x == w - 1:
                t = (0, y - off)
            elif d == "LEFT" and x == 0:
                t = (nw - 1, y - off)
            elif d == "DOWN" and y == h - 1:
                t = (x - off, 0)
            elif d == "UP" and y == 0:
                t = (x - off, nh - 1)
            if t is not None and t in nlabel:
                out.setdefault(("edge", d, (cg, cn, nlabel[t])), []).append((x, y))
    return [(kind, arg, dest, tiles) for (kind, arg, dest), tiles in out.items()]


def plan_route(m, start, goal, banned=(), max_depth=16):
    """BFS over (map, section) nodes. Returns [(kind, arg, dest_node, tiles)]."""
    q = deque([start])
    prev = {start: None}
    depth = {start: 0}
    while q:
        cur = q.popleft()
        if cur != start and goal(cur):
            hops = []
            while prev[cur]:
                cur0, hop = prev[cur]
                hops.append(hop)
                cur = cur0
            return hops[::-1]
        if depth[cur] >= max_depth:
            continue
        for hop in _neighbours(m, cur):
            dest = hop[2]
            if dest in prev or (cur, dest) in banned:
                continue
            prev[dest] = (cur, hop)
            depth[dest] = depth[cur] + 1
            q.append(dest)
    return None


def _do_hop(wk, kind, arg, dest, tiles, g, n, cells):
    tiles = set(tiles)
    if kind == "warp":
        order = sorted(tiles, key=lambda t: cells.get(t, (0, 0))[1] == 0)  # door/stairs tiles first
        for t in order:
            r = wk.walk_to(lambda p, c, t=t: p == t, max_steps=500)
            if r and r[2:] == (g, n):          # standing on the warp tile: push outwards
                for d in ("DOWN", "UP", "LEFT", "RIGHT"):
                    wk.step(d)
                    wk.c.inputs("_:60")
                    if wk.pos()[2:] != (g, n):
                        break
            if wk.pos()[2:] != (g, n):
                break
    elif kind == "ledge":
        r = wk.walk_to(lambda p, c: p in tiles, max_steps=500)
        if r and r[2:] == (g, n):
            wk.step(arg)
            wk.c.inputs("_:40")
        if not wk.in_overworld():
            wk.flee()
        return current_node(wk) == dest
    else:
        r = wk.walk_to(lambda p, c: p in tiles, max_steps=500)
        if r and r[2:] == (g, n):
            for _ in range(3):
                wk.step(arg)
                if wk.pos()[2:] != (g, n):
                    break
    wk.c.inputs("_:90")
    if not wk.in_overworld():
        wk.flee()
    return wk.pos()[2:] != (g, n)


def current_node(wk):
    x, y, g, n = wk.pos()
    return (g, n, section_of(wk.m, g, n, x, y))


def travel(wk, goal, log=print, max_hops=80, max_depth=16, banned=None):
    """Walk until goal(node) holds for the player's (map, section) node.
    `banned` (optional, shared between calls) collects hops that failed."""
    banned = set() if banned is None else banned
    for _ in range(max_hops):
        node = current_node(wk)
        if goal(node):
            return wk.pos()
        hops = plan_route(wk.m, node, goal, banned, max_depth)
        if not hops:
            log(L("[行走] 从这里找不到可走的路线", "[Walk] No walkable route from here"))
            return None
        kind, arg, dest, tiles = hops[0]
        g, n = node[:2]
        _, _, cells, _ = sections(wk.m, g, n)
        log(L(f"[行走] 前往下一张地图（{ {'warp': '门/楼梯', 'edge': '地图边缘', 'ledge': '跳下台阶'}[kind] }）",
              f"[Walk] On to the next map ({ {'warp': 'door/stairs', 'edge': 'map edge', 'ledge': 'jump down a ledge'}[kind] })"))
        moved = _do_hop(wk, kind, arg, dest, tiles, g, n, cells)
        if not moved or current_node(wk) != dest:
            if not moved:
                log(L("[行走] 这一段走不通, 换路线", "[Walk] This leg is blocked, trying another route"))
            banned.add((node, dest))
    return None


def walk_to_nearest_grass(wk, log=print, max_hops=20):
    x, y, g, n = wk.pos()
    _, _, cells = wk.m.layout(g, n)
    if is_grass((x, y), cells):
        return wk.pos()
    r = travel(wk, lambda node: section_has_grass(wk.m, node), log, max_hops=max_hops, max_depth=8)
    if not r:
        return None
    log(L("[行走] 前面有草丛，走过去", "[Walk] There is grass ahead, walking there"))
    return wk.walk_to(is_grass, max_steps=500)


# RSE surfing encounter tiles (pret MetatileBehavior_IsWaterWildEncounter: the
# encounter flag and surfable): pond 0x10, interior deep 0x11, deep 0x12,
# ocean 0x15, seaweed 0x22, seaweed (no surfacing) 0x2A.
WATER_RSE = {0x10, 0x11, 0x12, 0x15, 0x22, 0x2A}


def tile_behaviour(m, g, n, x, y):
    """Raw metatile behaviour of one tile (no FRLG normalisation), or None."""
    h = m.header(g, n)
    lay = m.layout_overrides.get((g, n), m.P(h) - 0x08000000)
    w, hh, _b, grid, prim, sec = struct.unpack_from("<iiIIII", m.rom, lay)
    if not (0 <= x < w and 0 <= y < hh):
        return None
    mid = struct.unpack_from("<H", m.rom, grid - 0x08000000 + 2 * (y * w + x))[0] & 0x3FF
    nprim = 640 if m.frlg else 512
    at, idx = (m._attrs(prim), mid) if mid < nprim else (m._attrs(sec), mid - nprim)
    return at(idx)


def tile_kind(m, g, n, x, y):
    """'land', 'water' or None: which wild table Sweet Scent uses on this tile
    (FRLG: the metatile's encounter type; RSE: its behaviour)."""
    h = m.header(g, n)
    lay = m.layout_overrides.get((g, n), m.P(h) - 0x08000000)
    w, hh, _b, grid, prim, sec = struct.unpack_from("<iiIIII", m.rom, lay)
    if not (0 <= x < w and 0 <= y < hh):
        return None
    mid = struct.unpack_from("<H", m.rom, grid - 0x08000000 + 2 * (y * w + x))[0] & 0x3FF
    nprim = 640 if m.frlg else 512
    at, idx = (m._attrs(prim), mid) if mid < nprim else (m._attrs(sec), mid - nprim)
    beh = at(idx)
    if m.frlg:
        return {1: "land", 2: "water"}.get(m._enc(at, idx))
    return "land" if beh in GRASS_RSE else "water" if beh in WATER_RSE else None


def water_tiles(m, g, n):
    """All surfing-encounter tiles of a map, [(x, y)]."""
    h = m.header(g, n)
    lay = m.layout_overrides.get((g, n), m.P(h) - 0x08000000)
    w, hh = struct.unpack_from("<ii", m.rom, lay)
    return [(x, y) for y in range(hh) for x in range(w) if tile_kind(m, g, n, x, y) == "water"]


def is_grass(p, cells):
    return cells.get(p, (1, 0))[1] in GRASS


# ---------------------------------------------------------------- Fly (FRLG)
# Found by observation on BPRJ (see README): the region-map cursor x/y (u16)
# and the region id under the cursor (u16, 0xC5 = empty square).
FLY = {
    "BPRJ": {"cursor": 0x02008490, "mapsec": 0x020084A4,
             # START -> ポケモン -> slot 0 (Charizard) -> そらをとぶ (row 1)
             "menu": "START:2,_:30,DOWN:2,_:15,A:2,_:90,A:2,_:40,DOWN:2,_:20,A:2,_:150",
             "towns": {0x58: (4, 11), 0x59: (4, 8), 0x5A: (4, 4), 0x5B: (14, 3), 0x5C: (18, 6),
                       0x5D: (14, 9), 0x5E: (11, 6), 0x5F: (12, 12), 0x62: (14, 6)}},
}
FLY["BPGJ"] = FLY["BPRJ"]   # same engine; must be re-checked live before use


def town_maps(m, rom_data, mapsecs):
    """mapsec -> (group, num) of the outdoor town map."""
    out = {}
    for n in range(0, 80):
        try:
            h = m.header(3, n)
            ms = m.rom[h + 0x14]
        except Exception:
            break
        if ms in mapsecs and ms not in out:
            out[ms] = (3, n)
    return out


def fly_to(wk, code, mapsec, log=print):
    """Use Fly from the overworld to the town with region id `mapsec`."""
    import struct as _s
    f = FLY[code]
    tx, ty = f["towns"][mapsec]
    before = wk.pos()[2:]
    wk.c.inputs(f["menu"])
    for _ in range(60):
        x, y = _s.unpack("<HH", wk.c.read(f["cursor"], 4))
        if (x, y) == (tx, ty):
            break
        d = "RIGHT" if x < tx else "LEFT" if x > tx else "DOWN" if y < ty else "UP"
        wk.c.inputs(f"{d}:2,_:12")
    if _s.unpack("<H", wk.c.read(f["mapsec"], 2))[0] != mapsec:
        wk.c.inputs("B:2,_:60,B:2,_:60,B:2,_:60")
        return False
    wk.c.inputs("A:2,_:500")
    for _ in range(10):
        if wk.in_overworld() and wk.pos()[2:] != before:
            # the game remembers the Start-menu cursor (left on ポケモン by the
            # Fly menu); put it back on the first entry so later fixed menu
            # paths (Sweet Scent) stay valid
            wk.c.inputs("_:60,START:2,_:30,UP:2,_:15,B:2,_:40")
            log(L(f"[行走] 飞到了 {wk.pos()[2]}-{wk.pos()[3]}", f"[Walk] Flew to {wk.pos()[2]}-{wk.pos()[3]}"))
            return True
        wk.c.inputs("_:60")
    return False
