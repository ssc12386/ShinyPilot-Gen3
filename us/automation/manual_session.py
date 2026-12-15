"""Import a private save copy and capture a user-positioned live emulator."""
import ctypes
import datetime
import json
import os
import shutil
import uuid

from app_paths import ROOT, canonical_path
from automation.save_info import read_save, file_hash
from i18n import L  # noqa: E402

SESSION = os.path.join(ROOT, 'work', 'manual_session.json')


def import_save(source, rom, code):
    info = read_save(source)
    expected = 'frlg' if code[:3] in ('BPR', 'BPG') else 'rse'
    if info['engine'] != expected:
        raise ValueError(L('存档与所选游戏系列不匹配，请先选对游戏。', 'The save does not match the selected game series; pick the right game first.'))
    target = os.path.splitext(rom)[0] + '.sav'
    # Read before replacing: importing the program's own current copy is valid.
    with open(source, 'rb') as f:
        data = f.read()
    # mGBA and some other emulators append a 16-byte real-time-clock block to
    # the 128 KB / 64 KB flash image. VBA-RR only accepts the exact flash size
    # and otherwise boots with no save (blank game), so the copy drops it.
    if len(data) in (0x20000 + 16, 0x10000 + 16):
        data = data[:-16]
    stem = os.path.splitext(os.path.basename(rom))[0]
    backup = os.path.join(ROOT, 'backups', stem + '_' + datetime.datetime.now().strftime('%Y%m%d_%H%M%S') + '_' + uuid.uuid4().hex[:6])
    os.makedirs(backup)
    if os.path.exists(target):
        shutil.copy2(target, backup)
    states = os.path.join(ROOT, 'emulator', 'vba-rr', 'save')
    for slot in (1, 2, 3, 4, 9, 10):   # 3/4: 御三家 ready + checkpoint
        path = os.path.join(states, stem + str(slot) + '.sgm')
        if os.path.exists(path):
            shutil.copy2(path, backup)
            os.remove(path)
    temp = target + '.importing'
    with open(temp, 'wb') as f:
        f.write(data)
    os.replace(temp, target)
    if os.path.exists(SESSION):
        os.remove(SESSION)
    return info, backup


def save_session(data):
    with open(SESSION + '.tmp', 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(SESSION + '.tmp', SESSION)


def record_ready_session(rom, code, pid=None):
    """Rebuild transient session metadata from the emulator just launched/verified."""
    if pid is None:
        from emulator.controller import IPC
        with open(os.path.join(IPC, 'vba.pid')) as f:
            pid = int(f.read().strip())
    session = {'pid':int(pid), 'code':code, 'rom':os.path.abspath(rom),
               'save_hash':file_hash(os.path.splitext(rom)[0]+'.sav'), 'phase':'ready'}
    save_session(session)
    return session


def check_legacy_ready(code):
    """A failed/manual capture is not a validated ready state."""
    try:
        with open(SESSION, encoding='utf-8') as f:
            session = json.load(f)
    except (OSError, ValueError):
        return
    if session.get('code') == code and session.get('phase') == 'manual':
        raise RuntimeError(L('还没有读取当前位置。\n\n请在游戏里站好（甜甜香气：打开队伍菜单，光标停在甜甜香气上，不按 A；\n钓鱼：钓竿登记到 SELECT，面朝水面），然后点「读取当前位置」。',
                             'The current position has not been read yet.\n\nSet up in the game (Sweet Scent: party menu open, cursor on Sweet Scent, do not press A;\nFishing: rod registered to SELECT, facing the water), then click “Read current position”.'))


def process_path(pid):
    from ctypes import wintypes as W
    kernel = ctypes.windll.kernel32
    kernel.OpenProcess.argtypes = [W.DWORD, W.BOOL, W.DWORD]
    kernel.OpenProcess.restype = W.HANDLE
    kernel.QueryFullProcessImageNameW.argtypes = [W.HANDLE, W.DWORD, W.LPWSTR, ctypes.POINTER(W.DWORD)]
    kernel.CloseHandle.argtypes = [W.HANDLE]
    handle = kernel.OpenProcess(0x1000, False, pid)
    if not handle:
        return None
    try:
        buf = ctypes.create_unicode_buffer(32768)
        length = W.DWORD(len(buf))
        return buf.value if kernel.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(length)) else None
    finally:
        kernel.CloseHandle(handle)


