# Shiny Pilot · 三代自动刷闪工具 0.0.5

[中文](#中文) · [English](#english) · [发布页 / Releases](https://github.com/ssc12386/ShinyPilot-Gen3/releases/latest) · [许可 / License](LICENSE)

| Windows x64 | 下载 / Download | 支持的游戏地区 / Regions |
| --- | --- | --- |
| Windows 10 / 11 | [标准版 · Standard EXE](https://github.com/ssc12386/ShinyPilot-Gen3/releases/download/v0.0.5/ShinyPilot-Gen3-0.0.5-Win10-11-x64-JP-US.exe) | 日版 JP + 美版 US |
| Windows 7 SP1 | [兼容测试版 · Compatibility test EXE](https://github.com/ssc12386/ShinyPilot-Gen3/releases/download/v0.0.5/ShinyPilot-Gen3-0.0.5-Win7-SP1-x64-JP-US.exe) | 日版 JP + 美版 US |

**游戏 ROM 需自备。只需下载对应系统的一个 EXE。**
**Bring your own ROM. Download one EXE for your Windows version.**

## 中文

两个 EXE 都能切换日版和美版，支持红宝石、蓝宝石、绿宝石、火红、叶绿。界面可选中文或英文。无需激活码，仅限个人非商业使用。

### 选择下载

Windows 10 / 11 64 位用户下载标准版。Windows 7 SP1 64 位用户下载兼容测试版。只需其中一个 EXE。两个版本均已在 Windows 11 上测试，Windows 7 和 Windows 10 尚未真机验证。程序内含运行环境、VBA-RR 和站位参考图，不含游戏 ROM 或存档。

### 第一次使用

1. 把 EXE 放在有写入权限的文件夹，双击打开。在右上角选择「日版」或「美版」，与自己的游戏文件保持一致。切换地区时工具会重新打开。
2. 将自己备份的原版 v1.0 游戏解压为 .gba，直接拖入窗口。文件名不限。也可以右键「一键导出」，点「选择游戏或存档…」。如果提示版本不符，请检查游戏地区和版本，改名不会改变版本。
3. 备份原始 .sav。选择功能页和对应游戏，点击「导入存档」，再点「打开游戏 / 手动定位」，在模拟器里继续游戏。也可以在对应功能页把一份 .gba 和一份 .sav 一起拖进窗口。

### 读取位置并选择目标

- 野生刷闪 · 甜甜香气　站在可遇敌的位置，打开队伍菜单，把光标放在「甜甜香气」上，先别按 A。
- 野生刷闪 · 钓鱼　将钓竿登记到 SELECT，面朝水格，先别甩竿。119 号道路刷丑丑鱼时，如果日志提示「普通钓点」，换一个水格再读。
- 定点刷闪　打开「全部定点目标与刷法」，双击目标查看站位图。红宝石和蓝宝石刷御三家时，在 101 号道路面对博士的背包，先别按 A。需要重启换种子时，先在背包旁用游戏菜单保存。
- 孵蛋刷闪　按「查看孵蛋站位图与刷法」准备亲代和队伍空位。绿宝石从生蛋前开始时，先选择生蛋目标，等领取预测表出现后再选择领取目标。

保持对应画面，点击「读取当前位置」。可勾选「仅闪光」并设置筛选条件。需要调整时点「按条件重新筛选」。选中预测表里的一行，点击「刷选中目标」。执行期间请勿操作模拟器。

表里 ID 从新游戏开始。打开「表里 ID」页，设置目标 ID、主角名和性别，点击「开始刷取」。无需导入原来的存档。

### 导出与更新

捕捉或领取后，先在游戏菜单里保存。等保存完成，再回工具点击「一键导出」。导出的 .sav 放在 EXE 同目录下的「导出存档」文件夹。右键该按钮可以另存为或打开导出目录。表里 ID 刷取完成并通过验证后也可导出。

更新前请保存并导出进度，关闭旧程序和模拟器。不同系统版本使用独立的数据目录。切换版本后重新导入对应游戏和 .sav，再读取当前位置。模拟器即时存档 .sgm 不能代替 .sav。

### 从源码运行

下载源码后解压到可写目录。建议使用 Windows 64 位 Python 3.12 和 Tkinter。需要拖放时安装 tkinterdnd2。源码包不含模拟器、游戏或完整站位图。请将自己准备的 Lua 版 VBA-RR v24 的 vba-rr.exe、lua5.1.dll、lua51.dll 放进 jp/emulator/vba-rr/ 或 us/emulator/vba-rr/。双击 Start-JP.cmd 或 Start-US.cmd。也可以把游戏文件放进 jp/work/ 或 us/work/ 后启动。源码版的「导出存档」目录在项目根目录。

## English

Both executables support Japanese and US copies of Ruby, Sapphire, Emerald, FireRed and LeafGreen. The interface is available in English and Chinese. No activation code is required. Personal, non-commercial use only.

### Choose a download

Download the standard edition for 64-bit Windows 10 or 11, or the compatibility test edition for 64-bit Windows 7 SP1. You only need one EXE. Both editions were tested on Windows 11. Native Windows 7 and 10 testing is still pending. Each EXE includes the runtime, VBA-RR and position guides. Supply your own ROM and save.

### First launch

1. Put the EXE in a writable folder and run it. Choose JP or US at the top right to match your game. The app restarts when you change regions.
2. Drag your own extracted, original v1.0 .gba file into the window. Any filename works. You can also right-click Quick export and choose **Select game or save…**. If the app rejects a file, check its region and revision.
3. Back up your original .sav. Choose the tab and game, click Import save, then Open game / set up by hand. Continue in the emulator. You can also drop one .gba and its matching .sav together on the selected tab.

### Read the position and choose a target

- Wild shiny · Sweet Scent — Stand where encounters are possible. Highlight Sweet Scent in the party menu without pressing A.
- Wild shiny · Fishing — Register a rod to SELECT. Face the water and wait before casting. For Feebas on Route 119, try another tile if the log reports a regular fishing tile.
- Static shiny — Double-click an entry in the target guide to see the required position. For Ruby and Sapphire starters, face Professor Birch’s bag on Route 101 without pressing A. Save in game beside the bag before using the restart and reseed option.
- Breeding — Use Breeding guide & positions to check parent and party requirements. In Emerald, when starting before an egg is generated, choose the generation target first and the pickup target second.

Keep the game on the indicated screen and click Read current position. Set Shiny only and any other filters. Click Filter again after changing conditions. Select a prediction and click Hunt selected target. Leave the emulator alone during the hunt.

Trainer ID starts a new game. Set the Trainer ID, Secret ID, player name and gender, then click Start. No existing save is needed.

### Export and update

After catching or receiving your Pokémon, save in the game and wait for saving to finish. Click Quick export to write a .sav to the 导出存档 folder beside the EXE. Right-click Quick export to choose Save as… or open the folder. Trainer ID saves can be exported after verification.

Before updating, save and export your progress and close the old app and emulator. The two Windows editions keep separate data. Import the game and .sav again when switching editions, then read the current position. An emulator .sgm state cannot replace a .sav file.

### Run from source

Extract the source into a writable folder. Python 3.12 for Windows x64 with Tkinter is recommended. Install tkinterdnd2 for drag and drop. The source archive excludes emulator binaries, games and the full set of position guides. Place your own Lua-enabled VBA-RR v24 files (vba-rr.exe, lua5.1.dll and lua51.dll) in jp/emulator/vba-rr/ or us/emulator/vba-rr/. Run Start-JP.cmd or Start-US.cmd. You may also place game files in jp/work/ or us/work/ before launch. Source builds export to 导出存档 in the project root.

## 测试 / Tests

在 Windows 上从项目根目录运行。部分测试需要本地游戏、存档或校准记录。
Run from the project root on Windows. Tests that depend on missing local ROMs, saves or calibration data are skipped.

```powershell
py -3 -m unittest discover -s jp/tests -t jp
py -3 -m unittest discover -s us/tests -t us
```

## 使用范围 / Scope

[个人非商业使用许可](LICENSE)适用于 Shiny Pilot 的原创代码和文档。第三方组件保留各自的许可。项目与任天堂、Game Freak 及 The Pokémon Company 无隶属关系。

The [personal non-commercial license](LICENSE) covers Shiny Pilot’s original code and documentation. Third-party components retain their own licenses. This project is unaffiliated with Nintendo, Game Freak or The Pokémon Company.
