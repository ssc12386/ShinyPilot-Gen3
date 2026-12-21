"""One save dialog for the desktop toolbar and the mGBA game menu."""
import ctypes
import ctypes.wintypes as W
import json
import os
import tkinter as tk
import uuid
from pathlib import Path

import save_export
from app_paths import ROOT, canonical_path
from automation.manual_session import SESSION, process_path
from emulator.launcher import _main_window, close_for_relaunch, running_vba_pids, u


def _owned_games():
    player = canonical_path(str(Path(ROOT) / 'emulator/vba-rr/pilot-mgba.exe'))
    windows = {}
    for pid in running_vba_pids():
        path = process_path(pid)
        if path and canonical_path(path) == player:
            windows[pid] = _main_window(pid)
    return player, windows


def _show_game(hwnd):
    if u.IsIconic(hwnd):
        u.ShowWindowAsync(hwnd, 9)  # SW_RESTORE
    u.SetForegroundWindow(hwnd)


def _choose_game_action(flow, title, minimized):
    gui = flow.gui
    dialog = tk.Toplevel(flow.root, bg=gui.PANEL)
    dialog.withdraw()
    dialog.transient(flow.root)
    dialog.title('更换存档')
    dialog.resizable(False, False)
    result = ['cancel']

    def finish(choice):
        result[0] = choice
        dialog.destroy()

    status = '已最小化，仍在后台运行' if minimized else '还在运行'
    tk.Label(dialog, text=f'{title} {status}', font=(gui.FONT, 13, 'bold'),
             bg=gui.PANEL, fg=gui.NAVY_DK).pack(anchor='w', padx=20, pady=(18, 6))
    tk.Label(dialog, text='换档会关闭当前游戏。还没在游戏里保存的进度会丢失。',
             font=(gui.FONT, 10), bg=gui.PANEL, fg=gui.NAVY_DK).pack(anchor='w', padx=20)
    row = tk.Frame(dialog, bg=gui.PANEL)
    row.pack(fill='x', padx=20, pady=18)
    for label, action in [('回到游戏', 'restore'), ('已保存，关闭并导入', 'close'), ('取消', 'cancel')]:
        button = gui.flat_button(row, label, lambda a=action: finish(a),
                                 'primary' if action == 'restore' else 'normal')
        button.pack(side='left', padx=(0, 7))
        if action == 'restore':
            button.focus_set()
    dialog.bind('<Escape>', lambda _: finish('cancel'))
    dialog.update_idletasks()
    x = flow.root.winfo_rootx() + (flow.root.winfo_width() - dialog.winfo_reqwidth()) // 2
    y = flow.root.winfo_rooty() + (flow.root.winfo_height() - dialog.winfo_reqheight()) // 2
    dialog.geometry(f'+{max(0,x)}+{max(0,y)}')
    dialog.deiconify()
    dialog.grab_set()
    flow.root.wait_window(dialog)
    return result[0]


def _confirm_game_change(flow):
    player, windows = _owned_games()
    if not windows:
        return True  # stale metadata alone is not a running game
    if len(windows) != 1 or not all(windows.values()):
        for hwnd in windows.values():
            if hwnd:
                _show_game(hwnd)
        flow.warn('请先保存并关闭仍在运行的 mGBA 游戏，再导入存档。')
        return False
    pid, hwnd = next(iter(windows.items()))
    title = 'mGBA 游戏'
    try:
        previous = json.loads(Path(SESSION).read_text(encoding='utf8'))
        if previous.get('pid') == pid:
            title = next((name for name, item in flow.gui.GAMES.items()
                          if item[1] == previous.get('code')), title)
    except (ValueError, OSError, AttributeError):
        pass
    choice = _choose_game_action(flow, title, bool(u.IsIconic(hwnd)))
    if choice == 'cancel' or flow.app.any_running():
        return False
    _, current = _owned_games()
    if current != windows:
        flow.warn('游戏窗口已变化，请重新选择存档。')
        return False
    if choice == 'restore':
        _show_game(hwnd)
        return False
    if choice != 'close':
        return False
    close_for_relaunch(pid, player)
    return True


def _game_window(flow, page):
    from quick_flow import open_session
    if page is flow.eggs:
        if not page.active():
            return None
        return _main_window(page.session.v.proc.pid)
    if page is flow.ids:
        return None
    code, _ = open_session()
    if not code:
        return None
    if flow.gui.GAMES[page.game.get()][1] != code:
        raise ValueError('请先切回当前游戏对应的版本，再导出存档。')
    return _main_window(json.loads(Path(SESSION).read_text(encoding='utf8'))['pid'])


def _flush(flow, page):
    hwnd = _game_window(flow, page)
    if not hwnd:
        return  # a closed player already flushed the battery on exit
    result = ctypes.c_size_t()
    ok = ctypes.windll.user32.SendMessageTimeoutW(
        W.HWND(hwnd), 0x8000 + 69, 0, 0, 2, 2500, ctypes.byref(result))
    if not ok or not result.value:
        raise ValueError('游戏尚未写完存档。请等游戏内保存完成后再导出。')


def install_save_ui(flow):
    app = flow.app
    flow.confirm_game_change = lambda: _confirm_game_change(flow)
    flow.ask_export_path = True
    flow.flush_save = lambda page: _flush(flow, page)
    app.original_button = flow.gui.flat_button(
        app.export_button.master, '导出原始存档',
        lambda: save_export.export(flow, app.current_page(), original_only=True), 'link')
    app.original_button.config(padx=4, pady=5)
    app.original_button.pack(side='left', after=app.export_button)
    # A player can request a dialog, but never supplies any file path.
    # Validate its window before using the same export handler as the toolbar.
    request = Path(os.environ['GBA_AGENT_IPC_BASE']) / ('export-' + uuid.uuid4().hex)
    os.environ['PILOT_SAVE_OWNER'] = str(os.getpid())
    os.environ['PILOT_SAVE_REQUEST'] = str(request)

    def poll():
        try:
            if request.is_file():
                sender = int.from_bytes(request.read_bytes(), 'little')
                request.unlink()
                if flow.root.state() == 'iconic':
                    flow.root.deiconify()
                flow.root.lift()
                if app.any_running():
                    return flow.warn('请等当前任务结束再导出。')
                page = app.current_page()
                if sender != _game_window(flow, page):
                    return flow.warn('请切回该游戏对应的任务页面，点击「一键导出存档」。')
                flow.export(page)
        except (ValueError, OSError) as exc:
            flow.warn(str(exc))
        finally:
            flow.root.after(250, poll)

    flow.root.after(250, poll)
