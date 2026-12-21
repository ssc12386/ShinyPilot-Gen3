"""Export an unchanged, finished in-game save. Never label a prediction as a catch."""
import hashlib
import os
import re
import struct
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox

from app_paths import ROOT
from egg_data import sections
from i18n import L
from rng.names_en import species_en
from rng.names_zh import species_zh
from rng.pk3 import decode
from rng.pokemon import is_shiny

EXPORTS = Path(os.environ.get('SHINY_PILOT_EXE') or ROOT).parent / '导出存档'
GAMES = {
    'AXV': ('红宝石', 'Ruby'), 'AXP': ('蓝宝石', 'Sapphire'),
    'BPE': ('绿宝石', 'Emerald'), 'BPR': ('火红', 'FireRed'), 'BPG': ('叶绿', 'LeafGreen'),
}


def open_exports(parent):
    try:
        EXPORTS.mkdir(exist_ok=True)
        os.startfile(str(EXPORTS))
    except OSError as exc:
        messagebox.showerror('Shiny Pilot', str(exc), parent=parent)


def save_parts(raw, code):
    """Use a complete, consistent save slot. Sections 5–13 hold PC boxes."""
    invalid = L('存档尚未写完或校验不符。请确认游戏版本并等游戏内保存完成。',
                'Incomplete or incorrect save. Check the game and wait for saving to finish.')
    if len(raw) not in (65536, 65552, 131072, 131088):
        raise ValueError(invalid)
    try:
        blocks = sections(raw)
    except (ValueError, KeyError, struct.error) as exc:
        raise ValueError(invalid) from exc
    group = {'BPE': 0, 'AXV': 1, 'AXP': 1, 'BPR': 2, 'BPG': 2}[code[:3]]
    sizes = [(0xf2c,0x890,0xf24)[group],3968,3968,3968,(0xf08,0xc40,0xee8)[group]]
    for index, size in enumerate(sizes + [3968]*8 + [2000]):
        data = blocks[index]
        total = sum(struct.unpack_from('<%dI' % (size//4), data)) & 0xffffffff
        if (total + (total >> 16)) & 65535 != struct.unpack_from('<H', data, 0xff6)[0]:
            raise ValueError(invalid)
    ids = struct.unpack_from('<HH', blocks[0], 10)
    player = b''.join(blocks[i][:3968] for i in range(1,5))
    boxes = b''.join(blocks[i][:3968] for i in range(5,14))
    return ids, player, boxes


def as_target(row):
    if not row:
        return None
    try:
        value = row['pid']
        pid = int(value, 16) if isinstance(value, str) else int(value)
        species = int(row.get('species_id') or row['species'])
        return pid, species
    except (KeyError, ValueError, TypeError):
        return None


def species_name(species):
    return L(species_zh(species), species_en(species)) or f'No.{species}'


def locate(parts, code, target):
    """Match the executed PID and internal species, even if the party was full."""
    ids, player, boxes = parts
    pid, species = target
    pos = 0x34 if code[:3] in ('BPR', 'BPG') else 0x234
    count = struct.unpack_from('<I', player, pos)[0]
    if count > 6:
        raise ValueError(L('队伍数据异常，请重新保存。','Invalid party data. Save again in game.'))
    for block, start, slots, stride in ((player,pos+4,count,100),(boxes,4,420,80)):
        for slot in range(slots):
            offset = start + slot * stride
            if struct.unpack_from('<I',block,offset)[0] != pid:
                continue
            mon = decode(block[offset:offset+80])
            if mon and mon['species'] == species:
                shiny = is_shiny(pid, mon['tid'], mon['sid'])
                return shiny, L('的蛋',' Egg') if mon['is_egg'] else ''
    if code[:3] in ('BPE','BPR','BPG'):
        from automation.static_hunt import EMERALD_ROAMER_OFFSET, ROAMER_OFF
        offset = EMERALD_ROAMER_OFFSET if code[:3] == 'BPE' else ROAMER_OFF
        if struct.unpack_from('<IH',player,offset+4) == (pid,species):
            return is_shiny(pid,*ids), L('（游走）',' (Roaming)')
    return None


def describe(raw, code, *, target=None, trainer=False):
    ids, player, boxes = parts = save_parts(raw, code)
    if trainer:
        return f'TID{ids[0]:05d}_SID{ids[1]:05d}'
    if not target:
        return L('游戏进度', 'Progress')
    name = species_name(target[1])
    match = locate(parts, code, target)
    if not match:
        raise ValueError(L(f'存档里还没找到这只{name}。请先捕捉或领取，在游戏中保存后重试。如需仅导出进度，请用「更多操作」中的「存档另存为」。',
                           f'This {name} is not in the saved data. Catch or receive it and save in game first. For an unlabeled copy, choose More → Save as.'))
    shiny, suffix = match
    return (L('闪光','Shiny ') if shiny else '') + name + suffix


def filename(code, label, now=None):
    game = L(*GAMES[code[:3]])
    region = L('日版', 'JP') if code.endswith('J') else L('美版', 'US')
    safe = re.sub(r'[\\/:*?"<>|\x00-\x1f]', '_', label)
    return f"{game}_{region}_{safe}_{(now or datetime.now()):%Y%m%d_%H%M%S}.sav"


def write_copy(raw, path):
    path = Path(path)
    if path.suffix.lower() != '.sav':
        raise ValueError(L('请使用 .sav 扩展名。', 'Use the .sav extension.'))
    with path.open('xb') as out:
        try:
            if out.write(raw) != len(raw):
                raise OSError(L('存档写入不完整。', 'Incomplete save write.'))
            out.flush()
            os.fsync(out.fileno())
        except OSError:
            out.close()
            path.unlink(missing_ok=True)
            raise
    if path.read_bytes() != raw:
        raise OSError(L('导出校验失败，请换一个位置重试。', 'Verification failed. Try another destination.'))
    return path


def save_new(raw, name):
    EXPORTS.mkdir(exist_ok=True)
    dest = EXPORTS / name
    for i in range(1,1001):
        try:
            return write_copy(raw, dest if i == 1 else dest.with_name(f'{dest.stem}_{i}.sav'))
        except FileExistsError:
            continue
    raise FileExistsError(L('请稍后重新导出。', 'Try exporting again in a moment.'))


def target_for(flow, page):
    if page is flow.eggs:
        row = getattr(page.session, 'received_row', None)
        return as_target(row[1]) if row else None
    code = flow.gui.GAMES[page.game.get()][1]
    return flow.results.get(code)


def _choose_copy(flow, raw, name, title, source=None):
    folder = getattr(flow, 'export_folder', None)
    while True:
        options = {'initialdir': str(folder)} if folder and folder.is_dir() else {}
        dest = filedialog.asksaveasfilename(parent=flow.root, defaultextension='.sav',
                title=title, filetypes=[('GBA save', '*.sav')], initialfile=name,
                confirmoverwrite=False, **options)
        if not dest:
            return None
        if source is not None and source.read_bytes() != raw:
            raise ValueError(L('选择位置时游戏又保存了。请重新导出最新进度。',
                               'The game saved again. Export the latest progress again.'))
        try:
            path = write_copy(raw, dest)
        except FileExistsError:
            folder = Path(dest).parent
            flow.warn(L('不会覆盖已有文件。请选择新的文件名。', 'Choose a new name to keep the existing file.'))
            continue
        flow.export_folder = path.parent
        return path


def _imported_bytes(original):
    if not original or not original.is_file():
        raise ValueError(L('请先导入存档。', 'Import a save first.'))
    raw = original.read_bytes()
    # The emulation copy omits the optional 16-byte RTC trailer. The import
    # backup retains it. Never substitute a backup for a different save.
    backup = original.with_suffix('.sav.original')
    if backup.is_file():
        source = backup.read_bytes()
        if len(source) in (len(raw), len(raw)+16) and source.startswith(raw):
            return source
    return raw


def export(flow, page, *, choose=False, original_only=False):
    from quick_flow import read_progress
    prompt = getattr(flow, 'ask_export_path', False)
    source = None
    title = L('导出游戏存档 · 选择保存位置', 'Export game save')
    if flow.app.any_running():
        return flow.warn(L('请等当前任务结束再导出。','Wait until the active task finishes.'))
    try:
        if page is flow.ids:
            if original_only:
                raise ValueError(L('表里 ID 使用新游戏，请用「一键导出存档」保存结果。',
                                   'Trainer ID uses a new game. Export the result instead.'))
            panel = page.save_panel
            if not panel.path or not panel.verified:
                raise ValueError(L('请先完成表里 ID 刷取并通过存档验证。','Complete and verify the Trainer ID save first.'))
            raw = panel.path.read_bytes()
            if hashlib.sha256(raw).digest() != panel.verified:
                raise ValueError(L('已验证的存档已改变，请重新核对。','The verified save has changed. Check the file before exporting.'))
            code = page.code()
            label = describe(raw, code, trainer=True)
        else:
            rom = flow.rom(page)
            if not rom:
                raise ValueError(L('请先选择游戏。','Choose a game first.'))
            code = flow.gui.GAMES[page.game.get()][1]
            if page is flow.eggs:
                session = page.session
                if not session:
                    raise ValueError(L('请先打开孵蛋存档。','Open the breeding save first.'))
                directory, original = session.folder/'vba-rr', session.save
            else:
                directory = Path(ROOT)/'emulator/vba-rr'
                original = rom.with_suffix('.sav')
            if original_only:
                raw = _imported_bytes(original)
                label = L('导入时的原档', 'Original')
                title = L('导出原始存档 · 不含导入后的进度', 'Export original save before gameplay')
            else:
                target = None if choose else target_for(flow, page)
                source = directory/'battery'/rom.with_suffix('.sav').name
                if hasattr(flow, 'flush_save'):
                    flow.flush_save(page)
                raw = read_progress(source, original, require_change=not prompt)
                if prompt:
                    parts = save_parts(raw, code)
                    if target and not locate(parts, code, target):
                        name = species_name(target[1])
                        if not messagebox.askyesno('Shiny Pilot',
                                L(f'游戏存档中还没有本次目标「{name}」。\n请确认已捕捉或领取，并在游戏中保存。\n\n仍要导出当前已保存的进度吗？',
                                  f'{name} was not found in the last in-game save. Export saved progress anyway?'),
                                parent=flow.root, default='no'):
                            return
                        target = None
                    elif not target and original and original.is_file() and raw == original.read_bytes()[:len(raw)]:
                        if not messagebox.askyesno('Shiny Pilot',
                                L('游戏存档与导入时相同。未在游戏内保存的进度不会导出。\n仍要导出吗？',
                                  'The save has not changed. Export without unsaved progress?'),
                                parent=flow.root, default='no'):
                            return
                label = describe(raw, code, target=target)
        name = filename(code,label)
        if choose or prompt or original_only:
            path = _choose_copy(flow, raw, name, title, source)
            if not path:
                return
        else:
            path = save_new(raw, name)
        flow.app.export_notice(path)
        return path
    except FileExistsError:
        flow.warn(L('文件已存在，请换一个文件名。','File already exists. Choose another name.'))
    except (OSError, ValueError) as exc:
        flow.warn(str(exc))
