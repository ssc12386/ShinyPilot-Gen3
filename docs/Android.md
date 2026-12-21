# Android 0.1.9 · 双屏使用说明 / Dual-screen guide

[下载 APK / Downloads](https://github.com/ssc12386/ShinyPilot-Gen3/releases/tag/android-v0.1.9) · [English](#english) · [Windows](../README.md) · [版权和源码 / Notices & source](../THIRD_PARTY_NOTICES.md)

## 中文

适用于 Android 8.0 及以上的 ARM64 或 x86-64 设备。上屏显示游戏，下屏操作工具。此版本静音。支持红宝石、蓝宝石、绿宝石、火红和叶绿。

### 只需安装一个 APK

先看自己的游戏地区，再选工具的界面语言。比如，美版绿宝石配中文菜单，下载文件名末尾为 `US-ZH.apk` 的版本。工具语言不会改变游戏文字。

| 游戏地区 / Game region | 简体中文界面 | English UI |
| --- | --- | --- |
| 日版 / Japan | JP-ZH | JP-EN |
| 美版 / USA | US-ZH | US-EN |

### 开始游戏和刷闪

1. 在「我的游戏」选择游戏。首次打开时选择自己备份的原版 v1.0 `.gba` 文件，先解压，文件名不限。
2. 需要接着已有进度玩时，打开「更多」里的「导入存档」，选择该游戏的 128 KB `.sav`。已有进度请先导出备份。之后可以直接继续游戏。
3. 以甜甜香气为例，带上会这招的宝可梦，站在普通草丛里。点「刷闪」，选「甜甜香气」，按提示设置条件并读取当前位置。工具可以自动打开队伍菜单选招。冲浪、狩猎地带和特殊天气尚未验证。
4. 在预测列表里点选一行，确认后等待过帧。对照游戏中的实际结果，命中后继续游戏并自行捕捉。钓鱼、定点、孵蛋请按各自的站位说明操作。

### 带走存档

先用**游戏菜单里的保存**，等保存结束，再在「更多」里选「导出存档」，选择保存位置和文件名。工具的「保存并退出」用于恢复现场，导出的 `.sav` 只包含游戏内已保存的进度。四款 APK 的数据彼此独立，切换版本或卸载前请先导出，保留原始备份。

## English

Android 8.0 or newer, ARM64 or x86-64. The game runs on the upper display and the controls appear on the lower display. Audio is muted. Ruby, Sapphire, Emerald, FireRed and LeafGreen are supported.

1. Choose one APK from the table above. Match **JP/US** to the game region and **ZH/EN** to the interface language. The game language stays the same.
2. Select a title in **My games**. On first launch, choose your own uncompressed, original v1.0 `.gba`. The filename does not matter.
3. To continue from a cartridge save, back up any existing progress and use **More → Import** to select the matching 128 KB `.sav`. You can resume without importing again.
4. For Sweet Scent, stand in ordinary grass with a party member that knows the move. Tap **Hunt**, choose **Sweet Scent**, set filters and tap **Read position**. The app can select the move for you. Surfing, the Safari Zone and special weather are outside the tested scope.
5. Choose a prediction and confirm. Wait for the result, resume and catch the Pokémon. Follow the on-screen position guides for fishing, static encounters and eggs.
6. **Save in the game** and let it finish. Use **More → Export** to choose a destination and file name. **Save & exit** preserves a session separately. Only the in-game save is exported. Back up before uninstalling or changing editions. Each APK stores progress independently.

## mGBA

mGBA © 2013–2026 Jeffrey Pfau · Libretro contributors · [MPL 2.0](../licenses/MPL-2.0.txt) · [对应核心源码 ZIP / Matching core source ZIP](https://codeload.github.com/libretro/mgba/zip/0756cfb071bf1031b60777cfa02efa360a015c32)

四款 APK 内均有 `assets/MPL.txt`。Each APK includes the license in `assets/MPL.txt`. [组件声明和校验值 / Notices and checksums](../THIRD_PARTY_NOTICES.md)
