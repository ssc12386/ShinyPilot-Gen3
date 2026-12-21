"""Prepare a source-only offline build directory from pinned upstream archives."""
import argparse
import hashlib
from pathlib import Path, PurePosixPath
import shutil
import tarfile

HERE = Path(__file__).resolve().parent
MGBA = '91d6fbd32abcbdf030d58d3f562de25ebbc9d56040d513ff8e5c19bee9dacf14'
LUA = '2640fc56a795f29d28ef15e13c34a47e223960b0240e8cb0a82d9b0738695333'


def include_mgba(rel):
    if rel in ('README.md', 'LICENSE', 'CHANGES', 'CMakeLists.txt', 'version.cmake'):
        return True
    if rel.startswith(('include/', 'src/arm/', 'src/debugger/', 'src/feature/', 'src/platform/test/', 'src/core/', 'src/gba/', 'src/gb/',
                       'src/util/', 'src/sm83/', 'src/platform/cmake/',
                       'src/platform/libretro/', 'src/platform/windows/',
                       'src/third-party/inih/', 'src/third-party/blip_buf/')):
        return rel.endswith(('.h', '.c', '.in', '.cmake', '.cmakein', '.inc',
                             '.txt', '.md', '.T', '.rc', '.def', '.S', '.s', '.inl'))
    return rel.startswith('src/') and rel.count('/') == 1


def unpack(archive, checksum, output, keep):
    if hashlib.sha256(archive.read_bytes()).hexdigest() != checksum:
        raise SystemExit(f'Unexpected upstream checksum for {archive.name}')
    with tarfile.open(archive) as tar:
        for member in tar:
            if not member.isfile():
                continue
            path = PurePosixPath(member.name)
            if path.is_absolute() or '..' in path.parts or ':' in member.name or '\\' in member.name:
                raise ValueError(member.name)
            if not keep('/'.join(path.parts[1:])):
                continue
            target = output.joinpath(*path.parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(tar.extractfile(member).read())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archives', type=Path)
    parser.add_argument('destination', type=Path)
    args = parser.parse_args()
    dest = args.destination
    dest.mkdir(parents=True, exist_ok=False)
    unpack(args.archives / 'mgba-0.10.5.tar.gz', MGBA, dest, include_mgba)
    unpack(args.archives / 'lua-5.1.5.tar.gz', LUA, dest,
           lambda rel: rel in ('COPYRIGHT', 'README', 'INSTALL') or rel.startswith('src/'))
    lib = dest / 'mgba-0.10.5/src/platform/libretro'
    original = (lib / 'libretro.c').read_bytes()
    changed = (HERE / 'modified/libretro.c').read_bytes()
    if not changed.startswith(original) or b'#include "rtc.inc"' not in changed:
        raise SystemExit('Review the libretro changes before packaging')
    shutil.copyfile(HERE / 'modified/libretro.c', lib / 'libretro.c')
    shutil.copyfile(HERE / 'rtc.inc', lib / 'rtc.inc')
    for name in ('player.c', 'roamer.h', 'build_core.py', 'README.md'):
        shutil.copyfile(HERE / name, dest / name)
    for name in ('MPL-2.0.txt', 'LGPL-2.1.txt', 'GPL-2.0.txt', 'mgba-windows.txt',
                 'inih-BSD-3-Clause.txt', 'Lua-5.1.5.txt', 'Windows-mGBA.txt'):
        (dest / 'licenses').mkdir(exist_ok=True)
        shutil.copyfile(HERE.parent / 'licenses' / name, dest / 'licenses' / name)
    shutil.copyfile(HERE.parent / 'LICENSE', dest / 'Shiny-Pilot-LICENSE.txt')


if __name__ == '__main__':
    main()
