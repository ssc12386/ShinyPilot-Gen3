"""Which US FireRed / LeafGreen ROM is this, and has that exact revision been
verified with this program? Automatic hunting is only allowed on a verified
dump of the game that is selected.

Verified (2026-12-01, live in VBA-RR with this program): see VERIFIED.
Known but not verified: rev 1 (v1.1) of both games; they differ in code
addresses and are blocked until measured.
"""
import hashlib
import os
import shutil
import zlib

from i18n import L

# sha1 -> (game code, revision, label)
VERIFIED = {
    "41cb23d8dccc8ebd7c649cd8fbb58eeace6e2fdc": ("BPRE", 0, L("火红（美版）v1.0", "FireRed (US) v1.0")),
    "574fa542ffebb14be69902d1d36f1ec0a4afd71e": ("BPGE", 0, L("叶绿（美版）v1.0", "LeafGreen (US) v1.0")),
    "f28b6ffc97847e94a6c21a63cacf633ee5c8df1e": ("AXVE", 0, L("红宝石（美版）v1.0", "Ruby (US) v1.0")),
    "3ccbbd45f8553c36463f13b938e833f652b793e4": ("AXPE", 0, L("蓝宝石（美版）v1.0", "Sapphire (US) v1.0")),
    "f3ae088181bf583e55daf962a92bb46f4f1d07b7": ("BPEE", 0, L("绿宝石（美版）v1.0", "Emerald (US) v1.0")),
}
KNOWN_UNVERIFIED = {
    "dd5945db9b930750cb39d00c84da8571feebf417": ("BPRE", 1, L("火红（美版）v1.1", "FireRed (US) v1.1")),
    "7862c67bdecbe21d1d69ce082ce34327e1c6ed5e": ("BPGE", 1, L("叶绿（美版）v1.1", "LeafGreen (US) v1.1")),
}
GAME_OF = {"BPRE": "firered", "BPGE": "leafgreen", "AXVE": "ruby", "AXPE": "sapphire", "BPEE": "emerald"}
NAME_OF = {"BPRE": L("火红（美版）", "FireRed (US)"), "BPGE": L("叶绿（美版）", "LeafGreen (US)"),
           "AXVE": L("红宝石（美版）", "Ruby (US)"), "AXPE": L("蓝宝石（美版）", "Sapphire (US)"),
           "BPEE": L("绿宝石（美版）", "Emerald (US)")}
ROM_PATH = {c: g + "_us.gba" for c, g in GAME_OF.items()}


def identify(path):
    """Header and checksums of a ROM file (never raises for a readable file)."""
    with open(path, "rb") as source:
        data = source.read()
    info = {"path": path, "size": len(data)}
    if len(data) < 0xC0:
        info.update(code="", title="", rev=None, header_ok=False, sha1="", crc32="", verified=False)
        return info
    calc = (-sum(data[0xA0:0xBD]) - 0x19) & 0xFF
    sha1 = hashlib.sha1(data).hexdigest()
    info.update(title=data[0xA0:0xAC].decode("ascii", "replace").rstrip("\x00"),
                code=data[0xAC:0xB0].decode("ascii", "replace"), maker=data[0xB0:0xB2].decode("ascii", "replace"),
                rev=data[0xBC], header_ok=data[0xBD] == calc, sha1=sha1, crc32="%08X" % (zlib.crc32(data) & 0xFFFFFFFF),
                verified=sha1 in VERIFIED, known=VERIFIED.get(sha1) or KNOWN_UNVERIFIED.get(sha1))
    return info


def describe(info):
    """One-paragraph recognition result for the window."""
    known = info.get("known")
    name = known[2] if known else L("未知 ROM", "unknown ROM")
    return (L(f"识别结果：{name}\n游戏代码 {info.get('code') or '—'}　修订号 {info.get('rev')}"
              f"　头部校验 {'正确' if info.get('header_ok') else '错误'}\n"
              f"CRC32 {info.get('crc32')}\nSHA1 {info.get('sha1')}",
              f"Recognised: {name}\nGame code {info.get('code') or '—'}   revision {info.get('rev')}"
              f"   header checksum {'OK' if info.get('header_ok') else 'BAD'}\n"
              f"CRC32 {info.get('crc32')}\nSHA1 {info.get('sha1')}"))


def problem(info, want_code):
    """Why this ROM cannot be used for the selected game (None = fine)."""
    if info.get("code") != want_code:
        got = NAME_OF.get(info.get("code"), info.get("code") or "?")
        return L(f"选择的是{NAME_OF[want_code]}，但这个 ROM 是 {got}（游戏代码 {info.get('code')}）。",
                 f"{NAME_OF[want_code]} is selected, but this ROM is {got} (game code {info.get('code')}).")
    if not info.get("header_ok"):
        return L("ROM 头部校验值不对，文件可能损坏或被修改过。", "The ROM header checksum is wrong; the file may be damaged or modified.")
    if not info.get("verified"):
        return L(f"这个修订版（修订号 {info.get('rev')}）还没有在本程序里实测验证，不能自动刷取。",
                 f"This revision (revision {info.get('rev')}) has not been verified with this program yet; "
                 f"automatic hunting is blocked.")
    return None


def installed_path(root, code):
    return os.path.join(root, "work", ROM_PATH[code])


def check_installed(root, code):
    """(ok, message) for the ROM the program would use for this game."""
    path = installed_path(root, code)
    if not os.path.exists(path):
        return False, L(f"请把对应的 .gba 游戏文件拖进窗口。",
                        f"Drop the matching .gba game into the window.")
    info = identify(path)
    why = problem(info, code)
    return (why is None), (why and why + "\n\n" + describe(info)) or describe(info)


def install(src, root, code):
    """Copy a verified ROM into work/ (read-only use afterwards). Returns the
    identify() info; raises ValueError with the recognition result if it
    cannot be used."""
    info = identify(src)
    why = problem(info, code)
    if why:
        raise ValueError(why + "\n\n" + describe(info))
    dst = installed_path(root, code)
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    if os.path.exists(dst):
        if identify(dst)["sha1"] != info["sha1"]:
            raise ValueError(L("该游戏已有不同的文件，未覆盖。", "A different file already exists for this game."))
        return info
    import tempfile
    with tempfile.NamedTemporaryFile(dir=os.path.dirname(dst), delete=False) as temp:
        tmp = temp.name
    try:
        shutil.copyfile(src, tmp)
        if identify(tmp)["sha1"] != info["sha1"]:
            raise ValueError(L("复制失败，请重试。", "Copy failed. Please try again."))
        os.rename(tmp, dst)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    if identify(dst)["sha1"] != info["sha1"]:
        raise ValueError(L("复制后的 ROM 校验值不一致，请重试。", "The copied ROM's checksum differs; try again."))
    return info
