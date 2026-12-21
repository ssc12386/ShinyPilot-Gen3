"""Keep a worker and its child processes in a private Windows job."""
import ctypes
from ctypes import wintypes as w
import os
from pathlib import Path
import subprocess
import time
import uuid

kernel = ctypes.WinDLL('kernel32', use_last_error=True)
def win(name, result, *types):
    fn = getattr(kernel, name)
    fn.argtypes, fn.restype = types, result
    return fn

create = win('CreateJobObjectW', w.HANDLE, w.LPVOID, w.LPCWSTR)
assign = win('AssignProcessToJobObject', w.BOOL, w.HANDLE, w.HANDLE)
terminate = win('TerminateJobObject', w.BOOL, w.HANDLE, w.UINT)
close = win('CloseHandle', w.BOOL, w.HANDLE)
KEY = 'SHINYPILOT_WORKER_GATE'

def enter():
    """No game or lock access before the parent has registered the process."""
    name = os.environ.pop(KEY, None)
    if not name:
        return
    gate = Path(name)
    end = time.monotonic() + 15
    while not gate.exists():
        if time.monotonic() >= end:
            raise RuntimeError('Worker startup timed out')
        time.sleep(.025)
    from emulator import controller
    controller.worker_token = gate.stem
    gate.unlink()

def spawn(args, **kw):
    job = create(None, None)
    if not job:
        raise ctypes.WinError(ctypes.get_last_error())
    gate = Path(kw['cwd'])/'logs'/(uuid.uuid4().hex+'.gate')
    gate.parent.mkdir(exist_ok=True)
    kw['env'] = dict(kw['env'], **{KEY: str(gate)})
    p = None
    try:
        p = subprocess.Popen(args, **kw)
        if not assign(job, int(p._handle)):
            raise ctypes.WinError(ctypes.get_last_error())
        p.job = job
        p.gate = gate
        p.cancelled = False
        p.attached = ('--capture-current' in args or '--attach' in args or
                      ('--static' in args and ('--reset-seed' in args or '--auto-reseed' in args)))
        gate.touch(exist_ok=False)
        return p
    except Exception:
        if p is not None and p.poll() is None:
            p.terminate()
        close(job)
        raise

def cancel(p, target=None):
    if getattr(p, 'cancelled', False) or p.poll() is not None:
        return
    p.handoff = target
    p.cancelled = True
    if getattr(p,'job',None):
        if not terminate(p.job, 1223):
            raise ctypes.WinError(ctypes.get_last_error())
    else:
        p.terminate()

def restored_phase(p, state):
    # Only a selected, still-valid prediction may survive an early search exit.
    expected = getattr(p, 'handoff', None)
    if not expected or not expected.get('ready_id'):
        return 'manual'
    if expected.get("check"):
        from automation.static_hunt import snapshot, unavailable_reason
    else:
        from automation.target_status import snapshot, unavailable_reason
    current = snapshot(state['rom'], state['code'])
    reason = unavailable_reason(expected, current)
    if reason:
        p.handoff_error = reason
        return 'manual'
    return 'ready'


def release_bridge(p):
    # Only an already open manual VBA can outlive a cancelled worker job.
    # Hold the regular lock, and verify the last owner before touching Lua.
    import msvcrt
    from emulator.controller import BASE, IPC, Controller
    with open(os.path.join(BASE,'run.lock'),'a+') as lock:
        for _ in range(40):
            try:
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
                break
            except OSError:
                time.sleep(.05)
        else:
            return False
        ipc = Path(IPC)
        handoff = getattr(p, 'handoff', None)
        owner = Path(BASE)/'run.owner'
        if not owner.exists() or owner.read_text('ascii') != p.gate.stem:
            # Never send QUIT to a newer task, or launch against its session.
            return not bool(handoff)
        if not (ipc/'bridge_instance.txt').exists():
            return not bool(handoff)
        c = Controller(timeout=2)
        if handoff:
            import json
            from automation.manual_session import SESSION
            if not Path(SESSION).exists() or not (ipc/'vba.pid').exists():
                return False
            state = json.loads(Path(SESSION).read_text('utf-8'))
            if (state.get('phase') not in ('captured', 'ready')
                    or state.get('code') != handoff.get('code')
                    or str(state.get('pid')) != (ipc/'vba.pid').read_text().strip()
                    or not c._emulator_alive()):
                return False
        c._fast = False  # skip the speed probe while an abort is pending
        c.seq = int(p.gate.stem[:7],16)+100000
        abort = ipc/'abort.txt'
        abort.touch()
        try:
            # QUIT releases all held buttons. Do not load any old save state.
            c.call('RELEASE ; PASS 1 ; QUIT',timeout=2)
        finally:
            c._remove(str(abort))
        from automation.manual_session import SESSION, save_session
        import json
        if Path(SESSION).exists() and (ipc/'vba.pid').exists():
            state=json.loads(Path(SESSION).read_text('utf-8'))
            if str(state.get('pid')) != (ipc/'vba.pid').read_text().strip():
                return not bool(handoff)
            if state.get('phase') == 'captured':
                state['phase'] = restored_phase(p, state)
                save_session(state)
            elif handoff and (state.get('phase') != 'ready' or restored_phase(p, state) != 'ready'):
                return False
        elif handoff:
            return False
        return True

def finish(p):
    p.wait()
    if not getattr(p,'job',None):
        return
    close(p.job)
    p.job = None
    try:
        if p.gate.exists():
            p.gate.unlink()
        if p.returncode and p.attached:
            p.released = release_bridge(p)
    except Exception:
        p.released = False


def command(log):
    """Start the log-based Python worker for all four tabs."""
    import sys
    return [sys.executable, '-u', str(Path(__file__).with_name('worker.py')), str(log)]
