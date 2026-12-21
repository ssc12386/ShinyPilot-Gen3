"""Reuse the player that produced a prediction. Never start a second writer."""
import json
from pathlib import Path
from types import SimpleNamespace

from app_paths import ROOT, canonical_path
from automation.manual_session import SESSION, file_hash, process_path
from emulator.controller import Controller, IPC
from emulator.launcher import VbaProcess, _main_window, running_vba_pids


class AttachedPlayer(VbaProcess):
    """A hunt worker borrows the existing window. It does not own the process."""

    def alive(self):
        return bool(self.main and _main_window(self.proc.pid) == self.main)

    def kill(self):
        if self.alive():
            self.stop_hunt_bridge()


def resume_game(rom, launch):
    player = str(Path(ROOT) / 'emulator/vba-rr/pilot-mgba.exe')
    expected = canonical_path(player)
    try:
        session = json.loads(Path(SESSION).read_text(encoding='utf8'))
        pid = int(session['pid'])
    except (OSError, KeyError, ValueError, TypeError, OverflowError):
        pid = 0
    live = {p for p in running_vba_pids() if canonical_path(process_path(p) or '.') == expected}
    path = process_path(pid) if 0 < pid < 2**32 else None
    if path and canonical_path(path) == expected:
        live.add(pid)
    if not live:
        # The player was explicitly closed. Saved predictions can still be
        # resumed using the existing validated slot and normal startup path.
        return launch(rom)
    if live != {pid} or session.get('phase') != 'ready':
        raise RuntimeError('当前游戏窗口与定位记录不一致，请保存游戏并重新读取当前位置。')
    with open(rom, 'rb') as f:
        f.seek(0xac)
        code = f.read(4).decode('ascii')
    if (session.get('code') != code or canonical_path(session.get('rom') or '.') != canonical_path(rom)
            or session.get('save_hash') != file_hash(str(Path(rom).with_suffix('.sav')))):
        raise RuntimeError('游戏或存档已更换，请重新读取当前位置。')
    v = AttachedPlayer(player, rom, ROOT)
    v.proc = SimpleNamespace(pid=pid)
    v.main = _main_window(pid)
    if not v.main:
        raise RuntimeError('原来的游戏窗口不可用，请重新读取当前位置。')
    c = Controller(timeout=900)
    c.reset_ipc()
    (Path(IPC) / 'vba.pid').write_text(str(pid), encoding='ascii')
    v.run_lua(str(Path(ROOT) / 'emulator/lua_bridge.lua'))
    try:
        c.wait_ready()
        if c.call('INFO').get('code') != code:
            raise RuntimeError('当前窗口中的游戏不匹配，请重新读取当前位置。')
    except Exception:
        v.kill()
        raise
    return v, c
