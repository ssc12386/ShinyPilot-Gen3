"""Rebuild the Windows x64 mGBA DLL and the separate Shiny Pilot player.
Inputs are the released sources in this folder. No game files or network needed.
"""
import argparse
import os
from pathlib import Path
import shutil
import subprocess

HERE = Path(__file__).resolve().parent
OFF = """USE_FFMPEG USE_ZLIB USE_MINIZIP USE_PNG USE_LIBZIP USE_SQLITE3 USE_ELF
USE_LUA USE_GDB_STUB USE_DEBUGGERS BUILD_QT BUILD_SDL BUILD_TEST BUILD_SUITE
BUILD_PYTHON BUILD_UPDATER BUILD_GL BUILD_GLES2 USE_DISCORD_RPC USE_EPOXY USE_LZMA
USE_JSON_C USE_EDITLINE BUILD_SHARED BUILD_STATIC ENABLE_SCRIPTING M_CORE_GB""".split()
MISSING = """CRC32 FUTIMES FUTIMENS LOCALTIME_R NEWLOCALE FREELOCALE USELOCALE
STRLCPY STRTOF_L SNPRINTF_L POPCOUNT32""".split()


def tool(name):
    path = shutil.which(name)
    if not path:
        raise SystemExit('Missing tool: ' + name)
    return Path(path).resolve()


def run(*cmd, cwd):
    subprocess.run(list(map(str, cmd)), cwd=cwd, check=True)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('output', type=Path)
    cli.add_argument('--zig', default='zig')
    cli.add_argument('--cmake', default='cmake')
    cli.add_argument('--ninja', default='ninja')
    cli.add_argument('--jobs', type=int, default=4)
    cli.add_argument('--dll-only', action='store_true')
    args = cli.parse_args()
    if os.name != 'nt':
        cli.error('Run on Windows x64')
    zig, cmake, ninja = map(tool, (args.zig, args.cmake, args.ninja))
    work = args.output.resolve()
    work.mkdir(parents=True, exist_ok=True)
    src = HERE / 'mgba-0.10.5'
    lua = HERE / 'lua-5.1.5' / 'src'
    if not (src / 'CMakeLists.txt').exists():
        cli.error('Extract the full Windows core sources first (see README.md)')
    tools = {}
    for name, opt in [('cc', 'C_COMPILER'), ('c++', 'CXX_COMPILER'), ('ar', 'AR'),
                      ('rc', 'RC_COMPILER'), ('ranlib', 'RANLIB')]:
        wrapper = work / (name + '.cmd')
        wrapper.write_text(f'@echo off\n"{zig}" {name} %*\n', encoding='utf-8')
        tools['CMAKE_' + opt] = wrapper.as_posix()
    tools.update(CMAKE_MAKE_PROGRAM=ninja.as_posix(), CMAKE_CXX_COMPILER_ID='Clang',
                 CMAKE_CXX_COMPILER_FORCED='ON', CMAKE_CXX_COMPILER_ID_RUN='TRUE',
                 CMAKE_CXX_COMPILER_WORKS=1, CMAKE_CXX_COMPILER_VERSION='18.1.6',
                 CMAKE_CXX_COMPILER_FRONTEND_VARIANT='GNU', CMAKE_C_COMPILER_FORCED='ON',
                 CMAKE_C_COMPILER_WORKS=1, CMAKE_TRY_COMPILE_TARGET_TYPE='STATIC_LIBRARY',
                 CMAKE_BUILD_TYPE='Release', CMAKE_EXPORT_COMPILE_COMMANDS='ON',
                 MINIMAL_CORE='ON', BUILD_LIBRETRO='ON', SKIP_LIBRARY='ON', SKIP_GIT='ON')
    core = work / 'core'
    run(cmake, '-S', src, '-B', core, '-G', 'Ninja',
        *(f'-D{k}={v}' for k, v in tools.items()),
        *(f'-D{k}=OFF' for k in OFF), *(f'-DHAVE_{k}=0' for k in MISSING), cwd=work)
    run(cmake, '--build', core, '--target', 'mgba_libretro', '--parallel', args.jobs, cwd=work)
    if args.dll_only:
        return
    objs = []
    for source in sorted(lua.glob('*.c')):
        if source.name in ('lua.c', 'luac.c', 'print.c'):
            continue
        obj = work / (source.stem + '.obj')
        run(zig, 'cc', '-O2', '-DNDEBUG', '-c', source, '-o', obj, cwd=work)
        objs.append(obj)
    run(zig, 'cc', '-O2', '-DNDEBUG', '-municode', '-Wl,--subsystem,windows',
        '-I' + str(lua), '-I' + str(src / 'src/platform/libretro'), HERE / 'player.c',
        *objs, core / 'libmgba_libretro.dll.a', '-lgdi32', '-luser32', '-lshell32',
        '-lwinmm', '-o', core / 'pilot-mgba.exe', cwd=work)
    print('Player and DLL:', core)


if __name__ == '__main__':
    main()
