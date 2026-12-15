"""Search range shared by all hunt pages and the egg worker."""
from i18n import L

DEFAULT_FRAMES = 300_000
MAX_FRAMES = 5_000_000


def parse_frames(value):
    digits = value.strip().lstrip("0")
    if digits.isdecimal() and len(digits) <= len(str(MAX_FRAMES)):
        count = int(digits)
        if 1 <= count <= MAX_FRAMES:
            return count
    raise ValueError(L(f"搜索范围必须是 1～{MAX_FRAMES} 的整数",
                       f"The search range must be a whole number from 1 to {MAX_FRAMES}"))
