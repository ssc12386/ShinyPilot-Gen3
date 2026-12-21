"""Build a single Windows x64 EXE from a prepared local preview and the working tree."""
from pathlib import Path
import argparse
import hashlib
import os
import subprocess
import zipfile

BASE = Path(__file__).resolve().parents[1]
GAMES = ('emerald', 'ruby', 'sapphire', 'firered', 'leafgreen')


DIRECTX_HASH = 'ead0906ae8a26c18a7525da7490127a2110f7c58f18293738283e30e97c6ea4b'


def runtime_files(preview, legacy):
    runtime = legacy or preview / 'runtime'
    for path in sorted(runtime.rglob('*')):
        rel = path.relative_to(runtime)
        if path.suffix.lower() in {'.pem', '.key', '.pfx', '.p12'}:
            continue
        if not path.is_file() or '__pycache__' in rel.parts or path.suffix in ('.pyc', '.pyo'):
            continue
        if legacy:
            # Administrative MSI extraction also leaves installer copies and
            # development files in the destination. Never ship those.
            if len(rel.parts) == 1:
                if path.name not in ('python.exe', 'pythonw.exe', 'LICENSE.txt') and path.suffix != '.dll':
                    continue
            elif rel.parts[0] not in ('Lib', 'DLLs', 'tcl'):
                continue
            elif rel.parts[:2] in (('Lib', 'site-packages'), ('Lib', 'ensurepip'), ('Lib', 'idlelib')):
                continue
            if path.suffix in ('.msi', '.lib', '.sh', '.cat', '.ico'):
                continue
        yield path, 'runtime/' + rel.as_posix()
    if legacy:
        for path in (preview / 'runtime/tcl/tkdnd2.10.3').iterdir():
            if path.is_file():
                yield path, 'runtime/tcl/tkdnd2.10.3/' + path.name


