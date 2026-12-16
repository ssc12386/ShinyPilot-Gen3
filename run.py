"""Windows source launcher. Only the selected region is added to sys.path."""
import argparse
import os
from pathlib import Path
import sys

BASE = Path(__file__).resolve().parent
VERSION = "0.0.5"


def check(region, root, games):
    emulator = root / 'emulator' / 'vba-rr'
    missing = [name for name in ('vba-rr.exe', 'lua5.1.dll', 'lua51.dll')
               if not (emulator / name).is_file()]
    incompatible = []
    usable = []
    lines = []
    if missing:
        lines.append('缺少模拟器文件 / Missing in ' + str(emulator) + '\n' + ', '.join(missing))
    for slug, code, filename, _ in games.values():
        path = Path(filename)
        if not path.is_file():
            continue
        with path.open('rb') as f:
            f.seek(0xAC)
            actual = f.read(4)
        ok = actual == code.encode('ascii')
        if ok and region == 'us':
            from rom_check import identify
            ok = identify(str(path)).get('verified')
        if ok:
            usable.append(code)
        else:
            incompatible.append(path.name)
    if not usable:
        lines.append('请将至少一款匹配的游戏放入 / Add a matching ROM in ' + str(root / 'work')
                     + '\n' + ', '.join(Path(g[2]).name for g in games.values()))
    if incompatible:
        lines.append('版本不匹配 / Incompatible files\n' + ', '.join(incompatible))
    return lines, usable


def last_region():
    try:
        saved = (BASE / 'last-region.txt').read_text(encoding='ascii').strip()
    except (OSError, UnicodeError):
        saved = ''
    return saved if saved in ('jp', 'us') else 'jp'


def main():
    parser = argparse.ArgumentParser(description='Shiny Pilot Gen 3 v' + VERSION)
    parser.add_argument('region', nargs='?', choices=['jp', 'us'], default=last_region())
    parser.add_argument('--check', action='store_true', help='Check local files without launching the UI')
    args = parser.parse_args()
    if sys.platform != 'win32':
        parser.error('Windows is required for VBA-RR integration.')
    root = BASE / args.region
    os.environ.pop('SHINY_PILOT_VIEWS', None)
    os.chdir(root)
    sys.path.insert(0, str(root))
    from app_paths import initialize
    initialize()
    import gui
    from game_files import discover
    from quick_flow import QuickFlow
    games, warnings = discover(gui, root)
    if not args.check:
        missing = [n for n in ('vba-rr.exe', 'lua5.1.dll', 'lua51.dll')
                   if not (root / 'emulator/vba-rr' / n).is_file()]
        if missing:
            warnings.append('缺少模拟器文件 / Missing emulator files — ' + ', '.join(missing))
    else:
        problems, usable = check(args.region, root, gui.GAMES)
        problems.extend(warnings)
        print('Shiny Pilot', VERSION, args.region.upper(), ', '.join(usable))
        for msg in problems:
            print(msg)
        return int(bool(problems))
    # An empty library is the normal first-launch experience.
    def setup(app):
        QuickFlow(app, gui, args.region, games, warnings)
        try:
            (BASE / 'last-region.txt').write_text(args.region, encoding='ascii')
        except OSError:
            pass
    gui.run_gui(setup)
    return 0


def launch():
    if sys.stderr is not None:
        return main()
    import faulthandler
    import traceback
    import datetime
    path = BASE / 'startup.log'
    try:
        if path.is_file() and path.stat().st_size > 512 * 1024:
            path.replace(path.with_suffix('.previous.log'))
        log = path.open('a', encoding='utf-8', buffering=1)
        sys.stderr = sys.stdout = log
        faulthandler.enable(log)
        print(datetime.datetime.now().isoformat(timespec='seconds'), 'start', VERSION,
              sys.argv[1] if sys.argv[1:] and sys.argv[1] in ('jp', 'us') else last_region())
        return main()
    except Exception:
        if sys.stderr is not None:
            traceback.print_exc()
        if not os.environ.get('SHINY_PILOT_EXE'):
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, f'启动失败，请查看日志。\\nStartup failed. See {path}',
                                             'Shiny Pilot', 0x10)
        return 1


if __name__ == '__main__':
    sys.exit(launch())
