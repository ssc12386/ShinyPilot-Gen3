# 第三方版权、许可和源码 / Third-party notices and source

[下载说明 / Downloads](README.md) · [Shiny Pilot 许可 / License](LICENSE)

Shiny Pilot 的个人非商业许可仅覆盖作者有权许可的原创代码和文档。下列第三方组件按各自条款提供。个人非商业限制不适用于 mGBA 的 MPL 源码、VBA-RR 的 GPL 部分或其他第三方授予的权利。

The [Shiny Pilot license](LICENSE) applies only to the author's own code and documentation. Each third-party component retains its own terms. Shiny Pilot's restrictions do not limit recipients' rights under the MPL, GPL or other third-party licenses.

## Android 0.1.9 · mGBA Libretro

**mGBA Copyright © 2013–2026 Jeffrey Pfau.** Thanks to the mGBA and Libretro contributors. [mGBA project](https://mgba.io/) · [Libretro fork](https://github.com/libretro/mgba/tree/0756cfb071bf1031b60777cfa02efa360a015c32) · [Upstream credits](https://github.com/libretro/mgba/blob/0756cfb071bf1031b60777cfa02efa360a015c32/README.md#copyright)

**[下载对应源码 ZIP / Download matching source ZIP](https://codeload.github.com/libretro/mgba/zip/0756cfb071bf1031b60777cfa02efa360a015c32)** · [MPL 2.0 全文 / Full license](licenses/MPL-2.0.txt) · [Mozilla](https://www.mozilla.org/en-US/MPL/2.0/)

[四款 APK 及合集](https://github.com/ssc12386/ShinyPilot-Gen3/releases/tag/android-v0.1.9)（JP-ZH、JP-EN、US-ZH、US-EN）均使用来自 [Libretro Buildbot](https://buildbot.libretro.com/nightly/android/latest/) 的预编译核心。两个架构的核心均标记为 `0.11-199-0756cfb`。上面的 ZIP 对应提交 `0756cfb071bf1031b60777cfa02efa360a015c32`，可直接下载。MPL 覆盖的源码按 Mozilla Public License 2.0 提供。每个 APK 中的 `assets/MPL.txt` 与该提交的 LICENSE 内容一致。

All four APKs, including those in the bundle, ship the unmodified Libretro Buildbot core. Both architectures identify the same revision. Use the pinned ZIP above for the core source, including the upstream notices and [build configuration](https://github.com/libretro/mgba/blob/0756cfb071bf1031b60777cfa02efa360a015c32/.gitlab-ci.yml). The covered source files are available under MPL 2.0. The APK includes the license at `assets/MPL.txt`. The repository's Windows source ZIP is separate from this Android core.

| APK 内的核心 / Core path | SHA-256 |
| --- | --- |
| `lib/arm64-v8a/libmgba.so` | `a1ff030b245016dea59a8cb56d56d7810491af07bc11a1b20ac4dce2908194be` |
| `lib/x86_64/libmgba.so` | `712643e18990e6e9d8e4d61b2444f89567a4a2aeb1f4faed7cfb6cc77ca8a8b2` |

### 核心源码中的其他声明 / Additional upstream notices

- **inih** © 2009–2020 Ben Hoyt. [BSD 3-Clause notice](licenses/inih-BSD-3-Clause.txt).
- **libretro.h** © 2010–2024 The RetroArch team. **retro_inline.h** © 2010–2018 The RetroArch team. [Header permissions and disclaimers](licenses/libretro-headers.txt).
- **VFame / unlicensed cartridge support** © 2016 taizou and © 2013–2024 Jeffrey Pfau. **CRC32** © 1986 Gary S. Brown. **MurmurHash3** by Austin Appleby, public domain. [File notices](licenses/mgba-additional-notices.txt).
- **SFO utility** credits Sergi Granell, Danielle Church and the PSPSDK authors. [VitaSDK and PSPSDK notices](licenses/mgba-sfo-notices.txt).
- 上游还列有公有领域的 LZMA SDK、MSVC getopt 和 SQLite3。此列表记录上游源码的声明，具体编入内容取决于平台。The upstream tree also credits LZMA SDK, getopt for MSVC and SQLite3 as public domain. Optional libraries vary by build. See the [upstream third-party directory](https://github.com/libretro/mgba/tree/0756cfb071bf1031b60777cfa02efa360a015c32/src/third-party) for individual notices.

## Windows 0.0.5 · VBA-RR

[Windows 7 SP1 和 Windows 10/11 下载版](https://github.com/ssc12386/ShinyPilot-Gen3/releases/tag/v0.0.5) 均使用 VBA-RR v24 svn480-LRC4。两份 EXE 内的日版、美版使用相同的模拟器。mGBA 的 MPL 说明仅适用于使用 mGBA 的版本。

Both public Windows executables include VBA-RR v24 svn480-LRC4 for JP and US. The emulator is provided under its own terms. See the [VBA-RR authors and licensing exceptions](licenses/VBA-RR.txt), [GNU GPL v2](licenses/GPL-2.0.txt), [SFMT notice](licenses/SFMT.txt) and [unRAR terms](licenses/unRAR.txt).

- VisualBoyAdvance © 1999–2003 Forgotten, © 2004–2006 Forgotten and the VBA development team. VBA-M © 2007–2008 the VBA-M development team. VBA ReL © 2009–2010 aquanull. VBA Rerecording © 2005–2013 nitsuja and the VBA-rr development team.
- [上游版本 / Upstream release](https://github.com/TASEmulators/vba-rerecording/releases/tag/480LRC4) · [上游源码 ZIP / Upstream source ZIP](https://codeload.github.com/TASEmulators/vba-rerecording/zip/refs/tags/480LRC4) · [Source tree](https://github.com/TASEmulators/vba-rerecording/tree/b1dd06f671eedd84ad6b27ec7d3421824a1e1f37)
- **源码范围 / Source scope**　随包 `vba-rr.exe` 的代码段与上游 `vba-v24m-svn480+LRC4.exe` 一致。中文资源有 3 项菜单、25 项对话框和 3 项字符串表差异。上游源码包未包含这些中文改动，尚未核实完整的本地化资源源码。The code section matches the upstream v24m executable. The localization differs in 3 menus, 25 dialogs and 3 string table resources. The upstream archive does not supply those localized edits. Complete matching resource sources remain unverified.
- **Lua 5.1.4** © 1994–2008 Lua.org, PUC-Rio. [MIT license](licenses/Lua-5.1.4.txt) · [Lua source](https://www.lua.org/ftp/lua-5.1.4.tar.gz). Both Lua DLLs match the upstream v24m archive.
- **Windows runtime**　Python and Tcl/Tk terms are in `runtime/LICENSE.txt` and `runtime/tcl/tk8.6/license.terms`. TkDND terms are in `runtime/tcl/tkdnd2.10.3/LICENSE.txt`, and the DirectX notices are in `licenses/Microsoft.DXSDK.D3DX.txt` inside each EXE. The Windows 10/11 runtime includes [OpenSSL 3.5.9](https://github.com/openssl/openssl/tree/openssl-3.5.9) under the [Apache License 2.0](licenses/OpenSSL-3.5.9.txt). The Windows 7 runtime includes OpenSSL 1.1.1k and its OpenSSL / SSLeay terms in `runtime/LICENSE.txt`.

## Windows mGBA 试用版 / Local Windows mGBA preview

[本地试用版](docs/Preview.md)使用经修改的 [mGBA 0.10.5](https://github.com/mgba-emu/mgba/tree/0.10.5)，© 2013–2022 Jeffrey Pfau，采用 [MPL 2.0](licenses/MPL-2.0.txt)。它包含本地时钟和只读内存接口改动。上面的 Android 源码包不对应此版本。该试用版不在当前 GitHub 下载中。

This local preview adds clock and read-only memory hooks to the Windows Libretro build. The [0.10.5 upstream credits](https://github.com/mgba-emu/mgba/blob/0.10.5/README.md#copyright) include inih and [blip_buf © 2003–2009 Shay Green](https://github.com/mgba-emu/mgba/blob/0.10.5/src/third-party/blip_buf/blip_buf.c) under LGPL 2.1 or later for blip_buf. The frontend uses [Lua 5.1.5](https://www.lua.org/license.html). The local changes are outside the Android source ZIP. This preview is not part of the public downloads.
