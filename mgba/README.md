# Windows mGBA 0.10.5 · 源码与构建 / Building from source

[下载游走追踪版对应源码 / Download the matching source bundle](https://github.com/ssc12386/ShinyPilot-Gen3/releases/download/v0.0.5-mgba-roamer/ShinyPilot-Gen3-0.0.5-mGBA-Roamer-Core-Source.zip)

独立播放器通过 `player.c` 和 `roamer.h` 实现游走追踪。EXE 解包后的 `sources/` 中也包含同一份源码包。

The separate player implements roamer tracking in `player.c` and `roamer.h`. The same archive is included under `sources/` after extraction.

源码包包含本次 Windows x64 构建使用的 mGBA 0.10.5 源码、编译配置、修改后的 Libretro 接口、blip_buf、inih、独立播放器及 Lua 5.1.5。不需要游戏文件。两个 Windows 包、日版和美版使用同一组内核与播放器。APK 使用另一套上游版本。

The source bundle contains the inputs for the Windows x64 DLL and separate player. It includes source for the embedded libraries. Unused ports, game tests, ROMs and saves are excluded. No ROM is required to compile. Android uses a different core revision.

## 离线构建 / Offline build

1. 在 Windows x64 准备 Python 3.12、Zig 0.13.0、CMake 3.31.6 和 Ninja，加入 PATH。使用简短的英文目录。Install the tools on Windows x64 and add them to PATH. Use a short ASCII build path.
2. 解压上述核心源码包，进入含 `build_core.py` 和 `mgba-0.10.5` 的目录。Extract the linked bundle and enter its source directory.
3. 执行以下命令。Run these commands from PowerShell.

```powershell
python -B build_core.py build
Get-ChildItem build/core/mgba_libretro.dll,build/core/pilot-mgba.exe
```

可用 `--dll-only` 只重建核心。可以编辑 `mgba-0.10.5/src/third-party/blip_buf/blip_buf.c` 后再编译、重新链接。工具路径可用 `--zig`、`--cmake`、`--ninja` 指定。关闭程序和模拟器，备份原 DLL，再将自编译 DLL 放到下方对应目录。只替换兼容的 x64 DLL，更新程序后按需重新放入。无需改动存档或重新打包 EXE。

Use `--dll-only` to rebuild just the DLL. You can modify the blip_buf sources and relink with this command. Tool paths can be set with `--zig`, `--cmake` and `--ninja`. After the first launch, close the app and game, back up the DLL and replace it with your compatible build in either region. An application update may restore the bundled DLL. No repacking is necessary.

| Windows | 解包目录 / Installation root |
| --- | --- |
| 10 / 11 | `%LOCALAPPDATA%\ShinyPilot\Gen3LocalNoGamesMgba` |
| 7 SP1 | `%LOCALAPPDATA%\ShinyPilot\Gen3LocalNoGamesMgbaWin7` |

每个目录中的 `jp/emulator/vba-rr/` 或 `us/emulator/vba-rr/` 存放播放器和 DLL。沿用旧文件夹名以兼容相对路径。The legacy directory names are retained for path compatibility. Each contains the mGBA player and DLL. Extracted source is in `sources/`, with the notices in `licenses/`.

## 从仓库准备依赖 / Preparing the bundle from the repository

使用上面的完整源码包时跳过这一步。Skip this step if using the offline source bundle.

从同一版 Shiny Pilot 仓库根目录运行。Download the pinned upstream archives to `archives` and run from the matching repository root. The script verifies both archives against the SHA-256 values below, copies the required source files and applies the published changes to a new directory.

- [mgba-0.10.5.tar.gz](https://codeload.github.com/mgba-emu/mgba/tar.gz/refs/tags/0.10.5) — `91d6fbd32abcbdf030d58d3f562de25ebbc9d56040d513ff8e5c19bee9dacf14`
- [lua-5.1.5.tar.gz](https://www.lua.org/ftp/lua-5.1.5.tar.gz) — `2640fc56a795f29d28ef15e13c34a47e223960b0240e8cb0a82d9b0738695333`

```powershell
python -B mgba/prepare_sources.py archives core-src
python -B core-src/build_core.py build
```

## 变更和许可 / Modifications and licensing

mGBA © 2013–2022 Jeffrey Pfau. `mgba/modified/libretro.c` retains the upstream source and includes `mgba/rtc.inc` at the end. In the offline ZIP both files are under `mgba-0.10.5/src/platform/libretro/`. The added functions set or release an emulated clock override and read a byte from the emulated bus. Both files and the other MPL-covered sources are provided under MPL 2.0.

The core includes blip_buf © 2003–2009 Shay Green (LGPL 2.1 or later) and inih © 2009–2020 Ben Hoyt (BSD 3-Clause). The separate Shiny Pilot player uses Lua 5.1.5 (MIT). See `licenses/` for full notices. The Shiny Pilot terms cover only original Shiny Pilot files and do not restrict third-party or MPL-covered sources. Modification for the user's own use, relinking and reverse engineering for debugging those modifications are permitted as described in the Windows notices.
