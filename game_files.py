"""Region-aware game discovery. The original file and all save files stay untouched."""
from pathlib import Path
from i18n import L


def import_rom(gui, source):
    path = Path(source)
    if not path.is_file() or path.suffix.lower() != '.gba':
        raise ValueError(L('请先解压并选择 .gba 文件。', 'Extract and select a .gba file.'))
    with path.open('rb') as f:
        header = f.read(192)
    code = header[0xac:0xb0].decode('ascii', 'replace')
    supported = {entry[1] for entry in gui.GAMES.values()}
    if code not in supported:
        if code[:3] in ('AXP','AXV','BPR','BPG','BPE') and code[3:] in ('J','E'):
            edition = L('日版', 'JP') if code.endswith('J') else L('美版', 'US')
            raise ValueError(L(f'游戏版本不匹配。请在顶部切换到{edition}。',
                               f'Wrong region. Switch to {edition} at the top.'))
        raise ValueError(L('无法识别这款游戏，请使用支持的三代原版 ROM。',
                           'Unrecognized game. Use a supported Gen III ROM.'))
    # Only the Japanese Ruby and Sapphire cartridges are 8 MiB.
    size = (8 if code in ('AXVJ', 'AXPJ') else 16) * 1024 * 1024
    if (len(header) != 192 or path.stat().st_size != size or header[0xbc] != 0 or
            (sum(header[0xa0:0xbe]) + 0x19) % 256):
        raise ValueError(L('文件大小、版本或校验不符，请使用原版 v1.0。',
                           'Size, revision or checksum mismatch. Use the original v1.0 ROM.'))
    return gui.import_game_file(str(path))


def install_files(gui, paths):
    found, errors = [], []
    for path in paths:
        try:
            game = import_rom(gui, path)
        except (OSError, ValueError) as exc:
            errors.append(f'{Path(path).name} — {exc}')
        else:
            if game not in found:
                found.append(game)
    return found, errors


def discover(gui, root):
    work = Path(root) / 'work'
    work.mkdir(exist_ok=True)
    paths = sorted(p for p in work.iterdir() if p.is_file() and p.suffix.lower() == '.gba')
    return install_files(gui, paths)
