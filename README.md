# Shiny Pilot · 三代自动刷闪工具 0.0.5

**日版与美版 · 无需激活码 · 仅限个人非商业使用**
[English instructions](#english) · [使用许可 / License](LICENSE)

Shiny Pilot 在 Windows 上通过 VBA-RR 的 Lua 脚本读取游戏状态，预测遇敌和领取结果。你可以先查看预测列表，筛选闪光、性格或个体值，再选择一行执行。

| 功能 | 用途 |
| --- | --- |
| 野生刷闪 | 甜甜香气、钓鱼、119 号道路丑丑鱼钓点识别 |
| 定点刷闪 | 御三家、定点对战、赠送宝可梦、绿宝石电视剧情游走目标等 |
| 孵蛋刷闪 | 亲代识别、自动走路生蛋、预测领取结果 |
| 表里 ID | 在新游戏中按目标生成训练家 ID |

## 快速开始

1. 下载并解压整个仓库。推荐使用可写的英文路径，例如 `D:\ShinyPilot`。安装带 Tkinter 的 Python 3.12。Python 代码只使用标准库。
2. 按**游戏的语言版本**选文件夹。日版用 `jp`，美版用 `us`。界面语言可在工具里切换。
3. 将自己准备的 VBA-RR v24（测试版本为 svn480-LRC4）中的 `vba-rr.exe`、`lua5.1.dll`、`lua51.dll` 放入对应文件夹下的 `emulator/vba-rr/`。使用独立的模拟器副本，工具会在这个目录创建存档和配置。
4. 按下表给自己的游戏文件命名，放在对应路径。只需准备要玩的游戏。美版使用已支持的 v1.0 版本。
5. 双击根目录的 `Start-JP.cmd` 或 `Start-US.cmd`。也可以在 PowerShell 中运行 `py -3 run.py jp` 或 `py -3 run.py us`。

| 游戏 | 日版 | 美版 |
| --- | --- | --- |
| 红宝石 Ruby | `jp/work/ruby_jp.gba` | `us/work/ruby_us.gba` |
| 蓝宝石 Sapphire | `jp/work/sapphire_jp.gba` | `us/work/sapphire_us.gba` |
| 绿宝石 Emerald | `jp/work/emerald_jp.gba` | `us/work/emerald_us.gba` |
| 火红 FireRed | `jp/work/firered_jp.gba` | `us/work/firered_us.gba` |
| 叶绿 LeafGreen | `jp/work/leafgreen_jp.gba` | `us/work/leafgreen_us.gba` |

首次运行会创建所需目录。文件检查命令为 `py -3 run.py jp --check` 和 `py -3 run.py us --check`。检查会核对模拟器文件是否存在、游戏代码及美版文件版本，实际连接要在打开游戏后确认。

## 第一次刷取

先备份原始 `.sav` 存档。以绿宝石定点刷闪为例，选择「绿宝石」和「定点刷闪」，点击「导入存档」，再点「打开游戏 / 手动定位」。双击「全部定点目标与刷法」列表中的目标查看站位要求。

在游戏内停在指定画面，回到工具点击「读取当前位置」。例如电视剧情游走的拉帝亚斯或拉帝欧斯，要等红色、蓝色两个选项同时出现，保持菜单打开。选好预测表中的一行，再点「刷选中目标」。

捕捉成功后，先在游戏内保存并等待保存完成，再导出 `.sav`。更新版本或更换存档后请重新读取当前位置。操作时一次只运行一个任务。

## 测试与目录

在 Windows 上从仓库根目录运行以下命令。部分实测回放需要本地游戏文件、专用存档或校准记录，缺少时会跳过。

```powershell
py -3 -m unittest discover -s jp/tests -t jp
py -3 -m unittest discover -s us/tests -t us
```

两版目录结构相同。预测逻辑在 `rng/`，自动操作在 `automation/`，模拟器通信在 `emulator/`。首次运行会从 `defaults/` 初始化本地配置。请勿上传游戏、存档、即时存档、运行日志或任何密钥。

## English

Shiny Pilot 0.0.5 is a Windows utility for Gen III RNG prediction and automation. It supports wild encounters, fishing, static encounters, starters, breeding and Trainer IDs. No activation code is required. This source release is free for personal, non-commercial use under the [license](LICENSE).

1. Extract the repository to a writable folder. Use Python 3.12 with Tkinter. No pip packages are needed.
2. Choose `jp` for Japanese game files or `us` for US game files. You can change the interface language separately.
3. Place your own Lua-enabled VBA-RR v24 files (`vba-rr.exe`, `lua5.1.dll`, `lua51.dll`) in `jp/emulator/vba-rr/` or `us/emulator/vba-rr/`. The tested build is svn480-LRC4.
4. Use the file table above to place your own game in the corresponding `work/` folder. US games require the supported v1.0 revision. One game is enough.
5. Run `Start-JP.cmd` or `Start-US.cmd`. For diagnostics use `py -3 run.py jp --check` or `py -3 run.py us --check`.

Back up your original save. Import a copy, open the game, follow the positioning instructions, then read your current position. Select a prediction before starting the hunt. After catching your target, **save in the game before exporting your .sav**.

## 使用范围 / Scope

本仓库仅提供工具源码、配置模板和测试。游戏 ROM、游戏画面素材、模拟器、存档和商业授权后台均不包含在内。项目与任天堂、Game Freak 及 The Pokémon Company 无隶属关系。

This repository contains utility source, default settings and tests. It excludes ROMs, game artwork, emulator binaries, game saves and commercial licensing services. This is an independent project unaffiliated with Nintendo, Game Freak or The Pokémon Company.
