"""Adapt the shared JP and US sources for the Windows mGBA player."""
from pathlib import Path


def block(text, start, end, replacement):
    a = text.index(start)
    b = text.index(end, a)
    return text[:a]+replacement+text[b:]

def adapt(name, t):
    t=t.replace('vba-rr.exe','pilot-mgba.exe').replace("'lua5.1.dll', 'lua51.dll'","'mgba_libretro.dll'").replace("'lua5.1.dll','lua51.dll'","'mgba_libretro.dll'")
    if name.endswith('/emulator/launcher.py'):
        # The native player accepts UTF-16. Starting it via an 8.3 alias makes
        # Toolhelp report PILOT-~n.EXE and leaves the positioning window alive.
        # Recognize both names on upgrade. main.kill_stale_emulators still
        # verifies the full, expanded executable path before closing anything.
        t=block(t,'            rom_path = os.path.join(short_path(', '        finally:\n            kernel.SetDllDirectoryW', '''            self.proc = self._spawn([os.path.abspath(self.exe), os.path.abspath(self.rom)])
''')
        t=t.replace('    snapshot = win(','''    from app_paths import short_path
    player = os.path.join(os.path.dirname(__file__), 'vba-rr', 'pilot-mgba.exe')
    names = {'pilot-mgba.exe', os.path.basename(short_path(player)).lower()}
    snapshot = win(''',1)
        t=t.replace("entry.name.lower() == 'pilot-mgba.exe'", "entry.name.lower() in names")
        t=t.replace('        if self.background:\n            return HiddenProcess', '''        if self.helper:
            # Parallel ID probes may read the same save but must never write it.
            self.env = dict(self.env or os.environ, PILOT_MGBA_READ_ONLY="1")
        if self.background:
            return HiddenProcess''')
        t=t.replace('        raise RuntimeError("VBA-RR main window did not appear")', '''        if self.proc.poll() == 10:
            raise RuntimeError("存档正在被另一个 mGBA 窗口使用。请先在原窗口中保存并关闭，再重试。")
        raise RuntimeError("mGBA main window did not appear")''')
        assert 'entry.name.lower() in names' in t and 'PILOT_MGBA_READ_ONLY' in t
        t=block(t,'def _main_window(pid):','def menu_command(','''def _main_window(pid):
    cls = ctypes.create_unicode_buffer(128)
    for h in _windows(pid):
        if u.GetClassNameW(h, cls, len(cls)) and cls.value == "ShinyPilotMgba":
            return h


''')
        t=block(t,'        before = set(_windows(self.proc.pid))','    stop_wild_bridge =', '''        if not runtime or _main_window(self.proc.pid) != self.main:
            raise RuntimeError("找不到 mGBA 游戏窗口或连接目录。")
        if not u.PostMessageW(self.main, WM_COMMAND, 40467, 0):
            raise ctypes.WinError()

    def stop_hunt_bridge(self):
        return bool(self.proc and _main_window(self.proc.pid) == self.main and
                    u.PostMessageW(self.main, WM_COMMAND, 40468, 0))

''')
        t=block(t,'        u.GetMenu.restype = W.HMENU\n        u.GetMenuState.argtypes', '        if u.IsIconic(hwnd):','''        if _main_window(pid) != hwnd:
            return False
''')
    elif name.endswith('/main.py'):
        # Starter, static and wild/fishing runners all consume the ready slot
        # inside the player's original window. Initial boot is unchanged.
        assert t.count('v, c = launch(a.rom)') == 3
        t=t.replace('def launch(rom, sav=None):','from pilot_session import resume_game\n\n\ndef launch(rom, sav=None):')
        t=t.replace('v, c = launch(a.rom)', 'v, c = resume_game(a.rom, launch) if (a.ready_id or a.target_wait is not None) else launch(a.rom)')
    elif name.endswith('/automation/manual_session.py'):
        # Keep the exact import (including an optional RTC trailer) separate
        # from the normalized emulator input and the writable battery.
        assert t.count('    if len(data) in (0x20000 + 16, 0x10000 + 16):') == 1
        t=t.replace('    if len(data) in (0x20000 + 16, 0x10000 + 16):','''    raw_import = data
    if len(data) in (0x20000 + 16, 0x10000 + 16):''')
        t=t.replace('    os.replace(temp, target)', '''    with open(target + '.original.tmp', 'wb') as f:
        f.write(raw_import)
    os.replace(target + '.original.tmp', target + '.original')
    os.replace(temp, target)''')
        assert "f.write(raw_import)" in t
    elif name=='quick_flow.py':
        t=t.replace('        app.flow = self','''        app.flow = self
        from pilot_save_ui import install_save_ui
        install_save_ui(self)''')
    elif name.endswith('/worker_control.py'):
        t=t.replace("p.attached = ('--capture-current' in args", "p.attached = ('--ready-id' in args or '--capture-current' in args")
        assert "p.attached = ('--ready-id'" in t
    elif name.endswith('/emulator/controller.py'):
        t=block(t,'    def set_fast(', '    def call(','''    def set_fast(self, fast):
        # The native loop uses real-time pacing only during manual control.
        self._fast = fast

''')
    elif name.endswith('lua_bridge.lua'):
        t=t.replace('      emu.pause()\n      savestate.load(st)','      emu.pause(true, q.request)\n      savestate.load(st)')
        t=t.replace('\n  step()\n  n = n + 1','\n  emu.idle(passive)\n  n = n + 1')
        t=t.replace('handlers.RESTARTGAME = function()', '''handlers.RESTARTGAME = function(a)
  local minute = a[1]=="next" and emu.clock(true) or 0''')
        t=t.replace('  return true,"trace=" .. table.concat(tr,",")','  emu.clock(false)\n  return true,"trace=" .. table.concat(tr,",") .. "\\nminute=" .. tostring(minute)')
        assert 'emu.clock(false)' in t and 'emu.idle(passive)' in t and 'emu.pause(true' in t
    elif name.endswith('/static_reseed.py'):
        t=t.replace('raw=c.call("RESTARTGAME")["trace"]','''rs=r.code.startswith(("AXV","AXP"))
    raw=(c.call("RESTARTGAME","next") if rs else c.call("RESTARTGAME"))["trace"]''')
        t=t.replace('x==advance(0,4)','x in (advance(0,3),advance(0,4))')
        t=block(t,'                wait=62-', '            elif duplicates>15:', '''                S.say(L("[重启] 该种子已搜索，跳到下一个模拟分钟。","Duplicate seed. Trying next emulated minute."))
''')
        assert '"RESTARTGAME","next"' in t
    elif name.endswith('/gui.py'):
        t=t.replace('L("一键导出", "Quick export"), self.export_save, "link"', 'L("一键导出存档", "Export save"), self.export_save, "primary"')
        t=t.replace('重启会丢失未保存的进度。','重启会丢失未保存的进度。红蓝宝石每次重启时临时推进模拟时钟一分钟。')
        t=t.replace('        self.tools.insert(i,r)','        self.tools.insert(i,r)\n        if i==0: self.next_target_check=0')
    if name.endswith('.py'):
        t=t.replace("VBA-RR","mGBA").replace(' VBA，',' mGBA，').replace('VBA 游戏','mGBA 游戏')
        t=t.replace('Ctrl+P','P').replace('请在本次 Lua 窗口点「停止」','请在模拟器点「游戏 → 停止自动操作」')
        t=t.replace('请在 Lua 窗口点停止','请在模拟器点「游戏 → 停止自动操作」').replace('请先在 Lua 窗口点击停止','请在模拟器点「游戏 → 停止自动操作」')
        t=t.replace('请停止本次 Lua','请点「游戏 → 停止自动操作」').replace('请勿点击Lua窗口的Run/Restart；','')
        t=t.replace('Lua 窗口','mGBA 窗口').replace('Click Stop in this Lua window','Choose Stop automation in the Game menu')
        compile(t,name,'exec')
    return t

