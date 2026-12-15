# Shiny Pilot · 三代自动刷闪工具 0.0.5

[中文操作说明](#中文) · [English instructions](#english) · [使用许可 / License](LICENSE)

**Windows · 日版与美版 · 无需激活码 · 仅限个人非商业使用**
**Windows · Japanese and US games · No activation code · Personal non-commercial use only**

本工具可预测三代野生遇敌、定点目标和孵蛋结果，也可生成指定表里 ID 的新存档。请自备游戏和模拟器。

Shiny Pilot predicts wild encounters, static encounters and egg results in Gen III games. It can also start a new save with target Trainer and Secret IDs. Supply your own game and emulator files.

## 中文

**先把 `.gba` 游戏文件放进对应的 `work` 文件夹，再在工具里导入 `.sav` 存档。** 这个版本没有「导入游戏」按钮。「导入存档」只用来选择存档文件。

### 1. 准备游戏和模拟器

1. 在 Windows 上安装带 Tkinter 的 Python 3.12。完整解压下载包，打开能看到 `Start-JP.cmd` 和 `Start-US.cmd` 的文件夹。下面的路径都从这里开始。
2. 按游戏版本选目录。日版游戏用 `jp`，美版游戏用 `us`。界面语言可在顶部单独切换，按提示重新打开工具即可。
3. 准备支持 Lua 的 VBA-RR v24，测试使用的是 svn480-LRC4。把 `vba-rr.exe`、`lua5.1.dll` 和 `lua51.dll` 这三个文件复制到日版的 `jp\emulator\vba-rr\` 或美版的 `us\emulator\vba-rr\`。建议使用独立副本，工具会在这里写入模拟器配置和存档。
4. 在资源管理器里显示文件扩展名。复制你自己的游戏文件，按下表改名并放好。只需准备想玩的那一款。美版请使用受支持的原版 v1.0。

**找不到文件夹时**，可以手动新建，也可以先双击对应的启动脚本。首次启动会自动创建目录。如果提示缺少文件，选择「否」，放好后再启动。

| 游戏 | 日版路径 | 美版路径 |
| --- | --- | --- |
| 红宝石 | `jp\work\ruby_jp.gba` | `us\work\ruby_us.gba` |
| 蓝宝石 | `jp\work\sapphire_jp.gba` | `us\work\sapphire_us.gba` |
| 绿宝石 | `jp\work\emerald_jp.gba` | `us\work\emerald_us.gba` |
| 火红 | `jp\work\firered_jp.gba` | `us\work\firered_us.gba` |
| 叶绿 | `jp\work\leafgreen_jp.gba` | `us\work\leafgreen_us.gba` |

**以日版绿宝石为例**，把游戏副本改名为 `emerald_jp.gba`，放进 `jp\work\`，然后双击 `Start-JP.cmd`。美版绿宝石则用 `us\work\emerald_us.gba` 和 `Start-US.cmd`。改文件名不会改变游戏的语言或版本。

### 2. 打开存档并开始刷闪

1. 先备份原始 `.sav`。启动工具后，先打开需要的功能页，再在右上角选择对应游戏。切换功能页后请再核对一次游戏名。点击「导入存档」选择这个游戏的 `.sav`，再点「打开游戏 / 手动定位」，在模拟器里继续游戏。
2. 按对应模式停在下面的画面。保持游戏画面不动，回到工具点击「读取当前位置」。
   - **野生刷闪 · 甜甜香气**　站在可以遇敌的地方，打开队伍菜单，让光标停在「甜甜香气」上，先别按 A。
   - **野生刷闪 · 钓鱼**　将钓竿登记到 SELECT，关闭菜单，面朝水格，先别按 SELECT。刷 119 号道路的丑丑鱼时，如果日志提示「普通钓点」，换一个水格再读。
   - **定点刷闪**　点「全部定点目标与刷法」，双击目标查看站位。例如刷绿宝石的游走拉帝亚斯或拉帝欧斯时，等妈妈询问电视里的颜色，红色和蓝色两个选项都出现就停手，不要自己选色。
   - **孵蛋刷闪**　先寄存两只可以生蛋的宝可梦，队伍至少留一个空位。打开「查看孵蛋站位图与刷法」，按当前游戏和生蛋或领蛋阶段站好。
3. 设置目标和筛选条件。只找闪光时勾选「仅闪光」，修改条件后点「按条件重新筛选」。预测表出现结果后，选中一行，点「刷选中目标」。执行期间不要操作模拟器。
4. 绿宝石孵蛋若从生蛋前开始，需要先选生蛋目标，等工具列出领取结果后再选一次。其他目标按运行日志提示完成捕捉或领取。

**表里 ID** 单独使用。该功能从新游戏开始，不需要导入旧存档。在「表里 ID」页设置目标 ID、主角名和性别，点击「开始刷取」。等工具验证完成后，去 `jp\output\` 或 `us\output\` 取新存档。

### 3. 保存并带走进度

捕捉或领取后，先在游戏菜单里保存，等待保存完成，再关闭模拟器。在重新打开游戏或导入其他存档之前，把下面目录中刚更新的 `.sav` 复制到工具文件夹以外，另起一个文件名。源码版没有单独的「导出存档」按钮。

- **野生和定点**　日版在 `jp\emulator\vba-rr\battery\`，美版在 `us\emulator\vba-rr\battery\`。例如日版绿宝石保存后，复制 `emerald_jp.sav`。
- **孵蛋**　打开 `jp\egg_sessions\` 或 `us\egg_sessions\`，在本次会话的 `vba-rr\battery\` 中找到游戏同名的 `.sav`。可按修改时间核对。会话里的 `input.sav` 是导入时的副本。

下次继续时，导入刚才另存的 `.sav`，重新读取当前位置。模拟器的 `.sgm` 即时存档不能用作 `.sav`。

### 4. 游戏无法识别时

- 检查启动脚本、文件夹和游戏版本是否一致，文件名末尾只能有一个 `.gba`。压缩包要先解压。
- 提示缺少模拟器文件时，检查三个文件是否直接放在 `vba-rr` 里，避免多套一层目录。
- 在解压目录打开 PowerShell，日版运行 `py -3 run.py jp --check`，美版运行 `py -3 run.py us --check`。如果没有 `py` 命令，可把 `py -3` 换成 `python`。文件检查通过后，再打开游戏确认模拟器连接。

## English

**Copy the `.gba` game file into the correct `work` folder first. Then use Import save to select a `.sav` file.** This build has no Import game button. You add games through Windows File Explorer.

### 1. Set up your game and emulator

1. Install Python 3.12 with Tkinter on Windows. Extract the entire ZIP. Open the folder containing `Start-JP.cmd` and `Start-US.cmd`. All paths below start in this folder.
2. Choose `jp` for a Japanese game or `us` for a US game. The interface language is a separate setting. If the app starts in Chinese, select **English** in the language menu at the top and accept the restart prompt.
3. Use a Lua-enabled copy of VBA-RR v24. The tested build is svn480-LRC4. Copy `vba-rr.exe`, `lua5.1.dll` and `lua51.dll` into `jp\emulator\vba-rr\` or `us\emulator\vba-rr\`. Use a separate copy for Shiny Pilot because it writes settings and saves in this directory.
4. Turn on file name extensions in File Explorer. Make a copy of your own game file, rename it and put it at the path shown below. You only need the game you want to play. Use the supported v1.0 revision for US games.

**If a folder is missing**, create it yourself or run the matching launcher once. The launcher creates the folders automatically. If it reports missing files, choose **No**, copy the files into place and launch it again.

| Game | Japanese file path | US file path |
| --- | --- | --- |
| Ruby | `jp\work\ruby_jp.gba` | `us\work\ruby_us.gba` |
| Sapphire | `jp\work\sapphire_jp.gba` | `us\work\sapphire_us.gba` |
| Emerald | `jp\work\emerald_jp.gba` | `us\work\emerald_us.gba` |
| FireRed | `jp\work\firered_jp.gba` | `us\work\firered_us.gba` |
| LeafGreen | `jp\work\leafgreen_jp.gba` | `us\work\leafgreen_us.gba` |

**For example**, rename your copy of Japanese Emerald to `emerald_jp.gba`, place it in `jp\work\` and double-click `Start-JP.cmd`. For US Emerald, use `us\work\emerald_us.gba` and `Start-US.cmd`. Renaming a file cannot change its region or revision.

### 2. Load a save and start a hunt

1. Back up your original `.sav`. Open the tab for your hunt and select the game at the top right. Check the game again whenever you switch tabs. Click **Import save**, choose the matching `.sav`, then click **Open game / set up by hand**. Continue your game in the emulator.
2. Follow the setup for your mode below. Leave the game on that screen, switch back to Shiny Pilot and click **Read current position**.
   - **Wild shiny · Sweet Scent** — Stand where wild encounters are possible. Open the party menu and highlight Sweet Scent without pressing A.
   - **Wild shiny · Fishing** — Register the rod to SELECT, close the menus and face the water. Do not cast yet. When hunting Feebas on Route 119, try another water tile and read again if the log identifies a regular fishing spot.
   - **Static shiny** — Open **All targets & how-to** and double-click a target for positioning instructions. For roaming Latias or Latios in Emerald, leave Mom’s question about the color on TV open with both Red and Blue visible. Let the tool choose the color.
   - **Breeding** — Leave two compatible parents at the Day Care and keep at least one party slot free. Open **Breeding guide & positions** and follow the instructions for your game and egg stage.
3. Set your target and filters. Tick **Shiny only** if desired. After changing filters, click **Filter again**. Select a row in the predictions and click **Hunt selected target**. Leave the emulator alone while the tool runs.
4. In Emerald, if you start before the egg is generated, select a generation target first. When the pickup predictions appear, select a second target. For other hunts, follow the log and catch or receive your Pokémon when prompted.

**Trainer ID** starts a new game. Skip the save import. On the **Trainer ID** tab, set the target IDs, player name and gender, then click **Start**. Once verification finishes, find the new save in `jp\output\` or `us\output\`.

### 3. Keep your progress

After catching or receiving your Pokémon, save from the in-game menu. Wait for saving to finish, then close the emulator. Before reopening the game or importing another save, copy the updated `.sav` to a separate folder outside Shiny Pilot and give it a new name. This source build has no separate Export save button.

- **Wild and static hunts** — Open `jp\emulator\vba-rr\battery\` or `us\emulator\vba-rr\battery\`. For US Emerald, copy `emerald_us.sav`.
- **Breeding** — In `jp\egg_sessions\` or `us\egg_sessions\`, open the folder for your session, then `vba-rr\battery\`. Find the `.sav` matching your game and check the modification time. The session’s `input.sav` contains the original imported progress.

Next time, import the copy you just saved and read your position again. An emulator save state (`.sgm`) cannot be used as a `.sav` file.

### 4. If your game is missing

- Check that the launcher, folder and game region match. Extract compressed files first and make sure the file name ends in exactly one `.gba`.
- If emulator files are missing, check that all three files are directly inside the `vba-rr` folder, with no extra subfolder.
- Open PowerShell in the extracted folder. Run `py -3 run.py jp --check` for Japanese games or `py -3 run.py us --check` for US games. If `py` is unavailable, replace `py -3` with `python`. After the file check passes, open a game to test the emulator connection.

## 测试 / Tests

在 Windows 上从解压目录运行。部分测试需要额外的本地游戏文件、存档或校准记录，缺少时会跳过。

Run these commands from the extracted folder on Windows. Tests that require missing game files, saves or calibration data will be skipped.

```powershell
py -3 -m unittest discover -s jp/tests -t jp
py -3 -m unittest discover -s us/tests -t us
```

## 使用范围 / Scope

本仓库仅提供工具源码、配置模板和测试。游戏 ROM、游戏画面素材、模拟器、存档和商业授权后台均不包含在内。项目与任天堂、Game Freak 及 The Pokémon Company 无隶属关系。

This repository contains utility source, default settings and tests. It excludes ROMs, game artwork, emulator binaries, game saves and commercial licensing services. This is an independent project unaffiliated with Nintendo, Game Freak or The Pokémon Company.
