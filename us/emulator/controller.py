"""Python side of the file-based bridge to emulator/lua_bridge.lua."""
import ctypes
import os
import time
from i18n import L  # noqa: E402

BASE = os.environ.get("GBA_AGENT_IPC_BASE") or os.path.join(os.environ.get("LOCALAPPDATA", "C:\\"), "shiny-pilot-frlg-us")
IPC = os.path.join(BASE, "ipc")
os.makedirs(IPC, exist_ok=True)


class BridgeError(RuntimeError):
    pass


_lock_handle = None
worker_token = ""


def acquire_run_lock():
    """Allow only one automation run at a time (they would share the emulator
    and the IPC files). The OS releases the lock if the process dies."""
    global _lock_handle
    import msvcrt
    f = open(os.path.join(BASE, "run.lock"), "a+")
    try:
        msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        f.close()
        return False
    _lock_handle = f
    with open(os.path.join(BASE, "run.owner"), "w", encoding="ascii") as owner:
        owner.write(worker_token)
    return True


class Controller:
    def __init__(self, timeout=30.0, ipc=None):
        self.timeout = timeout
        self.seq = 0
        self.ipc = ipc or IPC       # a helper emulator has its own IPC folder
        os.makedirs(self.ipc, exist_ok=True)
        self.cmd = os.path.join(self.ipc, "cmd.txt")
        self.resp = os.path.join(self.ipc, "resp.txt")

    def reset_ipc(self):
        for n in ("cmd.txt", "cmd.tmp", "resp.txt", "resp.tmp", "status.txt", 'bridge_instance.txt', 'progress.txt',
                  'abort.txt'):
            self._remove(os.path.join(self.ipc, n))

    @staticmethod
    def _remove(path, tries=200):
        """Delete a file, retrying while Windows reports it in use (the Lua
        side may be writing/renaming it at that moment)."""
        for _ in range(tries):
            try:
                os.remove(path)
                return
            except FileNotFoundError:
                return
            except PermissionError:
                time.sleep(0.01)
        raise BridgeError(L(f"{path} 一直被占用：是否同时开了两个乱数任务？", f"{path} stays locked: are two RNG tasks running at the same time?"))

    def _emulator_alive(self):
        """False only when <ipc>/vba.pid names a process that no longer exists."""
        try:
            with open(os.path.join(self.ipc, "vba.pid")) as f:
                pid = int(f.read().strip())
        except (OSError, ValueError):
            return True
        k = ctypes.windll.kernel32
        h = k.OpenProcess(0x1000, False, pid)          # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return ctypes.GetLastError() == 5            # access denied: it exists
        code = ctypes.c_ulong()
        k.GetExitCodeProcess(h, ctypes.byref(code))
        k.CloseHandle(h)
        return code.value == 259                         # STILL_ACTIVE

    # Speed: the emulator runs at normal 1x speed while the player watches or
    # plays (opening the game, walking to the target, the result handed back)
    # and uncapped (~14x) only while hunting. Hunting always starts by loading
    # a savestate (or the TID scan); handing the game back is PAUSE / QUIT.
    FAST_VERBS = {"LOAD", "TIDSCAN"}
    NORMAL_VERBS = {"PAUSE", "QUIT"}
    _fast = None                  # unknown until measured

    def set_fast(self, fast):
        """Switch VBA-RR's 同步模拟器速度 so the emulator runs uncapped (True)
        or at 1x (False). Best effort: never raises."""
        try:
            if self._fast is None:
                self._fast = False     # no recursion through call() below
                t0 = time.time()
                self.call("INPUTS", "_:12", timeout=2)
                self._fast = time.time() - t0 < 0.12       # 12 frames at 1x = 0.2 s
            if self._fast != fast:
                from emulator.launcher import menu_command, MENU_SYNC_SPEED
                if menu_command(self.ipc, MENU_SYNC_SPEED):
                    self._fast = fast
        except Exception:
            self._fast = None

    def call(self, verb, *args, timeout=None):
        if verb == "PAUSE" and getattr(self, "wild_handoff", False):
            # Lua must not resume its input loop when the user unpauses.
            verb = "RELEASE ; PASS 1 ; PAUSE ; QUIT"
        verbs = {part.split()[0] for part in " ".join([verb] + [str(a) for a in args]).split(";") if part.split()}
        if verbs & self.NORMAL_VERBS:
            self.set_fast(False)
        elif verbs & self.FAST_VERBS:
            self.set_fast(True)
        self.seq += 1
        sid = str(self.seq)
        def read_text(name):
            try:
                with open(os.path.join(self.ipc, name), encoding='ascii') as f:
                    return f.read().strip()
            except (OSError, UnicodeError):
                return ''
        instance = read_text('bridge_instance.txt')
        progress_due = 0
        last_progress = ''
        last_progress_t = time.time()
        self._remove(self.resp)
        tmp = self.cmd + ".tmp"
        with open(tmp, "w", encoding="ascii") as f:
            f.write(" ".join([sid, verb] + [str(a) for a in args]) + "\n")
        os.replace(tmp, self.cmd)
        t0 = time.time()
        limit = timeout or self.timeout
        deadline = t0 + limit
        while time.time() < deadline:
            if time.time() >= progress_due:
                current = read_text('bridge_instance.txt')
                if instance and current and current != instance:
                    raise BridgeError(L('Lua桥接脚本在执行途中被重新启动，当前等待已中断。请勿点击Lua窗口的Run/Restart；重新选择目标执行。', 'The Lua bridge script was restarted during the run, so the current wait was interrupted. Do not click Run/Restart in the Lua window; pick the target again to run it.'))
                if getattr(self,"pause_token","") or getattr(self,"disk_key",None):
                    import hunt_flow
                    if hunt_flow.service(self):
                        last_progress_t = time.time()
                        deadline = max(deadline, last_progress_t + 90)
                progress = read_text('progress.txt').split()
                if len(progress) == 3 and progress[0] == sid and progress != last_progress:
                    if getattr(self, 'on_progress', None):
                        self.on_progress(int(progress[1]), int(progress[2]))
                    elif 'TRACEFILE' in verb:
                        # long seed recordings (minutes): show they are moving
                        print(L('[录制] 已录制 %s / %s 帧，请勿操作模拟器', '[Recording] Recorded %s / %s frames; do not touch the emulator') % tuple(progress[1:]), flush=True)
                    elif 'PRESSAT' in verb:
                        print(L('[等待] 已推进 %s / %s 帧（等待上限），请勿操作模拟器或重启Lua脚本', '[Waiting] Advanced %s / %s frames (wait limit), do not touch the emulator or restart the Lua script') % tuple(progress[1:]), flush=True)
                    last_progress = progress
                    last_progress_t = time.time()
                    # still advancing (a slow PC): don't time out a long wait
                    deadline = max(deadline, time.time() + 60)
                elif last_progress and time.time() - last_progress_t > 120:
                    raise BridgeError(L(f"{verb}: 模拟器 2 分钟没有推进（可能被关闭、暂停或卡住），已停止等待", f"{verb}: the emulator has not advanced for 2 minutes (closed, paused or stuck); stopped waiting"))
                if time.time() - t0 > 5 and not self._emulator_alive():
                    raise BridgeError(L(f"{verb}: 模拟器已经关闭，等待中断", f"{verb}: the emulator has closed; the wait was interrupted"))
                progress_due = time.time() + (0.12 if getattr(self,"pause_token","") else 1)
            if os.path.exists(self.resp):
                try:
                    with open(self.resp, "r", encoding="latin-1") as f:
                        text = f.read()
                except PermissionError:
                    time.sleep(0.01)
                    continue
                head, _, body = text.partition("\n")
                rid, _, status = head.partition(" ")
                if rid != sid:
                    time.sleep(0.01)
                    continue
                self._remove(self.resp)
                if status != "OK":
                    raise BridgeError(f"{verb} failed: {body.strip()}")
                return parse_kv(body)
            time.sleep(0.005)
        raise BridgeError(f"{verb}: no response within {limit}s (is lua_bridge.lua running?)")

    def chain(self, *cmds, timeout=None, fast=False):
        import hunt_flow
        return hunt_flow.chain(self,cmds,timeout,fast)

    def _chain(self, *cmds, timeout=None, fast=False):
        """Run several commands back-to-back inside one emulator frame loop.
        Each cmd is a string like "LOAD 2". Returns one dict per command.
        fast=True: frame skip 9 while it runs (long waits, about 2x faster),
        back to 0 afterwards."""
        fast = fast and self._frameskip(9)
        try:
            r = self.call(" ; ".join(cmds), timeout=timeout)
        finally:
            if fast:
                self._frameskip(0)
        return [parse_kv(part) for part in r["_raw"].split("\n--\n")]

    def _frameskip(self, n):
        try:
            from emulator.launcher import set_frameskip
            return set_frameskip(self.ipc, n)
        except Exception:
            return False

    def wait_ready(self, timeout=20):
        t0 = time.time()
        while time.time() - t0 < timeout:
            try:
                return self.call("PING", timeout=2)
            except BridgeError:
                pass
        raise BridgeError("bridge did not answer PING")

    # convenience wrappers ------------------------------------------------
    def read(self, addr, n):
        return bytes.fromhex(self.call("READ", f"{addr:08X}", n)["_raw"])

    def dump(self, addr, n, name):
        path = os.path.join(self.ipc, name)
        self.call("DUMP", f"{addr:08X}", n, path, timeout=120)
        with open(path, "rb") as f:
            return f.read()

    def seed(self):
        return int(self.call("SEED")["seed"], 16)

    def frames(self, n, trace=False):
        r = self.call("FRAMES", n, "trace" if trace else "", timeout=max(30, n / 30))
        if trace:
            r["trace"] = [int(x, 16) for x in r["trace"].split(",") if x]
        return r

    def inputs(self, spec, trace=False):
        total = sum(int(x.split(":")[1]) for x in spec.split(","))
        r = self.call("INPUTS", spec, "trace" if trace else "", timeout=max(30, total / 30))
        if trace:
            r["trace"] = [int(x, 16) for x in r["trace"].split(",") if x]
        return r

def parse_kv(body):
    out = {"_raw": body.strip()}
    for line in body.splitlines():
        if "=" in line:
            k, _, v = line.partition("=")
            out[k.strip()] = v.strip()
    return out
