"""FireRed/LeafGreen Tanoby Chambers: wild Unown letters (pokefirered
src/wild_encounter.c GenerateWildMon / GenerateUnownPersonalityByLetter).

Species Unown in a chamber skips the nature roll; instead
    do { pid = (Random() << 16) | Random(); } while (letter(pid) != wanted)
with wanted = sUnownLetterSlots[mapNum - MONEAN_CHAMBER][slot]; then the IVs.
Note the PID halves: the FIRST call is the high half (Method 1 / H use lo first).
"""
TANOBY_GROUP = 2
TANOBY_FIRST = 27          # MAP_SEVEN_ISLAND_TANOBY_RUINS_MONEAN_CHAMBER (checked in both JP ROMs)
UNOWN = 201
LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ!?"

# sUnownLetterSlots[chamber][land slot]: Monean, Liptoo, Weepth, Dilford, Scufib, Rixy, Viapois
LETTER_SLOTS = (
    (0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 27),
    (2, 2, 2, 3, 3, 3, 7, 7, 7, 20, 20, 14),
    (13, 13, 13, 13, 18, 18, 18, 18, 8, 8, 4, 4),
    (15, 15, 11, 11, 9, 9, 17, 17, 17, 16, 16, 16),
    (24, 24, 19, 19, 6, 6, 6, 5, 5, 5, 10, 10),
    (21, 21, 21, 22, 22, 22, 23, 23, 12, 12, 1, 1),
    (25, 25, 25, 25, 25, 25, 25, 25, 25, 25, 25, 26),
)


def letter_of(pid):
    """Unown letter index 0..27 (GET_UNOWN_LETTER)."""
    return (((pid & 0x03000000) >> 18) | ((pid & 0x00030000) >> 12)
            | ((pid & 0x00000300) >> 6) | (pid & 0x00000003)) % 28


def letter_name(i):
    return LETTERS[i] if i is not None else ""


def chamber(code, group, num):
    """0..6 for a Tanoby chamber in FireRed/LeafGreen, else None."""
    if code[:3] in ("BPR", "BPG") and group == TANOBY_GROUP and TANOBY_FIRST <= num < TANOBY_FIRST + 7:
        return num - TANOBY_FIRST
    return None


def with_letters(code, group, num, slots):
    """Land table with the forced Unown letter as 5th element of each Unown
    entry (generate_wild reads it), unchanged outside the chambers."""
    c = chamber(code, group, num)
    if c is None or not slots:
        return slots
    return [(*e[:4], LETTER_SLOTS[c][i]) if e and e[0] == UNOWN and i < 12 else e
            for i, e in enumerate(slots)]


def letter_choices(slots):
    """[(letter index, [slots])] in table order, for the species picker."""
    out = {}
    for i, e in enumerate(slots or []):
        if e and len(e) > 4:
            out.setdefault(e[4], []).append(i)
    return list(out.items())
