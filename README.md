# Shiny Pilot · 三代自动刷闪工具 / Gen 3

[中文操作说明](#中文) · [English guide](#english) · [Android](docs/Android.md) · [第三方版权及源码](THIRD_PARTY_NOTICES.md) · [License](LICENSE)

## Windows 0.0.5 · mGBA 0.10.5 · 游走追踪 / Roamer tracking

**按系统选一个 EXE。** 两个版本都支持日版和美版红宝石、蓝宝石、绿宝石、火红、叶绿。界面为简体中文。请自备游戏和存档。

**Choose one EXE.** Both support JP and US Ruby, Sapphire, Emerald, FireRed and LeafGreen. Chinese UI. Bring your own ROM and save.

| 系统 / System | 下载 / Download |
| --- | --- |
| Windows 10 / 11 x64 | [标准版 · Standard EXE](https://github.com/ssc12386/ShinyPilot-Gen3/releases/download/v0.0.5-mgba-roamer/ShinyPilot-Gen3-0.0.5-mGBA-Roamer-Win10-11-x64-JP-US.exe) |
| Windows 7 SP1 x64 | [兼容测试版 · Compatibility EXE](https://github.com/ssc12386/ShinyPilot-Gen3/releases/download/v0.0.5-mgba-roamer/ShinyPilot-Gen3-0.0.5-mGBA-Roamer-Win7-SP1-x64-JP-US.exe) |
| Android 0.1.9 | [四款 APK / Android downloads](https://github.com/ssc12386/ShinyPilot-Gen3/releases/tag/android-v0.1.9) · [使用说明 / Guide](docs/Android.md) |

[Windows 发布页 / Release](https://github.com/ssc12386/ShinyPilot-Gen3/releases/tag/v0.0.5-mgba-roamer) · [校验值 / SHA-256](https://github.com/ssc12386/ShinyPilot-Gen3/releases/download/v0.0.5-mgba-roamer/SHA256SUMS.txt)

mGBA © 2013–2022 Jeffrey Pfau · [MPL 2.0](licenses/MPL-2.0.txt) · [修改后的 Windows 内核源码 ZIP / Modified core source](https://github.com/ssc12386/ShinyPilot-Gen3/releases/download/v0.0.5-mgba-roamer/ShinyPilot-Gen3-0.0.5-mGBA-Roamer-Core-Source.zip) · [编译和替换 / Build and replace](mgba/README.md)

旧版用户请先在游戏里保存并导出 `.sav`。Please export your in-game save before updating.

## 中文

### 首次打开

1. 选择一个与系统匹配的 EXE，放在可写入的目录。首次打开需要解包，请等主窗口出现。两个安装包都在 Windows 11 上测试过，尚未在 Windows 7 和 10 真机验证。
2. 在右上角选「日版」或「美版」，把自己备份并解压的原版 v1.0 `.gba` 拖入工具。文件名不限。也可以右键「一键导出存档」选择「选择游戏或存档…」。
3. 选游戏和任务，备份原始 `.sav` 后点「导入存档」。游戏会自动打开，在游戏里选择继续。也可以同时拖入一份游戏和匹配的存档。换档时若游戏在后台，点「回到游戏」。先在游戏里保存，再点「已保存，关闭并导入」。

### 读取位置和选择目标

- **野生 · 甜甜香气**　站在可以遇敌的位置，打开队伍菜单，把光标放到「甜甜香气」，先别按 A。
- **野生 · 钓鱼**　将钓竿登记到 SELECT，面朝水格，先别甩竿。在 119 号道路寻找丑丑鱼时，如果日志提示「普通钓点」，换一个水格再读。
- **定点**　查看目标的站位图。红宝石、蓝宝石刷御三家时，在 101 号道路面朝博士的背包，先别按 A。需要重启换种子时先在这里用游戏菜单保存。
- **孵蛋**　寄存两只可以生蛋的宝可梦，队伍留一个空位。绿宝石在生蛋前下车站在 117 号道路栅栏缺口下方，关菜单，点「开始刷闪」。先选生蛋目标，再选领取目标。红宝石、蓝宝石、火红、叶绿已有蛋时站在爷爷正下方，面朝他，别按 A，点「读取当前位置」。还没有蛋时按图站好，点「一键等蛋」。
- **表里 ID**　从新游戏开始。设置目标 ID、名字和性别后点「开始刷取」。请先备份已有进度。

野生和定点刷闪请保持对应画面，点「读取当前位置」。设置筛选条件后点「按条件重新筛选」。从预测表选一行，点「刷选中目标」。执行时不要按游戏键或关闭游戏。命中后在同一窗口继续操作。

### 游走追踪

在 **mGBA 游戏窗口** 勾选 **游戏 → 游走追踪**。游走宝可梦生成后，回到地图就能看到它所在的道路和你的位置。切换地图后位置自动更新。看到绿色「已同路」时，留在这条路上找它。追踪默认关闭，只读取游戏数据，遇敌和捕捉仍需手动操作。

拉宽窗口可以查看等级、剩余 HP、遇敌个体值和 PID。个体值按 HP、攻击、防御、特攻、特防、速度排列。红宝石、蓝宝石、火红、叶绿的原版游走机制会让遇敌个体值与生成时的预测值不同。

### 重启换种子

有「重启换种子」按钮时，单击可以换一次种子。勾选「未找到目标时自动重启换种子」后再启动换种，工具会在没有匹配项时继续重启，找到目标或点击「停止」时结束。红蓝宝石重启时会临时推进模拟时钟。每次重启都会读回游戏内最后一次保存的位置，请先在目标旁保存。

### 导出与更新

- **带走最新进度**　捕捉或领取后先在游戏菜单里保存（日版为「レポート」），等保存完成，再点「一键导出存档」或模拟器「游戏 → 导出存档…」。选择文件夹和新文件名。若提示没检测到目标，先取消并核对队伍、电脑盒子和游戏内保存。
- **拿回导入时的文件**　点「导出原始存档」。它不包含导入后新捕捉的宝可梦。已有同名文件时请换一个名字。
- **从旧版迁移**　先在旧版游戏里保存，导出 `.sav`，关闭旧工具和模拟器。打开新版后重新导入游戏和存档，再读取当前位置。旧版即时存档、定位记录和预测表不能直接沿用。

### 默认键位

方向键移动，Z 确认，X 取消，Enter 是 START，退格是 SELECT，A / S 对应 L / R，空格加速，P 暂停或继续。点模拟器「键位」菜单中的按键，再按新键即可修改。

## English

### Get started

The Windows interface is in Simplified Chinese. Both executables support Japanese and US games. Both were tested on Windows 11. Native Windows 7 and 10 testing is pending.

1. Download one EXE for your system. Put it in a writable folder and allow time for the first launch.
2. Select 日版 (Japan) or 美版 (USA) at the top right. Drop your own uncompressed original v1.0 `.gba` into the tool. Any filename works. Alternatively, right-click 一键导出存档 and use 选择游戏或存档… to browse.
3. Back up your original `.sav`. Select the game and task, then click 导入存档 (Import save). The game opens automatically. Choose Continue in the game. A matching game and save can also be dropped together.

### Hunt

- **Sweet Scent** — Stand where encounters are possible and highlight Sweet Scent in the party menu without pressing A.
- **Fishing** — Register a rod to SELECT and face the water without casting. For Feebas on Route 119, try another tile if the log shows 普通钓点.
- **Static encounters** — Follow the position guide. For Ruby or Sapphire starters, face the bag on Route 101 without pressing A. Save there before using a restart.
- **Eggs** — Deposit compatible parents and leave a party slot free. In Emerald, dismount below the Route 117 fence gap before an egg is ready. Close the menu, press 开始刷闪 and select a generation target, then a pickup target. In Ruby, Sapphire, FireRed or LeafGreen, face the man from directly below when an egg is ready and read the position without pressing A. If necessary, use 一键等蛋 to wait for an egg from the position shown.
- **Trainer IDs** — Back up any progress. Start a new game through 表里 ID, set the target IDs, name and gender and click 开始刷取.

For wild and static encounters, click 读取当前位置 (Read position). Adjust filters with 按条件重新筛选. Select a prediction and click 刷选中目标 (Hunt selected target). Leave the game window open and avoid pressing game keys until control returns.

When available, 重启换种子 restarts once. Select 未找到目标时自动重启换种子 to retry until a match appears or you click 停止. Ruby and Sapphire temporarily advance the emulated clock on restart. Save at the target first.

### Roamer tracking

In the **mGBA game window**, toggle **游戏 → 游走追踪**. Once a roamer is active, return to the map to see its route and your location. Changing maps refreshes the display. Green **已同路** means you are on the same map. Stay on that route and try an encounter. Tracking is read-only and off by default. Encounters and capture are manual.

Widen the window for level, remaining HP, encounter IVs (HP/Atk/Def/SpA/SpD/Spe) and PID. The original roamer glitch in Ruby, Sapphire, FireRed and LeafGreen can cause encounter IVs to differ from the generated values in the prediction table.

### Saves and updates

Catch or receive the Pokémon and **save in-game**. Wait until saving finishes. Click 一键导出存档 or 游戏 → 导出存档… and choose a new filename. If the tool cannot find the target, check your party, PC boxes and in-game save. 导出原始存档 returns the original imported file without later progress.

To upgrade from VBA-RR, export a current in-game `.sav` and close the old app and emulator. Import your game and save into this version and read the position again. Old emulator states and prediction lists are incompatible.

### Keys

Arrows move, Z confirms, X cancels, Enter is START, Backspace is SELECT and A / S map to L / R. Space speeds up the game and P pauses or resumes it. Use 键位 to rebind a key.

## 从源码运行 / Run from source

先按 [内核构建说明](mgba/README.md) 编译播放器和 DLL，或使用解包目录里的同一对文件。然后在仓库根目录使用 Windows x64 Python 3.12 和 Tkinter 生成可运行的源码目录。请使用新目录，已有进度请先导出。下例假设编译结果位于 `build/core`。

[Build the native pair](mgba/README.md) or use the matching player and DLL extracted on first launch. From the repository root, use Windows x64 Python 3.12 with Tkinter. Set the first argument to the folder containing those two files. Use a fresh output directory.

```powershell
python -B mgba/stage_app.py build/core build/app
python -B build/app/run.py jp
python -B build/app/run.py us
```

日版、美版任选一条启动命令。也可双击 Start-JP.cmd 或 Start-US.cmd。原始工程保留共用的旧接口，构建时由 `mgba/pack.py` 生成 mGBA 版运行文件。源码版如需站位图，可在生成时加 `--assets` 并指定公开版的解包根目录。首次启动后的文件位置见[构建说明](mgba/README.md)。

Use one launch command at a time. The two .cmd shortcuts use the generated app. The shared source is adapted by `mgba/pack.py` during staging. To include position guides, pass `--assets` with the root of an extracted Windows release. The manual file picker works without drag-and-drop support.

## 测试 / Tests

```powershell
python -B -m unittest mgba.test_save_flow
python -B -m unittest discover -s jp/tests -t jp
python -B -m unittest discover -s us/tests -t us
```

部分测试需要自备游戏、存档或校准记录。Tests requiring missing local files may be skipped.

## 使用范围 / Scope

[个人非商业使用许可](LICENSE)仅适用于 Shiny Pilot 原创部分。[第三方组件及修改后的 MPL 源码](THIRD_PARTY_NOTICES.md)保留各自的许可和权利。项目与任天堂、Game Freak 及 The Pokémon Company 无隶属关系。

The [project license](LICENSE) applies only to original Shiny Pilot material. [Third-party terms](THIRD_PARTY_NOTICES.md) govern their respective components, including modified MPL sources. The project is unaffiliated with Nintendo, Game Freak or The Pokémon Company.
