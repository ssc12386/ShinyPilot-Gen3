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


def main():
    parser = argparse.ArgumentParser(description='Shiny Pilot Gen 3 v' + VERSION)
    parser.add_argument('region', choices=['jp', 'us'])
    parser.add_argument('--check', action='store_true', help='Check local files without launching the UI')
    args = parser.parse_args()
    if sys.platform != 'win32':
        parser.error('Windows is required for VBA-RR integration.')
    root = BASE / args.region
    os.chdir(root)
    sys.path.insert(0, str(root))
    from app_paths import initialize
    initialize()
    import gui
    problems, usable = check(args.region, root, gui.GAMES)
    if args.check:
        print('Shiny Pilot', VERSION, args.region.upper(), ', '.join(usable))
        for msg in problems:
            print(msg)
        return int(bool(problems))
    if problems:
        from tkinter import messagebox
        if not messagebox.askyesno(
                'Shiny Pilot ' + VERSION,
                '\n\n'.join(problems) + '\n\n仍要打开界面吗？\nOpen the interface anyway?'):
            return 1
    gui.run_gui()
    return 0


if __name__ == '__main__':
    sys.exit(main())
