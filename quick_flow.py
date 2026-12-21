"""Region selection, shell drops and save exports for the tabbed desktop client."""
import json
import tkinter as tk
import save_export
from pathlib import Path
from tkinter import filedialog, messagebox

from app_paths import ROOT, canonical_path
from automation.manual_session import SESSION, process_path
from automation.save_info import read_save
from file_drop import install
from game_files import install_files
from i18n import L

TITLE = 'Shiny Pilot'
ROOT_DIR = Path(ROOT)


def open_session():
    """Check the process path so a closed game or a reused PID is never treated as live."""
    try:
        session = json.loads(Path(SESSION).read_text(encoding='utf-8'))
        path = process_path(int(session['pid']))
        if path and canonical_path(path) == canonical_path(str(ROOT_DIR/'emulator/vba-rr/vba-rr.exe')):
            return session.get('code'), session.get('phase')
    except (ValueError, KeyError, OSError, TypeError, OverflowError):
        pass
    return None, None


def read_progress(battery, original, *, require_change=True):
    if not battery.is_file():
        raise ValueError(L('请先在游戏菜单里保存，等保存结束再导出。',
                           'Save in the game first and wait for saving to finish.'))
    raw = battery.read_bytes()
    try:
        current = read_save(str(battery))
        previous = read_save(str(original)) if original and original.is_file() else None
    except (ValueError, KeyError, IndexError) as exc:
        raise ValueError(L('无法读取完整存档。请等游戏保存完成后重试。',
                           'Cannot read a complete save yet. Wait for the game to finish saving.')) from exc
    if raw != battery.read_bytes():
        raise ValueError(L('游戏正在保存，请稍后重试。', 'Saving in progress. Try again shortly.'))
    if previous and (battery.stat().st_mtime_ns < original.stat().st_mtime_ns or
                     any(current[key] != previous[key] for key in ('tid', 'sid')) or
                     (require_change and raw == original.read_bytes()[:len(raw)])):
        raise ValueError(L('存档尚未更新。请在游戏菜单中保存后再导出。',
                           'No new progress yet. Save from the game menu before exporting.'))
    return raw