def open_manual(rom, code):
    from main import VBA, kill_stale_emulators
    from emulator.launcher import VbaProcess
    source = os.path.splitext(rom)[0] + '.sav'
    read_save(source)
    kill_stale_emulators()
    battery = os.path.join(ROOT, 'emulator', 'vba-rr', 'battery', os.path.basename(source))
    from automation.save_info import copy_for_emulator
    copy_for_emulator(source, battery)
    v = VbaProcess(VBA, rom, ROOT).start()
    save_session({'pid': v.proc.pid, 'code': code, 'rom': rom,
                  'save_hash': file_hash(source), 'phase': 'manual'})
    return v


def capture_current(rom, code, slot=2, hint=L('请先点“打开游戏 / 手动定位”，再站好位置并选中甜甜香气。', 'First click “Open game / set up by hand”, then stand in place and select Sweet Scent.'),
                    close_menus=False):
    from main import VBA
    from emulator.controller import Controller, IPC
    from emulator.launcher import VbaProcess, _windows, u
    try:
        with open(SESSION, encoding='utf-8') as f:
            session = json.load(f)
    except (OSError, ValueError):
        raise RuntimeError(hint)
    if session.get('code') != code or canonical_path(session['rom']) != canonical_path(rom):
        raise RuntimeError(L('手动打开的游戏与当前选择不一致，请重新打开所选游戏。', 'The game opened by hand differs from the current selection; open the selected game again.'))
    if session.get('phase') not in ('manual', 'ready'):
        raise RuntimeError(L('这个手动会话已使用，请重新打开游戏定位后再刷。', 'This manual session has been used; open the game and set up again before hunting.'))
    if session.get('save_hash') != file_hash(os.path.splitext(rom)[0] + '.sav'):
        raise RuntimeError(L('存档已更换，请重新打开游戏后再定位。', 'The save has changed; open the game again and set up again.'))
    pid = int(session['pid'])
    path = process_path(pid)
    if not path or canonical_path(path) != canonical_path(VBA):
        raise RuntimeError(L('手动游戏窗口已关闭，请重新打开游戏。', 'The manual game window was closed; open the game again.'))
    mains = [h for h in _windows(pid) if u.GetMenu(h)]
    if not mains:
        raise RuntimeError(L('找不到手动游戏窗口。', 'The manual game window cannot be found.'))
    c = Controller(timeout=900)
    c.reset_ipc()
    v = VbaProcess(VBA, rom, ROOT)
    v.main = mains[0]
    class ExistingProcess:
        pass
    v.proc = ExistingProcess()
    v.proc.pid = pid
    v.run_lua(os.path.join(ROOT, 'emulator', 'lua_bridge.lua'))
    try:
        c.wait_ready()
        if c.call('INFO').get('code') != code:
            raise RuntimeError(L('模拟器中的游戏版本不匹配，请重新打开所选游戏。', 'The game version in the emulator does not match; open the selected game again.'))
        if callable(close_menus):
            close_menus = close_menus(c)
        if close_menus:
            # 定点 / 钓鱼: the player only stands facing the target / water. B
            # twice closes a START menu or a finished text box left open (it
            # does nothing on the map); the program presses the keys itself.
            c.call('INPUTS', 'B:2,_:20,B:2,_:30')
        c.call('SAVE', slot)
    except Exception:
        try:
            c.call('QUIT', timeout=2)
        except Exception:
            pass
        raise
    with open(os.path.join(IPC, 'vba.pid'), 'w') as f:
        f.write(str(pid))
    session['phase'] = 'captured'
    save_session(session)
    return c


def release_manual(c):
    """Restore the captured menu after a failed calibration; give keys back."""
    c.chain('LOAD 2', 'QUIT', timeout=5)
    with open(SESSION, encoding='utf-8') as f:
        session = json.load(f)
    session['phase'] = 'manual'
    save_session(session)
