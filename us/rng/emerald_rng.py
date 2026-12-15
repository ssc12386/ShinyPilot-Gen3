"""Gen 3 LCRNG (Pokemon Ruby/Sapphire/Emerald/FireRed/LeafGreen).

state' = state * 0x41C64E6D + 0x6073  (mod 2^32);  Random() returns state' >> 16.

Terminology used throughout the project:
  * "advance" / "RNG call": one LCRNG step.  This is NOT the same as an
    emulator frame: Emerald steps the RNG once per frame in VBlank, but some
    screens/animations add extra calls.  The bridge measures both separately.
  * "index": number of advances from the Emerald power-on seed 0.
"""
M32 = 0xFFFFFFFF
MULT, ADD = 0x41C64E6D, 0x00006073
RMULT, RADD = 0xEEB9EB65, 0x0A3561A1  # inverse step


def next_state(s):
    return (s * MULT + ADD) & M32


def prev_state(s):
    return (s * RMULT + RADD) & M32


def _jump_params(n):
    """(a, c) such that advancing n times is s*a + c."""
    a, c = 1, 0
    ma, mc = MULT, ADD
    n &= M32
    while n:
        if n & 1:
            a, c = (a * ma) & M32, (c * ma + mc) & M32
        mc = (mc * (ma + 1)) & M32
        ma = (ma * ma) & M32
        n >>= 1
    return a, c


def advance(s, n):
    """Advance s by n steps (negative n goes backwards)."""
    a, c = _jump_params(n % (1 << 32))
    return (s * a + c) & M32


def distance(s0, s1):
    """Smallest n >= 0 with advance(s0, n) == s1 (the LCG has full period 2^32)."""
    a, c = MULT, ADD
    n = 0
    mask = 1
    for _ in range(32):
        if (s0 ^ s1) & mask:
            s0 = (s0 * a + c) & M32
            n |= mask
        c = (c * (a + 1)) & M32
        a = (a * a) & M32
        mask <<= 1
    return n


def signed_distance(s0, s1):
    """Distance in (-2^31, 2^31]: negative when s1 is *behind* s0."""
    d = distance(s0, s1)
    return d - (1 << 32) if d > (1 << 31) else d


class LCRNG:
    def __init__(self, seed):
        self.state = seed & M32
        self.calls = 0

    def next16(self):
        self.state = next_state(self.state)
        self.calls += 1
        return self.state >> 16
