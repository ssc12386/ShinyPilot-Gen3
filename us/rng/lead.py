"""Encounter modifiers: Emerald lead abilities and RSE Safari mode.

pokeemerald wild_encounter.c, in RNG-call order for Sweet Scent
(TryGenerateWildMon(..., flags 0)) and fishing (GenerateFishingWildMon):

  slot     Magnet Pull (land) / Static (land, surfing):
             Random() % 2 == 0 -> pick among the table entries of that type:
             Random() % count  (no 2nd call when 0 or all 12 entries match;
             surfing scans 12 entries too -- a game bug reading past the 5)
           otherwise the normal slot roll
  level    Random() % range; Hustle / Pressure / Vital Spirit:
             Random() % 2 == 0 -> max level, else level - 1 (not below min)
  gender   Cute Charm, species with both genders: Random() % 3 != 0 ->
             the opposite gender of the lead is forced in the PID loop
  Safari   one Pokeblock check even with no active feeder, before Synchronize
  nature   Synchronize: Random() % 2 == 0 -> the lead's nature (no nature
             call), else Random() % 25
  PID loop until nature (and the forced gender) match; then IVs.

Keen Eye / Intimidate only act when the encounter comes from walking
(flags WILD_CHECK_KEEN_EYE), not with Sweet Scent or a rod.
Ruby / Sapphire / FireRed / LeafGreen: no lead ability changes generation.
"""
from dataclasses import dataclass

from .pokemon import gender_of
from i18n import L  # noqa: E402

STATIC, INTIMIDATE, SYNCHRONIZE, MAGNET_PULL, PRESSURE = 9, 22, 28, 42, 46
KEEN_EYE, HUSTLE, CUTE_CHARM, VITAL_SPIRIT = 51, 55, 56, 72
SUCTION_CUPS, STICKY_HOLD = 21, 60
LEVEL_UP = (HUSTLE, PRESSURE, VITAL_SPIRIT)
TYPE_STEEL, TYPE_ELECTRIC = 8, 13

ABILITY_NAMES = {STATIC: L("静电", "Static"), SYNCHRONIZE: L("同步", "Synchronize"), MAGNET_PULL: L("磁力", "Magnet Pull"), PRESSURE: L("压迫感", "Pressure"),
                 HUSTLE: L("活力", "Hustle"), CUTE_CHARM: L("迷人之躯", "Cute Charm"), VITAL_SPIRIT: L("干劲", "Vital Spirit"),
                 KEEN_EYE: L("锐利目光", "Keen Eye"), INTIMIDATE: L("威吓", "Intimidate"), SUCTION_CUPS: L("吸盘", "Suction Cups"), STICKY_HOLD: L("黏着", "Sticky Hold")}


@dataclass(frozen=True)
class Lead:
    ability: int
    nature: int                 # the lead's nature (Synchronize)
    gender: str                 # the lead's gender 'M' / 'F' / '-' (Cute Charm)
    typed: tuple = None         # Static / Magnet Pull: matching indices of the 12 scanned entries
    safari: bool = False        # RSE only. Stored alongside the lead for calibration reuse.

    @property
    def name(self):
        return ABILITY_NAMES.get(self.ability, str(self.ability))

    @property
    def charm_gender(self):
        """Gender Cute Charm forces: the opposite of the lead (female -> male)."""
        return "M" if self.gender == "F" else "F"

    def describe(self):
        if self.safari:
            label = L("狩猎地带", "Safari Zone")
            return label + " · " + self._ability_description() if self.ability else label
        return self._ability_description()

    def _ability_description(self):
        from .pokemon import nature_name
        if self.ability == SYNCHRONIZE:
            return L(f"同步（一半几率和首位同为「{nature_name(self.nature)}」性格）", f"Synchronize (half the time the same «{nature_name(self.nature)}» nature as the lead)")
        if self.ability == CUTE_CHARM:
            return L(f"迷人之躯（2/3 几率是{'雄性' if self.charm_gender == 'M' else '雌性'}）", f"Cute Charm (2/3 chance of {'male' if self.charm_gender == 'M' else 'female'})")
        if self.ability in LEVEL_UP:
            return L(f"{self.name}（一半几率是最高等级）", f"{self.name} (half the time the highest level)")
        if self.ability in (STATIC, MAGNET_PULL):
            kind = L("电", "Electric") if self.ability == STATIC else L("钢", "Steel")
            if self.typed is None or not 0 < len(self.typed) < 12:
                return L(f"{self.name}（这里没有可偏向的{kind}属性宝可梦，不影响）", f"{self.name} (no {kind}-type Pokémon here to favour; no effect)")
            return L(f"{self.name}（一半几率遇到{kind}属性）", f"{self.name} (half the time a {kind}-type)")
        return self.name


def lead_for(rom, mon, area, g=None, n=None):
    """The Lead acting on a wild encounter of `area` ('land' / 'water' /
    'fish') with party slot 1 = `mon`, or None when nothing changes."""
    if rom.code[:3] != "BPE" or not mon or mon.get("is_egg"):
        return None
    ab = rom.ability(mon["species"], mon["ability_bit"])
    typed = None
    if ab == MAGNET_PULL and area == "land" or ab == STATIC and area in ("land", "water"):
        tp = TYPE_STEEL if ab == MAGNET_PULL else TYPE_ELECTRIC
        species = rom.wild_species_raw(g, n, 4 if area == "land" else 8, 12)
        if species is None:
            return None
        typed = tuple(i for i, sp in enumerate(species) if tp in rom.types(sp))
    elif ab not in (SYNCHRONIZE, CUTE_CHARM) + LEVEL_UP:
        return None
    return Lead(ab, mon["pid"] % 25, gender_of(mon["pid"], rom.gender_ratio(mon["species"])), typed)


def from_cfg(d):
    if not d:
        return None
    return Lead(d["ability"], d["nature"], d["gender"], tuple(d["typed"]) if d.get("typed") is not None else None,
                safari=d.get("safari", False))


def to_cfg(lead):
    if lead is None:
        return None
    data = {"ability": lead.ability, "nature": lead.nature, "gender": lead.gender,
            "typed": list(lead.typed) if lead.typed is not None else None}
    if lead.safari:
        data["safari"] = True
    return data
