"""Local run history, on-demand viewer and shareable, allowlisted diagnostics."""
from collections import deque
from pathlib import Path
import os
import re
import tkinter as tk
from tkinter import messagebox

from app_paths import ROOT
from i18n import L


def _advice(page, step, reason, code):
    """Offer the next useful action even when a worker returned only an exit status."""
    text = reason.lower()
    if any(word in text for word in ('超时', 'timeout', 'timed out', '断开', '连接断', '未连接', 'disconnect', '连接模拟器')):
        return L('模拟器连接中断', 'Emulator connection lost'), L(
            '确认模拟器没有暂停，关掉弹窗。若仍然无法连接，先保存进度，再重新打开游戏。',
            'Unpause the emulator and close any dialogs. If needed, save your progress and reopen the game.')
    if any(word in text for word in ('存档不匹配', '存档已变化', 'save changed', 'save does not match', 'save has changed')):
        return L('存档已变化', 'Save changed'), L(
            '检查游戏版本，重新导入对应的 .sav 存档，再读取当前位置。',
            'Check the selected game, import its matching .sav, then read the position again.')
    if step in ('manual', 'open'):
        return L('游戏没有打开', 'Game did not open'), L(
            '检查游戏和存档是否匹配，关闭模拟器弹窗后重新导入存档。',
            'Check the game and save match, close any emulator dialogs, then reimport your save.')
    if step == 'ids':
        return L('表里 ID 刷取中断', 'ID generation interrupted'), L(
            '检查游戏版本、目标 ID 和姓名设置，关闭模拟器弹窗后再开始。',
            'Check the game, target IDs and name. Close any emulator dialogs and start again.')
    if step in ('generate', 'pickup', 'resume', 'breed'):
        return L('孵蛋任务未完成', 'Breeding task incomplete'), L(
            '确认队伍有空位，按孵蛋站位图站好，关闭游戏菜单后重新读取当前位置。',
            'Keep a free party slot. Follow the breeding guide, close the in-game menus and read the position again.')
    if step == 'run':
        if code == 2 and ('搜索范围内没有命中' in text or 'no hit in this range' in text):
            return L('候选已全部检查', 'All candidates checked'), L(
                '可以在当前位置扩大搜索范围或放宽个体值条件，再点「按条件重新筛选」。',
                'Increase the frame range or loosen the IV filters and search again from this position.')
        return (L('未命中选中的目标', 'Target missed') if code == 2 else L('刷取未完成', 'Hunt incomplete')), L(
            '检查游戏画面和站位，再点击「读取当前位置」，选一个新目标。',
            'Check your position, click Read current position and select a new target.')
    if step == 'search':
        return L('筛选未完成', 'Search incomplete'), L(
            '检查筛选条件。移动过位置时，请先重新读取当前位置。',
            'Check the filters. If you moved, read the position again.')
    title = L('未能读取当前位置', 'Could not read position')
    if hasattr(page, 'target_key'):
        return title, L('按所选宝可梦的站位说明停好，再点「读取当前位置」。',
                        'Follow the positioning guide for the selected Pokémon, then click Read current position.')
    if page.method.get() == 'fish':
        return title, L('将钓竿登记到 SELECT，面朝水面，先别甩竿，再点「读取当前位置」。',
                        'Register the rod to SELECT and face the water. Read the position without casting.')
    return title, L('在可遇敌的地方打开队伍，将光标停在「甜甜香气」上，不按 A，再点「读取当前位置」。',
                    'Open the party menu in an encounter area. Highlight Sweet Scent without pressing A, then read the position.')


