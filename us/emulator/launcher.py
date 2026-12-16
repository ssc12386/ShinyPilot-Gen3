"""Launch VBA-RR and auto-start a Lua script through its own Lua window.

VBA-RR svn480 has no -lua command-line flag, so we open the Lua window
(menu id 40467), put the script path into its path box and press Run, using
plain Win32 messages (no mouse clicks, no screen coordinates).
"""
import ctypes
import ctypes.wintypes as W
import os
import subprocess
import time

u = ctypes.windll.user32
WM_COMMAND, WM_SETTEXT, WM_GETTEXT, WM_GETTEXTLENGTH, BM_CLICK = 0x111, 0x0C, 0x0D, 0x0E, 0xF5
MENU_NEW_LUA_WINDOW = 40467
MENU_FRAMESKIP_0 = 40350      # 设置/速度/跳帧/0 … 9 = 40350 … 40359


MENU_SYNC_SPEED = 40017      # 设置/速度/同步模拟器速度 (a toggle: on = normal 1x speed)


def running_vba_pids():
    """Find VBA candidates without depending on newer PowerShell cmdlets.

    The caller must still compare full paths. close_for_relaunch also rechecks
    the image on the open handle before sending a normal window close.
    """
    from worker_control import win, close

    class ProcessEntry(ctypes.Structure):
        _fields_ = [
            ("size", W.DWORD), ("usage", W.DWORD), ("pid", W.DWORD),
            ("heap", ctypes.c_size_t), ("module", W.DWORD), ("threads", W.DWORD),
            ("parent", W.DWORD), ("priority", W.LONG), ("flags", W.DWORD),
            ("name", W.WCHAR * 260),
        ]

    snapshot = win('CreateToolhelp32Snapshot', W.HANDLE, W.DWORD, W.DWORD)
    # These functions are reused across calls. Use a stable argtype instead of
    # retaining pointers to a previous call's local ProcessEntry class.
    first = win('Process32FirstW', W.BOOL, W.HANDLE, W.LPVOID)
    following = win('Process32NextW', W.BOOL, W.HANDLE, W.LPVOID)
    handle = snapshot(0x2, 0)  # TH32CS_SNAPPROCESS
    if handle == W.HANDLE(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        entry = ProcessEntry()
        entry.size = ctypes.sizeof(entry)
        pids = []
        present = first(handle, ctypes.byref(entry))
        while present:
            if entry.name.lower() == 'vba-rr.exe':
                pids.append(entry.pid)
            present = following(handle, ctypes.byref(entry))
        error = ctypes.get_last_error()
        if error != 18:  # ERROR_NO_MORE_FILES
            raise ctypes.WinError(error)
        return pids
    finally:
        close(handle)


def close_for_relaunch(pid, expected_exe):
    """Only a normal VBA exit saves the keyboard profile accepted in its UI.
    Wait for *this* process to flush vba.ini before the next launcher reads it.
    """
    import _winapi
    from app_paths import canonical_path
    from i18n import L
    from worker_control import win

    try:
        # SYNCHRONIZE | PROCESS_QUERY_LIMITED_INFORMATION, no terminate rights.
        handle = _winapi.OpenProcess(0x101000, False, pid)
    except OSError as exc:
        if exc.winerror == 87:  # exited between enumeration and OpenProcess
            return
        raise

    def exited(timeout=0):
        return _winapi.WaitForSingleObject(handle, timeout) == _winapi.WAIT_OBJECT_0

    try:
        if exited():
            return
        query = win('QueryFullProcessImageNameW', W.BOOL, W.HANDLE, W.DWORD, W.LPWSTR, W.LPDWORD)
        path = ctypes.create_unicode_buffer(32768)
        length = W.DWORD(len(path))
        if not query(handle, 0, path, ctypes.byref(length)):
            if exited():
                return
            raise OSError(L("无法确认 VBA 的路径，请手动关闭本工具的 VBA 后重试。",
                            "Cannot verify the VBA path. Close this tool's VBA window and retry."))
        if canonical_path(path.value) != expected_exe:
            return  # another executable now owns the enumerated PID

        main = _main_window(pid)
        if main and not u.IsWindowEnabled(main):
            raise OSError(L("请先在 VBA 中确认键位设置或关闭弹窗，再重试。",
                            "Confirm your key settings or close the open VBA dialog, then retry."))
        owner = W.DWORD()
        if main:
            u.GetWindowThreadProcessId(main, ctypes.byref(owner))
            if owner.value == pid and not exited():
                u.PostMessageW(main, 0x0010, 0, 0)  # WM_CLOSE, just like clicking X
        # A user may already have closed the window. Never kill a busy VBA
        # or let a second copy start while the previous one is writing.
        if not exited(6000):
            raise OSError(L("VBA 还没有退出。请正常关闭本工具的 VBA 窗口后重试，以保留键位设置。",
                            "VBA is still open. Close this tool's VBA window normally to save your key settings, then retry."))
    finally:
        _winapi.CloseHandle(handle)


def _main_window(pid):
    """Identify VBA's game window, excluding its Lua and settings dialogs."""
    u.GetMenu.restype = W.HMENU
    u.GetMenuState.argtypes = [W.HMENU, W.UINT, W.UINT]
    for h in _windows(pid):
        menu = u.GetMenu(h)
        if menu and u.GetMenuState(menu, MENU_FRAMESKIP_0 + 9, 0) & 0xFFFFFFFF != 0xFFFFFFFF:
            return h
    return None


def menu_command(ipc, item):
    """Send one menu command to the running emulator's main window (found
    from <ipc>/vba.pid). Returns False if the emulator was not found."""
    try:
        with open(os.path.join(ipc, "vba.pid")) as f:
            pid = int(f.read().strip())
    except (OSError, ValueError):
        return False
    main = _main_window(pid)
    if not main:
        return False
    if MENU_FRAMESKIP_0 <= item <= MENU_FRAMESKIP_0 + 9:
        # Only wait for the numeric setting to be applied. Posting the same
        # value on timeout is safe. Never retry a toggle (synchronize).
        result = ctypes.c_size_t()
        if u.SendMessageTimeoutW(main, WM_COMMAND, item, 0, 0x2, 300, ctypes.byref(result)):
            return True
    if not u.PostMessageW(main, WM_COMMAND, item, 0):
        return False
    # the emulator handles menu commands only between commands (not inside
    # a frame loop): give it a moment before the wait starts
    time.sleep(0.3)
    return True


def set_frameskip(ipc, n):
    """Switch the running emulator's frame skip through its menu. Skipping
    the drawing of 9 of 10 frames roughly doubles the speed of long waits
    (measured 820 → 1540 frames/s); emulation itself is unchanged."""
    return menu_command(ipc, MENU_FRAMESKIP_0 + max(0, min(9, n)))
ID_PATH_EDIT, ID_RUN, ID_STOP, ID_CONSOLE = 1285, 1362, 1363, 1364
ENUMPROC = ctypes.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)
k32 = ctypes.windll.kernel32
u.CreateDesktopW.restype = W.HANDLE
u.OpenDesktopW.restype = W.HANDLE