def files(preview, with_games, legacy=None):
    for name in ('LICENSE', 'pilot_ball.png', 'file_drop.py', 'game_files.py',
                 'quick_flow.py', 'run.py', 'run_feedback.py', 'save_export.py'):
        yield BASE / name, name
    yield from runtime_files(preview, legacy)
    for region in ('jp', 'us'):
        src = BASE / region
        for pattern in ('*.py', 'automation/*.py', 'emulator/*.py', 'emulator/lua_bridge.lua',
                        'rng/*.py', 'defaults/*.json', 'defaults/vba.ini'):
            for path in sorted(src.glob(pattern)):
                yield path, path.relative_to(BASE).as_posix()
        for name in ('vba-rr.exe', 'lua5.1.dll', 'lua51.dll'):
            rel = f'{region}/emulator/vba-rr/{name}'
            yield preview / rel, rel
        # The position guides are part of both editions. Only private builds
        # may include the operator's game files.
        shots = preview / region / 'assets' / 'static_shots'
        pictures = {p.name: p for p in shots.glob('*.png')}
        pictures.update({p.name: p for p in (src / 'assets' / 'static_shots').glob('*.png')})
        for name, path in sorted(pictures.items()):
            yield path, f'{region}/assets/static_shots/{name}'
        if with_games:
            for game in GAMES:
                rel = f'{region}/work/{game}_{region}.gba'
                yield preview / rel, rel


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument('preview', type=Path)
    cli.add_argument('build', type=Path)
    cli.add_argument('output', type=Path)
    cli.add_argument('--icon', type=Path)
    cli.add_argument('--local-games', action='store_true')
    cli.add_argument('--win7-runtime', type=Path, help='Extracted Windows x64 Python 3.8 + Tcl/Tk + UCRT')
    cli.add_argument('--dxsdk', type=Path, help='Official Microsoft.DXSDK.D3DX 9.29.952.8 .nupkg')
    cli.add_argument('--mgba', type=Path, help='mGBA player build directory')
    cli.add_argument('--core-source', type=Path, help='Matching mGBA core source ZIP')
    args = cli.parse_args()
    if args.mgba and not args.local_games and not args.core_source:
        cli.error('Provide the corresponding --core-source ZIP for a public build')
    if args.mgba and args.dxsdk:
        cli.error('Only VBA builds use the legacy DirectX components')
    if args.win7_runtime and not args.dxsdk and not args.mgba:
        cli.error('The Win7 build requires --dxsdk')
    if args.dxsdk and hashlib.sha256(args.dxsdk.read_bytes()).hexdigest() != DIRECTX_HASH:
        cli.error('Unexpected Microsoft.DXSDK.D3DX package hash')
    args.build.mkdir(exist_ok=True, parents=True)
    args.output.parent.mkdir(exist_ok=True, parents=True)
    archive = args.build / 'Pilot.files'
    paths = dict((name, src) for src, name in files(args.preview, args.local_games, args.win7_runtime))
    if args.mgba:
        import sys
        sys.path.insert(0, str(BASE / 'mgba'))
        from pack import stage
        paths = stage(paths, args.mgba, args.build)
        if args.core_source:
            with zipfile.ZipFile(args.core_source) as bundle:
                sources = {n.split('/', 1)[-1] for n in bundle.namelist()}
                required = {'build_core.py', 'player.c', 'roamer.h', 'mgba-0.10.5/src/platform/libretro/libretro.c',
                            'mgba-0.10.5/src/platform/libretro/rtc.inc', 'mgba-0.10.5/src/third-party/blip_buf/blip_buf.c'}
                if not required <= sources or any(Path(n).suffix.lower() in
                        {'.gba', '.gb', '.gbc', '.sav', '.sgm', '.exe', '.dll', '.key', '.pem'} for n in sources):
                    cli.error('Check the mGBA source archive')
                for name in ('player.c', 'roamer.h'):
                    matches = [p for p in bundle.namelist() if p.split('/', 1)[-1] == name]
                    if len(matches) != 1 or bundle.read(matches[0]) != (BASE / 'mgba' / name).read_bytes():
                        cli.error('Player source does not match this checkout: ' + name)
            paths['sources/' + args.core_source.name] = args.core_source
    if not args.local_games:
        for name in paths:
            path = Path(name)
            if 'work' in path.parts or path.suffix.lower() in {'.gba', '.gbc', '.gb', '.nds', '.sav', '.sgm', '.ips', '.ups', '.bps'}:
                cli.error("Unexpected game or save in public build: " + name)
    if args.win7_runtime:
        for f in ('python38.dll', 'pythonw.exe', 'DLLs/_tkinter.pyd', 'DLLs/tk86t.dll',
                  'tcl/tcl8.6/init.tcl', 'tcl/tk8.6/tk.tcl', 'ucrtbase.dll', 'vcruntime140.dll'):
            if 'runtime/' + f not in paths:
                cli.error('Missing Win7 component: ' + f)
        if 'runtime/python312.dll' in paths:
            cli.error('Cannot mix Python runtimes')
    assert 'runtime/tcl/tkdnd2.10.3/libtkdnd2.10.3.dll' in paths
    assert all(Path(name).suffix.lower() not in ('.sav', '.sgm', '.log', '.key', '.dmp', '.csv')
               and not set(Path(name).parts) & {'backups', 'config', 'logs', 'battery', 'save'}
               for name in paths)
    with zipfile.ZipFile(archive, 'w', zipfile.ZIP_DEFLATED, compresslevel=5) as z:
        for name, src in paths.items():
            z.write(src, name)
        if args.dxsdk:
            # The VBA executable is 32-bit even with the x64 launcher.
            with zipfile.ZipFile(args.dxsdk) as sdk:
                z.writestr('licenses/Microsoft.DXSDK.D3DX.txt', sdk.read('LICENSE.txt'))
                for dll in ('D3DX9_43.dll', 'D3DCompiler_43.dll'):
                    data = sdk.read('build/native/release/bin/x86/' + dll)
                    for region in ('jp', 'us'):
                        z.writestr(f'{region}/emulator/vba-rr/{dll}', data)
        count = len(z.namelist())
    build_id = hashlib.sha256(archive.read_bytes()).hexdigest()
    source = (BASE / 'packaging' / 'Launcher.cs').read_text('utf-8')
    profile = 'Gen3Local' if args.local_games else 'Gen3LocalNoGames'
    if args.mgba:
        profile += 'Mgba'
    if args.win7_runtime:
        profile += 'Win7'
    source = source.replace('@BUILD_ID@', build_id).replace('@PROFILE@', profile)
    source = source.replace('@RUNTIME_DLL@', 'python38.dll' if args.win7_runtime else 'python312.dll')
    cs = args.build / 'Launcher.cs'
    cs.write_text(source, encoding='utf-8-sig')
    csc = Path(os.environ['SystemRoot']) / 'Microsoft.NET/Framework64/v4.0.30319/csc.exe'
    subprocess.run([str(csc), '/nologo', '/target:winexe', '/platform:x64', '/optimize+',
                    '/reference:System.Windows.Forms.dll', '/reference:System.Drawing.dll',
                    '/reference:System.IO.Compression.dll',
                    f'/resource:{archive},Pilot.files', f'/out:{args.output}',
                    *([f'/win32icon:{args.icon}'] if args.icon else []), str(cs)], check=True)
    print(args.output, args.output.stat().st_size, 'bytes,', count, 'files', build_id[:12])


if __name__ == '__main__':
    main()