class RunLog:
    """One bounded buffer per tab. The inline text area follows new entries only while scrolled to the end."""
    LIMIT = 2000

    def __init__(self, owner, view):
        self.owner = owner
        self.view = view
        self.view.configure(state='disabled')
        self.entries = deque(maxlen=self.LIMIT)
        self.step = ''
        self.game_code = None
        self.issue = ''
        self.last_error = ''
        self.exit_code = None
        self.running = False

    def attach(self, flow, label):
        self.flow, self.label = flow, label

    def begin(self, step):
        self.step = step
        if hasattr(self, 'flow'):
            self.game_code = self.flow.gui.GAMES[self.owner.game.get()][1] if step else None
        self.running = True
        self.issue = self.last_error = ''
        self.exit_code = None

    def end(self, code=0):
        self.running = False
        self.exit_code = code

    def clear(self):
        self.entries.clear()
        self.begin('')
        self.end(None)
        if self.view:
            self.view.configure(state='normal')
            self.view.delete('1.0', 'end')
            self.view.configure(state='disabled')

    def get(self, start='1.0', end='end'):
        return ''.join(text for text, tag in self.entries)

    def append(self, text, tag=None):
        if tag == 'err' and text.strip():
            self.last_error = text.strip()
        self.entries.append((text, tag))
        if self.view:
            t = self.view
            follow = t.yview()[1] >= .999
            t.configure(state='normal')
            t.insert('end', text, tag or ())
            lines = int(t.index('end-1c').split('.')[0])
            if lines > self.LIMIT + 500:
                t.delete('1.0', f'{lines-self.LIMIT}.0')
            if follow:
                t.see('end')
            t.configure(state='disabled')

    def failed(self, step, reason='', code=1):
        self.end(code)
        reason = (reason or self.last_error).strip()
        self.issue, action = _advice(self.owner, step, reason, code)
        detail = re.sub(r'^\[(错误|失败|Error|Failed)\]\s*', '', reason)
        detail = detail.replace('（详情见日志）', '').replace('详情已写入日志。', '')
        detail = detail.replace(' (see the log for details)', '').replace(' Details are in the log.', '')
        # A Python traceback or command line belongs only in the local viewer.
        if re.search(r'Traceback|File "|Exception:|[A-Za-z]:[\\/]|--\w+|(?:Error|Exception)\b:', detail):
            detail = ''
        if len(detail) > 420:
            detail = detail[:418] + '…'
        if detail and detail != action:
            action = detail + '\n\n' + action
        self.append(self.issue + '\n', 'err')
        messagebox.showerror(self.issue, action, parent=self.owner.status.winfo_toplevel())
        return self.issue

    def report(self):
        """Only include known UI fields. Do not paste log lines, file names, paths or player IDs."""
        page, flow = self.owner, self.flow
        game = flow.gui.GAMES.get(page.game.get())
        game_code = self.game_code or (game[1] if game else '—')
        status = L('进行中', 'In progress') if self.running else (
            L('已停止', 'Stopped') if self.exit_code == 'stop' else
            L('未开始', 'Not started') if self.exit_code is None else
            L('已完成', 'Completed') if self.exit_code == 0 else L('未完成', 'Incomplete'))
        fields = [f'Shiny Pilot 0.0.5 · {flow.region.upper()} · {game_code}', self.label]
        if page is flow.app:
            fields.append(page.method_name())
        if page is flow.static and page.target_key:
            fields.append(page.target_key)
        if page is not flow.ids:
            fields.append(L('仅闪光', 'Shiny only') if page.shiny.get() else L('不限闪光', 'Any shininess'))
            fields.append(L('表格行数 ', 'Rows ') + str(len(page.tree.get_children())))
        stages = {
            'manual': L('打开游戏', 'Open game'), 'open': L('打开游戏', 'Open game'),
            'capture': L('读取当前位置', 'Read position'), 'search': L('筛选目标', 'Filter targets'),
            'run': L('刷选中目标', 'Hunt selected target'), 'resume': L('恢复上次位置', 'Restore position'),
            'generate': L('生蛋', 'Generate egg'), 'pickup': L('领蛋', 'Collect egg'),
            'ids': L('生成存档', 'Generate save'),
        }
        if self.step in stages:
            fields.append(L('阶段 ', 'Step ') + stages[self.step])
        fields.append(status)
        if isinstance(self.exit_code, int):
            fields.append(L('返回码 ', 'Exit code ') + str(self.exit_code))
        if self.issue:
            fields.append(self.issue)
        return '\n'.join(fields)

    def copy(self):
        root = self.flow.root
        parent = root
        try:
            report = self.report()
            root.clipboard_clear()
            root.clipboard_append(report)
        except tk.TclError:
            messagebox.showwarning('Shiny Pilot', L('剪贴板正被占用，请稍后重试。',
                                   'Clipboard unavailable. Try again shortly.'), parent=parent)
            return
        messagebox.showinfo(L('已复制诊断信息', 'Diagnostics copied'), report, parent=parent)


class IdSave:
    """Track the last verified Trainer ID save for the shared export button."""
    def __init__(self, owner):
        self.owner = owner
        self.reset()

    def reset(self):
        self.path = self.verified = None

    begin = reset

    def receive(self, name):
        if isinstance(name, str) and Path(name).name == name and name.lower().endswith('.sav'):
            self.path = Path(ROOT) / 'output' / name

    def finish(self, result):
        if result or not self.path:
            self.reset()
            return
        import hashlib
        try:
            self.verified = hashlib.sha256(self.path.read_bytes()).digest()
        except OSError as exc:
            self.owner.log(str(exc) + "\n", "err")
            self.reset()
            return
        self.owner.log(L("存档已生成，可点击「一键导出」。", "Save created. Click Quick export.") + "\n", "ok")
