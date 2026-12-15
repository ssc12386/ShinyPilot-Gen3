"""Writable portable data paths, independent of the launcher's working directory."""
import ctypes
import hashlib
import os
import re
import sys

FROZEN = getattr(sys, 'frozen', False)
ROOT = os.environ['GBA_RELEASE_ROOT'] if FROZEN else os.path.dirname(os.path.abspath(__file__))


def short_path(path):
    path = os.path.abspath(path)
    alias = os.environ.get('GBA_AGENT_PATH_ALIAS')
    if alias and (path == ROOT or path.startswith(ROOT + os.sep)):
        path = alias + path[len(ROOT):]
    buf = ctypes.create_unicode_buffer(32768)
    size = ctypes.windll.kernel32.GetShortPathNameW(path, buf, len(buf))
    return buf.value if 0 < size < len(buf) else path


def canonical_path(path):
    buf = ctypes.create_unicode_buffer(32768)
    size = ctypes.windll.kernel32.GetLongPathNameW(os.path.abspath(path), buf, len(buf))
    result = os.path.normcase(buf.value if 0 < size < len(buf) else os.path.abspath(path))
    alias = os.environ.get('GBA_AGENT_PATH_ALIAS')
    if alias:
        size = ctypes.windll.kernel32.GetLongPathNameW(alias, buf, len(buf))
        prefix = os.path.normcase(buf.value if 0 < size < len(buf) else alias)
        if result.startswith(prefix + os.sep):
            result = os.path.normcase(ROOT) + result[len(prefix):]
    return result


def _alias_usable(alias):
    """On some systems a junction from the IPC drive to the program drive exists
    but cannot be opened (WinError 649). Only use it when it really resolves."""
    try:
        return os.path.isfile(os.path.join(alias, 'app_paths.py')) or \
            bool(os.listdir(os.path.join(alias, 'emulator')))
    except OSError:
        return False


def _real_path_usable():
    """VBA-RR is an ANSI program: a path it can open must fit the system code page."""
    try:
        ROOT.encode('mbcs', 'strict')
        return True
    except UnicodeEncodeError:
        return False


def initialize():
    from i18n import L
    for name in ('work', 'config', 'logs', 'emulator/vba-rr/battery', 'emulator/vba-rr/save', 'emulator/vba-rr/ips'):
        os.makedirs(os.path.join(ROOT, name), exist_ok=True)
    _install_defaults()
    identity = hashlib.sha256(os.path.normcase(ROOT).encode('utf-8')).hexdigest()[:12]
    parents = [os.environ.get('GBA_AGENT_RUNTIME_PARENT'), os.environ.get('LOCALAPPDATA'),
               os.environ.get('TEMP'), os.path.join(os.environ.get('PUBLIC', r'C:\Users\Public'), 'Documents')]
    for parent in parents:
        if not parent:
            continue
        try:
            path = os.path.join(parent, 'ShinyPilotFRLGUS', identity)
            os.makedirs(path, exist_ok=True)
            path = short_path(path)
            path.encode('ascii')  # Lua bridge commands require an ASCII IPC path.
            os.makedirs(os.path.join(path, 'ipc'), exist_ok=True)
            os.environ['GBA_AGENT_IPC_BASE'] = path
            try:
                short_path(ROOT).encode('ascii')
            except UnicodeEncodeError:
                import subprocess
                alias = os.path.join(path, 'files')
                if not os.path.isdir(alias):
                    env = os.environ.copy()
                    env['GBA_ALIAS_TARGET'] = ROOT
                    env['GBA_ALIAS_LINK'] = alias
                    result = subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-Command',
                        "New-Item -ItemType Junction -Path $env:GBA_ALIAS_LINK -Target $env:GBA_ALIAS_TARGET -ErrorAction Stop | Out-Null"],
                        env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                        creationflags=subprocess.CREATE_NO_WINDOW)
                    if result.returncode and not _real_path_usable():
                        raise RuntimeError(L('无法创建兼容路径，请解压到英文目录，例如 D:\\ShinyPilotUS。', 'Cannot create a compatible path; unpack the program into a folder with an English path, e.g. D:\\ShinyPilotUS.'))
                if _alias_usable(alias):
                    os.environ['GBA_AGENT_PATH_ALIAS'] = alias
                elif not _real_path_usable():
                    raise RuntimeError(L('兼容路径不可用，且程序路径含系统不支持的字符。请解压到英文目录，例如 D:\\ShinyPilotUS。', 'The compatible path is unusable and the program path contains characters the system does not support. Unpack it into a folder with an English path, e.g. D:\\ShinyPilotUS.'))
            return path
        except (OSError, UnicodeEncodeError):
            continue
    raise RuntimeError(L('无法建立模拟器通信目录，请把程序解压到可写的英文路径，例如 D:\\ShinyPilotUS。', 'Cannot create the emulator communication folder; unpack the program into a writable English path, e.g. D:\\ShinyPilotUS.'))


def rebase_emulator(exe):
    directory = os.path.dirname(exe)
    ini = os.path.join(directory, 'vba.ini')
    with open(ini, 'rb') as f:
        text = f.read().decode('mbcs')
    for key, name in (('batteryDir', 'battery'), ('saveDir', 'save'), ('ipsDir', 'ips')):
        folder = os.path.join(directory, name)
        os.makedirs(folder, exist_ok=True)
        value = short_path(folder)
        if not value.isascii():
            value = os.path.abspath(folder)     # no ASCII alias: the full real path
        value.encode('mbcs', 'strict')
        text = re.sub(r'(?m)^' + key + r'=.*$', lambda match: key + '=' + value, text)
    text = re.sub(r'(?m)^recent\d+=.*$', lambda match: match.group().split('=')[0] + '=', text)
    with open(ini, 'wb') as f:
        f.write(text.encode('mbcs'))


def _install_defaults():
    """Seed writable settings once. Keep all local mappings and calibration changes."""
    from pathlib import Path
    root = Path(ROOT)
    for src in (root / 'defaults').iterdir():
        if src.suffix == '.json':
            dest = root / 'config' / src.name
        elif src.name == 'vba.ini':
            dest = root / 'emulator' / 'vba-rr' / src.name
        else:
            continue
        if not dest.exists():
            try:
                with dest.open('xb') as target:
                    target.write(src.read_bytes())
            except FileExistsError:
                pass