# Background mode (tests / surveys, GBA_AGENT_BACKGROUND=1): the emulator runs
# on a separate, invisible Windows desktop. Its windows never appear on the
# person's screen and can never take the keyboard focus; it is still driven the
# same way (Lua bridge files + window messages to its own Lua window).
HIDDEN_DESKTOP = "ShinyPilotUSHidden"
_hidden_desk = None


def hidden_desktop():
    global _hidden_desk
    if _hidden_desk is None:
        h = u.OpenDesktopW(HIDDEN_DESKTOP, 0, False, 0x10000000)
        _hidden_desk = h or u.CreateDesktopW(HIDDEN_DESKTOP, None, None, 0, 0x10000000, None)
    return _hidden_desk


def _windows(pid):
    out = []

    def cb(h, _):
        p = W.DWORD()
        u.GetWindowThreadProcessId(h, ctypes.byref(p))
        if p.value == pid and u.IsWindowVisible(h):
            out.append(h)
        return True
    u.EnumWindows(ENUMPROC(cb), 0)
    # a later process (e.g. capture_current) looking for an emulator another
    # process started in background mode must open the hidden desktop itself
    if not out and (_hidden_desk or os.environ.get("GBA_AGENT_BACKGROUND") == "1"):
        u.EnumDesktopWindows(hidden_desktop(), ENUMPROC(cb), 0)
    return out


