"""Pure helpers: shiny, nature, gender, IV split (Gen 3)."""
NATURES_EN = ["Hardy", "Lonely", "Brave", "Adamant", "Naughty", "Bold", "Docile", "Relaxed",
              "Impish", "Lax", "Timid", "Hasty", "Serious", "Jolly", "Naive", "Modest", "Mild",
              "Quiet", "Bashful", "Rash", "Calm", "Gentle", "Sassy", "Careful", "Quirky"]
NATURES_ZH = ["勤奋", "怕寂寞", "勇敢", "固执", "顽皮", "大胆", "坦率", "悠闲", "淘气", "乐天",
              "胆小", "急躁", "认真", "爽朗", "天真", "内敛", "慢吞吞", "冷静", "害羞", "马虎",
              "温和", "温顺", "自大", "慎重", "浮躁"]
STATS = ["hp", "atk", "def", "spa", "spd", "spe"]


def parse_nature(name):
    if name is None or name == "":
        return None
    if isinstance(name, int):
        return name
    n = str(name).strip()
    if n.isdigit():
        return int(n)
    for table in (NATURES_EN, NATURES_ZH):
        for i, v in enumerate(table):
            if v.lower() == n.lower():
                return i
    raise ValueError(f"unknown nature: {name}")


def nature_name(i):
    """Log text: 「中文(English)」, or just the English name in English mode."""
    from i18n import LANG
    return NATURES_EN[i] if LANG == "en" else f"{NATURES_ZH[i]}({NATURES_EN[i]})"


def nature_short(i):
    """Table text: the nature in the display language."""
    from i18n import LANG
    return NATURES_EN[i] if LANG == "en" else NATURES_ZH[i]


def shiny_value(pid, tid, sid):
    return (pid >> 16) ^ (pid & 0xFFFF) ^ tid ^ sid


def is_shiny(pid, tid, sid):
    return shiny_value(pid, tid, sid) < 8


def gender_of(pid, ratio):
    """ratio = base-stats gender byte. Returns 'M', 'F' or '-'."""
    if ratio == 255:
        return "-"
    if ratio == 254:
        return "F"
    if ratio == 0:
        return "M"
    return "F" if (pid & 0xFF) < ratio else "M"


def ivs_from_words(iv1, iv2):
    """iv1/iv2 = the two 16-bit Random() results used for IVs."""
    return {
        "hp": iv1 & 31, "atk": (iv1 >> 5) & 31, "def": (iv1 >> 10) & 31,
        "spe": iv2 & 31, "spa": (iv2 >> 5) & 31, "spd": (iv2 >> 10) & 31,
    }


def fmt_ivs(ivs):
    return "/".join(str(ivs[k]) for k in ("hp", "atk", "def", "spa", "spd", "spe"))