class QuickFlow:
    def __init__(self, app, gui, region, games, warnings):
        self.app = app
        self.root, self.gui, self.region = app.root, gui, region
        self.eggs, self.static, self.ids = app.egg_win, app.starter_win, app.tidsid_win
        for tab, page in ((app.page_wild, app), (app.page_static, self.static),
                          (app.page_egg, self.eggs), (app.page_tid, self.ids)):
            page.out.attach(self, app.nb.tab(tab, 'text').strip())
        self.library = set(games)
        self.results = {}
        self.handling = False
        app.flow = self
        app.region_box.current(int(region == 'us'))
        app.region_box.bind('<<ComboboxSelected>>', self.change_region)
        for page in (app, self.static, self.eggs):
            page.quick = self
        self.window = None
        if games:
            selected = app.game.get() if app.game.get() in games else games[0]
            self.select(selected, True)
        self.root.after(100, self.enable_drop)
        menu = tk.Menu(self.root, tearoff=False)
        menu.add_command(label=L("存档另存为…", "Save as…"),
                         command=lambda: self.export(app.current_page(), choose=True))
        menu.add_command(label=L("打开导出目录", "Open export folder"), command=self.open_folder)
        menu.add_command(label=L("选择游戏或存档…", "Select game or save…"), command=self.choose)
        menu.add_command(label=L("复制诊断信息", "Copy diagnostics"), command=lambda: app.current_page().out.copy())
        app.export_button.bind("<Button-3>", lambda event: menu.tk_popup(event.x_root, event.y_root))
        if warnings:
            self.root.after_idle(self.warn, '\n'.join(warnings[:5]))

    def restart_if_managed(self, target):
        """Ask the single-instance launcher to restart after the current GUI exits."""
        import os
        if os.environ.get('SHINY_PILOT_MANAGED') == '1':
            self.eggs.detach()
            self.root.destroy()
            raise SystemExit(5100 + 2 * int(target == 'us'))

    def change_region(self, event=None):
        import os
        import subprocess
        import sys
        index = self.app.region_box.current()
        target = ('jp', 'us')[index]
        self.app.region_box.current(int(self.region == 'us'))
        if target == self.region or self.handling:
            return
        if self.app.any_running():
            return self.warn(L('请先停止正在运行的任务。', 'Stop the running task first.'))
        self.restart_if_managed(target)
        base = Path(__file__).resolve().parent
        env = dict(os.environ)
        for key in ('SHINY_PILOT_VIEWS', 'GBA_AGENT_IPC_BASE', 'GBA_AGENT_PATH_ALIAS'):
            env.pop(key, None)
        launcher = env.get('SHINY_PILOT_EXE')
        cmd = ([launcher, target] if launcher else
               [sys.executable, '-E', '-s', '-B', str(base / 'run.py'), target])
        try:
            subprocess.Popen(cmd, env=env, cwd=base)
        except OSError as exc:
            return self.warn(str(exc))
        self.eggs.detach()
        self.root.destroy()

    def enable_drop(self):
        try:
            self.window = install(self.root, self.receive)
        except (OSError, AttributeError, tk.TclError) as exc:
            import sys
            print('Explorer drops unavailable:', exc, file=sys.stderr)

    def open_folder(self):
        import os
        try:
            folder = getattr(self, 'export_folder', save_export.EXPORTS)
            folder.mkdir(exist_ok=True)
            os.startfile(str(folder))
        except OSError as exc:
            self.warn(str(exc))

    def warn(self, text):
        messagebox.showwarning(TITLE, text, parent=self.root)

    def rom(self, page):
        label = page.game.get()
        if label in self.library:
            path = Path(self.gui.GAMES[label][2])
            if path.is_file():
                return path
        return None

    def select(self, label, initial=False):
        current = self.app.current_page()
        for p in (self.app, self.static, self.eggs, self.ids):
            if label not in p.game_list:
                continue
            if not initial and p is not current and p.game.get() in self.library:
                continue
            if p is self.eggs and self.eggs.active():
                continue
            if p.game.get() == label and not initial and p is not current:
                continue
            if p.game.get() != label or p is self.app or p is self.ids:
                p.game.set(label)
                if p is self.static:
                    p.switch_game(quiet=True)
                else:
                    p.on_game()
        self.app.sync_header_game()

    def choose_save(self, page):
        if self.handling or self.app.any_running():
            return
        if not self.rom(page):
            return self.warn(L('请先拖入对应游戏，再导入存档。', 'Drop the matching game before importing a save.'))
        if not hasattr(self, 'confirm_game_change') and not self.can_replace_save():
            return
        if self.eggs.active():
            return self.warn(L('请先在孵蛋游戏中保存，再关闭孵蛋窗口。', 'Save and close the breeding game first.'))
        path = filedialog.askopenfilename(parent=self.root,
            title=L('导入存档后自动打开游戏', 'Import save and launch game'),
            filetypes=[(L('GBA 存档', 'GBA save'), '*.sav')])
        if path:
            self.import_save(page, Path(path), True)

    def choose(self):
        if self.app.any_running():
            return self.warn(L('请先停止正在运行的任务。', 'Stop the running task first.'))
        paths = filedialog.askopenfilenames(parent=self.root, title=L('选择游戏和存档', 'Select game and save'),
                    filetypes=[(L('游戏和存档', 'Games and saves'), ('*.gba', '*.sav')),
                               ('GBA', '*.gba'), ('SAV', '*.sav')])
        if paths:
            self.receive(paths)

    def receive(self, paths):
        if self.handling or self.app.any_running() or self.eggs.active():
            return self.warn(L('请先停止任务或保存并关闭孵蛋模拟器。',
                               'Stop the active task or save and close the breeding game first.'))
        paths = [Path(p) for p in paths]
        saves = [p for p in paths if p.suffix.lower() == '.sav']
        games = [p for p in paths if p.suffix.lower() == '.gba']
        if len(paths) != len(saves)+len(games) or any(not p.is_file() for p in paths):
            return self.warn(L('请选择解压后的 .gba 游戏或 .sav 存档。', 'Choose extracted .gba or .sav files.'))
        if len(saves)>1 or (saves and len(games)>1):
            return self.warn(L('一次只放入一份存档和一款对应的游戏。', 'Drop one save with at most one matching game.'))
        self.handling = True
        try:
            page = self.app.current_page()
            if games:
                labels, errors = install_files(self.gui, games)
                if labels:
                    self.select(labels[0])
                    self.library.update(labels)
                if errors:
                    return self.warn('\n'.join(errors[:5]))
                if len(labels) > 1:
                    messagebox.showinfo(TITLE, L('已识别以下游戏，可在右上角切换。',
                                               'Games added. Switch games at the top right.')+'\n'+'\n'.join(labels),
                                        parent=self.root)
            if saves:
                if page is self.ids:
                    return self.warn(L('表里 ID 使用新游戏。请先选择野生、定点或孵蛋页。',
                                       'Trainer ID starts a new game. Choose Wild, Static or Breeding for a save.'))
                if not self.rom(page):
                    return self.warn(L('请先拖入对应游戏，或把 .gba 和 .sav 一起拖进来。',
                                       'Drop the matching game first or drop the game and save together.'))
                self.import_save(page, saves[0], True)
        finally:
            self.handling = False

    def can_replace_save(self):
        if self.eggs.active() or open_session()[0]:
            self.warn(L('请先在游戏内保存并关闭当前模拟器，再更换存档。',
                        'Save and close the current game before replacing your save.'))
            return False
        return True

    def imported(self, code):
        self.results.pop(code, None)

    def import_save(self, page, path, launch):
        if self.app.any_running() or self.eggs.active() or not self.rom(page):
            return
        try:
            if path.stat().st_size not in (65536, 65552, 131072, 131088):
                raise ValueError(L('请选择有效的三代 .sav 存档。','Choose a valid Gen III .sav file.'))
            # Validate the incoming save before changing any working session.
            info = read_save(str(path))
            code = self.gui.GAMES[page.game.get()][1]
            if info['engine'] != ('frlg' if code[:3] in ('BPR', 'BPG') else 'rse'):
                raise ValueError(L('存档与当前游戏系列不匹配。','Save and game series do not match.'))
            # Do not ask to close a game on cancelled or invalid imports.
            if not getattr(self, 'confirm_game_change', self.can_replace_save)():
                return
            if page is self.eggs:
                if not page.import_file(str(path)):
                    raise ValueError(page.out.last_error or L('无法导入存档，请检查游戏版本、存档和亲代信息。','Check the game version, save and parents.'))
            elif not page.choose_save(str(path)):
                return
        except (ValueError, OSError) as exc:
            return self.warn(str(exc))
        except (KeyError, IndexError):
            return self.warn(L('存档数据不完整。', 'Incomplete save data.'))
        if launch:
            page.start('manual')

    def export(self, page, *, choose=False):
        return save_export.export(self, page, choose=choose)

    def completed(self, page, code):
        game_code = self.gui.GAMES[page.game.get()][1]
        if page.mode in ('manual', 'capture', 'run'):
            self.results.pop(game_code, None)
        if page.mode == 'run' and not code and getattr(page, 'hit', False):
            target = save_export.as_target(getattr(page.tools, 'selected', None))
            if target:
                self.results[game_code] = target