class _STARTUPINFO(ctypes.Structure):
    _fields_ = [("cb", W.DWORD), ("lpReserved", W.LPWSTR), ("lpDesktop", W.LPWSTR), ("lpTitle", W.LPWSTR),
                ("dwX", W.DWORD), ("dwY", W.DWORD), ("dwXSize", W.DWORD), ("dwYSize", W.DWORD),
                ("dwXCountChars", W.DWORD), ("dwYCountChars", W.DWORD), ("dwFillAttribute", W.DWORD),
                ("dwFlags", W.DWORD), ("wShowWindow", W.WORD), ("cbReserved2", W.WORD),
                ("lpReserved2", ctypes.c_void_p), ("hStdInput", W.HANDLE), ("hStdOutput", W.HANDLE),
                ("hStdError", W.HANDLE)]


class _PROCINFO(ctypes.Structure):
    _fields_ = [("hProcess", W.HANDLE), ("hThread", W.HANDLE), ("dwProcessId", W.DWORD), ("dwThreadId", W.DWORD)]


class HiddenProcess:
    """A process started on the hidden desktop, with the parts of the
    subprocess.Popen interface this project uses (pid, poll, wait, kill)."""

    def __init__(self, args, cwd, env=None):
        si = _STARTUPINFO()
        si.cb = ctypes.sizeof(si)
        si.lpDesktop = HIDDEN_DESKTOP
        hidden_desktop()
        pi = _PROCINFO()
        cmd = ctypes.create_unicode_buffer(subprocess.list2cmdline(args))
        block = None
        if env is not None:
            block = ctypes.create_unicode_buffer("".join(f"{k}={v}\0" for k, v in env.items()) + "\0")
        if not k32.CreateProcessW(None, cmd, None, None, False, 0x400 if block else 0,
                                  block, cwd, ctypes.byref(si), ctypes.byref(pi)):
            raise OSError(ctypes.GetLastError(), "CreateProcess on the hidden desktop failed")
        k32.CloseHandle(pi.hThread)
        self._h, self.pid, self.returncode = pi.hProcess, pi.dwProcessId, None

    def poll(self):
        if self.returncode is None:
            code = W.DWORD()
            k32.GetExitCodeProcess(self._h, ctypes.byref(code))
            if code.value != 259:               # STILL_ACTIVE
                self.returncode = code.value
        return self.returncode

    def wait(self, timeout=None):
        k32.WaitForSingleObject(self._h, 0xFFFFFFFF if timeout is None else int(timeout * 1000))
        return self.poll()

    def kill(self):
        if self.poll() is None:
            k32.TerminateProcess(self._h, 1)


def _text(h):
    n = u.SendMessageW(h, WM_GETTEXTLENGTH, 0, 0)
    buf = ctypes.create_unicode_buffer(n + 1)
    u.SendMessageW(h, WM_GETTEXT, n + 1, buf)
    return buf.value