def stage(paths, core, output):
    out = {}
    for name,src in paths.items():
        if '/emulator/vba-rr/' in name: continue
        if not name.startswith("runtime/") and name.endswith(('.py','.lua')):
            old=src.read_text('utf-8-sig')
            new=adapt(name,old)
            if new != old:
                src=output/'generated'/name
                src.parent.mkdir(parents=True,exist_ok=True)
                src.write_text(new,encoding='utf8')
        out[name]=src
    out['pilot_save_ui.py']=Path(__file__).with_name('save_ui.py')
    for region in ('jp','us'):
        out[region+'/pilot_session.py']=Path(__file__).with_name('session.py')
        for name in ('mgba_libretro.dll','pilot-mgba.exe'):
            out[region+'/emulator/vba-rr/'+name]=core/name
    notices = Path(__file__).resolve().parents[1] / 'licenses'
    for item in ('MPL-2.0.txt', 'LGPL-2.1.txt', 'GPL-2.0.txt', 'Lua-5.1.5.txt',
                 'inih-BSD-3-Clause.txt', 'Windows-mGBA.txt', 'mgba-windows.txt'):
        out['licenses/' + item] = notices / item
    if 'runtime/python312.dll' in out:
        out['licenses/OpenSSL-3.5.9.txt'] = notices / 'OpenSSL-3.5.9.txt'
    return out