class VbaProcess:
    def __init__(self, exe, rom, cwd, ipc_base=None):
        self.exe, self.rom, self.cwd = exe, rom, cwd
        # helper emulators get their own IPC folder (the Lua bridge reads it
        # from GBA_AGENT_IPC_BASE in its environment)
        self.ipc_base = ipc_base
        self.helper = bool(ipc_base and os.path.basename(ipc_base).startswith("helper"))
        self.env = dict(os.environ, GBA_AGENT_IPC_BASE=ipc_base) if ipc_base else None
        self.proc = None
        self.main = None
        self.luawin = None
        # background mode (tests / surveys): the emulator runs on the hidden
        # desktop, so it never shows up or takes the focus
        self.background = os.environ.get("GBA_AGENT_BACKGROUND") == "1"

    def _spawn(self, args):
        # VBA-RR stores unnamed Lua snapshots as snluaNN in the OS temp
        # folder. Isolate them just like IPC so two running ROMs cannot
        # load one another's snapshots. Only this child inherits the change.
        runtime = self.ipc_base or os.environ.get('GBA_AGENT_IPC_BASE')
        if runtime:
            scratch = os.path.join(runtime, 'vba-tmp')
            os.makedirs(scratch, exist_ok=True)
            self.env = dict(self.env or os.environ, TEMP=scratch, TMP=scratch)
        if self.background:
            return HiddenProcess(args, self.cwd, self.env)
        return subprocess.Popen(args, cwd=self.cwd, env=self.env)

    def _set_renderer(self):
        """DirectDraw (renderMethod=1) cannot create its surface on the hidden
        desktop (vba-trace.log: "Error primary CreateSurface 887600e1") and
        VBA-RR then quits; GDI (0) works there. Normal runs keep DirectDraw."""
        import re
        ini = os.path.join(os.path.dirname(self.exe), "vba.ini")
        try:
            with open(ini, "rb") as f:
                text = f.read().decode("mbcs")
            want = "renderMethod=0" if self.background or self.helper else "renderMethod=1"
            new = re.sub(r"(?m)^renderMethod=.*$", want, text)
            # normal 1x speed while the player watches or plays; the hunting
            # steps switch it off themselves (Controller.set_fast). Background
            # runs (tests) are never watched: they start uncapped.
            new = re.sub(r"(?m)^synchronize=.*$", "synchronize=0" if self.background and not os.environ.get("GBA_AGENT_TEST_1X") else "synchronize=1", new)
            if new != text:
                with open(ini, "wb") as f:
                    f.write(new.encode("mbcs"))
        except OSError:
            pass

    def start(self, timeout=10):
        from app_paths import rebase_emulator, short_path
        rebase_emulator(self.exe)
        self._set_renderer()
        kernel = ctypes.windll.kernel32
        previous = ctypes.create_unicode_buffer(32768)
        kernel.GetDllDirectoryW(len(previous), previous)
        kernel.SetDllDirectoryW(None)
        try:
            rom_path = os.path.join(short_path(os.path.dirname(self.rom)), os.path.basename(self.rom))
            exe = short_path(self.exe)
            if not (rom_path.isascii() and exe.isascii()):
                # no usable ASCII alias: VBA-RR opens the full real path (system
                # code page) but not a half-shortened one like 新建文~2
                rom_path, exe = os.path.abspath(self.rom), os.path.abspath(self.exe)
            try:
                self.proc = self._spawn([exe, rom_path])
            except OSError:
                # Some systems refuse to start a program through the ASCII alias
                # junction (WinError 649). VBA-RR is an ANSI program, so the real
                # path works whenever it fits the system code page.
                os.path.abspath(self.exe).encode('mbcs', 'strict')
                self.proc = self._spawn([os.path.abspath(self.exe), os.path.abspath(self.rom)])
        finally:
            kernel.SetDllDirectoryW(previous.value or None)
        t0 = time.time()
        while time.time() - t0 < timeout:
            self.main = _main_window(self.proc.pid)
            if self.main:
                return self
            if self.proc.poll() is not None:
                break
            time.sleep(0.2)
        raise RuntimeError("VBA-RR main window did not appear")

    def run_lua(self, script, timeout=10):
        import shutil
        runtime = self.ipc_base or os.environ.get('GBA_AGENT_IPC_BASE')
        if runtime:
            target = os.path.join(runtime, 'lua_bridge.lua')
            shutil.copy2(script, target)
            script = target
        before = set(_windows(self.proc.pid))
        existing = [h for h in before if u.GetDlgItem(h, ID_RUN)]
        if existing:
            self.luawin = existing[0]
            u.SendMessageW(u.GetDlgItem(self.luawin, ID_STOP), BM_CLICK, 0, 0)
        else:
            u.PostMessageW(self.main, WM_COMMAND, MENU_NEW_LUA_WINDOW, 0)
            t0 = time.time()
            while time.time() - t0 < timeout:
                new = [h for h in _windows(self.proc.pid) if h not in before and u.GetDlgItem(h, ID_RUN)]
                if new:
                    self.luawin = new[0]
                    break
                time.sleep(0.1)
            else:
                raise RuntimeError("Lua window did not open")
        from app_paths import short_path
        script = short_path(script)
        edit = u.GetDlgItem(self.luawin, ID_PATH_EDIT)
        self._bridge_path = os.path.abspath(script)
        u.SendMessageW(edit, WM_SETTEXT, 0, ctypes.c_wchar_p(self._bridge_path))
        time.sleep(0.2)
        u.SendMessageW(u.GetDlgItem(self.luawin, ID_RUN), BM_CLICK, 0, 0)
        return self

    def stop_hunt_bridge(self):
        """Stop this bridge once and wait for VBA to confirm the state change."""
        window = self.luawin
        script = getattr(self, "_bridge_path", None)
        if not window or not script or not self.alive():
            return False
        stop = u.GetDlgItem(window, ID_STOP)
        edit = u.GetDlgItem(window, ID_PATH_EDIT)
        if not stop or not edit:
            return False

        def same_window():
            pid = W.DWORD()
            u.GetWindowThreadProcessId(window, ctypes.byref(pid))
            return (self.alive() and pid.value == self.proc.pid and
                    self.luawin == window and self._bridge_path == script and
                    u.GetDlgItem(window, ID_STOP) == stop and
                    u.GetDlgItem(window, ID_PATH_EDIT) == edit)

        if not same_window():
            return False
        if not u.IsWindowEnabled(stop):
            return True
        path = ctypes.create_unicode_buffer(32768)
        result = ctypes.c_size_t()
        if u.SendMessageTimeoutW(edit, WM_GETTEXT, len(path), ctypes.byref(path),
                                 2, 1500, ctypes.byref(result)):
            if os.path.normcase(path.value) != os.path.normcase(script) or not same_window():
                return False
            if not u.IsWindowEnabled(stop):
                return True
            # A timeout can still mean the click is queued. Never click twice.
            u.SendMessageTimeoutW(stop, BM_CLICK, 0, 0, 2, 1500, ctypes.byref(result))

        # VBA can process Stop before its dialog disables the button.
        # Check the same controls only. Never resume the game or send keys.
        deadline = time.monotonic() + 1.0
        while same_window():
            if not u.IsWindowEnabled(stop):
                return True
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            time.sleep(min(0.025, remaining))
        return False

    stop_wild_bridge = stop_hunt_bridge  # callers built against 0.0.5

    def console(self):
        if not self.luawin:
            return ""
        return _text(u.GetDlgItem(self.luawin, ID_CONSOLE))

    def alive(self):
        return self.proc is not None and self.proc.poll() is None

    def kill(self):
        if self.alive():
            self.proc.kill()


def return_to_game(pid, hwnd):
    """Focus only the still-current VBA main window, on explicit user action."""
    from emulator.controller import IPC
    try:
        with open(os.path.join(IPC, 'vba.pid')) as f:
            if int(f.read().strip()) != pid:
                return False
        owner = W.DWORD()
        u.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if not pid or owner.value != pid or not u.IsWindowVisible(hwnd):
            return False
        u.GetMenu.restype = W.HMENU
        u.GetMenuState.argtypes = [W.HMENU, W.UINT, W.UINT]
        menu = u.GetMenu(hwnd)
        if not menu or u.GetMenuState(menu, MENU_FRAMESKIP_0+9, 0) == -1:
            return False
        if u.IsIconic(hwnd):
            u.ShowWindowAsync(hwnd, 9)  # SW_RESTORE
        return bool(u.SetForegroundWindow(hwnd))
    except (OSError, ValueError, OverflowError):
        return False
