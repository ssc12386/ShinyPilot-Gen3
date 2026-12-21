"""Graphical front-end for gba-agent (no command typing needed).

Left: target conditions. Right: predicted targets table + run log.
"Search" lists targets; pick a row and press "Run" to hit exactly that one.
All RNG work is done by main.py; this window only builds its options.
"""
import json
import os
import queue
import subprocess
import sys
import threading
import time
import uuid
import tkinter as tk
from tkinter import ttk, messagebox

from app_paths import ROOT
if not getattr(sys, 'frozen', False):
    sys.path.insert(0, ROOT)

from rng.pokemon import NATURES_ZH, NATURES_EN  # noqa: E402
import ability_names as abilities
from frame_range import DEFAULT_FRAMES, parse_frames
from i18n import L, APP_NAME, LANG, child_env  # noqa: E402

PYTHON = sys.executable.replace("pythonw.exe", "python.exe")
# display name -> (main.py --game, game code, ROM, default map)
GAMES = {
    L("红宝石 (日版)", "Ruby (JP)"): ("ruby", "AXVJ", os.path.join(ROOT, "work", "ruby_jp.gba"), (0, 19)),
    L("蓝宝石 (日版)", "Sapphire (JP)"): ("sapphire", "AXPJ", os.path.join(ROOT, "work", "sapphire_jp.gba"), (0, 19)),
    L("绿宝石 (日版)", "Emerald (JP)"): ("emerald", "BPEJ", os.path.join(ROOT, "work", "emerald_jp.gba"), (0, 19)),
    L("火红 (日版)", "FireRed (JP)"): ("firered", "BPRJ", os.path.join(ROOT, "work", "firered_jp.gba"), (3, 20)),
    L("叶绿 (日版)", "LeafGreen (JP)"): ("leafgreen", "BPGJ", os.path.join(ROOT, "work", "leafgreen_jp.gba"), (3, 20)),
}
def import_game_file(path):
    import tempfile
    with open(path, "rb") as source:
        data = source.read(16 * 1024 * 1024 + 1)
    for label, (_, code, dest, _) in GAMES.items():
        if data[0xac:0xb0] == code.encode("ascii"):
            size = (8 if code.startswith("AX") else 16) * 1024 * 1024
            if len(data) != size or data[0xbc] != 0 or (sum(data[0xa0:0xbe]) + 0x19) % 256:
                break
            if os.path.isfile(dest):
                with open(dest, "rb") as old:
                    if old.read(len(data) + 1) == data:
                        return label
                raise ValueError(L("该游戏已有不同的文件，未覆盖。", "A different file already exists for this game."))
            with tempfile.NamedTemporaryFile(dir=os.path.dirname(dest), delete=False) as tmp:
                tmp_path = tmp.name
                try:
                    tmp.write(data)
                    tmp.close()
                    os.rename(tmp_path, dest)
                finally:
                    if os.path.exists(tmp_path):
                        os.remove(tmp_path)
            return label
    raise ValueError(L("请选择日版原版 v1.0 的 .gba 文件。", "Select an original Japanese v1.0 .gba file."))


STATS = [("hp", "HP"), ("atk", L("攻击", "Atk")), ("def", L("防御", "Def")), ("spa", L("特攻", "SpA")), ("spd", L("特防", "SpD")), ("spe", L("速度", "Spe"))]
ZH_NAMES = {286: "土狼犬", 183: "玛力露", 290: "刺尾虫", 304: "傲骨燕", 309: "长翅鸥", 288: "蛇纹熊",
            289: "直冲熊", 43: "走路草",
            # Kanto (internal id == national dex for #1-251)
            10: "绿毛虫", 13: "独角虫", 16: "波波", 17: "比比鸟", 19: "小拉达", 20: "拉达", 21: "烈雀",
            23: "阿柏蛇", 25: "皮卡丘", 27: "穿山鼠", 29: "尼多兰", 32: "尼多朗", 37: "六尾", 39: "胖丁",
            41: "超音蝠", 44: "臭臭花", 46: "派拉斯", 48: "毛球", 54: "可达鸭", 56: "猴怪", 58: "卡蒂狗",
            60: "蚊香蝌蚪", 63: "凯西", 69: "喇叭芽", 74: "小拳石", 77: "小火马", 81: "小磁怪", 84: "嘟嘟",
            92: "鬼斯", 93: "鬼斯通", 96: "催眠貘", 100: "霹雳电球", 102: "蛋蛋", 104: "卡拉卡拉",
            111: "独角犀牛", 113: "吉利蛋", 114: "蔓藤怪", 115: "袋兽", 123: "飞天螳螂", 127: "凯罗斯",
            128: "肯泰罗", 132: "百变怪"}
# Chinese names by Japanese ROM name, for the cave / building species (the
# internal ids of Hoenn species differ from the dex, so the ROM name is the key).
ZH_BY_JP = dict(pair.split("=") for pair in (
    "アサナン=玛沙那 アブソル=阿勃梭鲁 アメタマ=溜溜糖球 アンノーン=未知图腾 アーボック=阿柏怪 イトマル=圆丝蛛 "
    "イルミーゼ=甜甜萤 イワーク=大岩蛇 ウツドン=口呆花 ウパー=乌波 ウリムー=小山猪 エアームド=盔甲鸟 エイパム=长尾怪手 "
    "エネコ=向尾喵 エレブー=电击兽 オオスバメ=大王燕 オコリザル=火暴猴 オタチ=尾立 オドシシ=惊角鹿 オニドリル=大嘴雀 "
    "カクレオン=变隐龙 カゲボウズ=怨影娃娃 カラサリス=甲壳茧 ガラガラ=嘎啦嘎啦 キノココ=蘑蘑菇 キリンリキ=麒麟奇 "
    "ギャロップ=烈焰马 クチート=大嘴娃 クヌギダマ=榛果球 グライガー=天蝎 グラエナ=大狼犬 コクーン=铁壳蛹 ココドラ=可可多拉 "
    "コドラ=可多拉 コノハナ=长鼻叶 コータス=煤炭龟 ゴクリン=溶食兽 ゴニョニョ=咕妞妞 ゴマゾウ=小小象 ゴルダック=哥达鸭 "
    "ゴルバット=大嘴蝠 ゴローン=隆隆石 ゴーリキー=豪力 サボネア=刺球仙人掌 サマヨール=彷徨夜灵 サンドパン=穿山王 "
    "ザングース=猫鼬斩 ジュゴン=白海狮 ジュペッタ=诅咒娃娃 スリーパー=引梦貘人 ソルロック=太阳岩 ソーナノ=小果然 "
    "ソーナンス=果然翁 タツベイ=宝贝龙 タネボー=橡实果 タマザラシ=海豹球 ダグトリオ=三地鼠 チャーレム=恰雷姆 チリーン=风铃铃 "
    "チルタリス=七夕青鸟 チルット=青绵鸟 ツチニン=土居忍士 ディグダ=地鼠 デリバード=信使鸟 デルビル=戴鲁比 トランセル=铁甲蛹 "
    "トロピウス=热带龙 ドガース=瓦斯弹 ドゴーム=吼爆弹 ドンメル=呆火驼 ドードリオ=嘟嘟利 ドーブル=图图犬 ナックラー=大颚蚁 "
    "ナマケロ=懒人獭 ニドリーナ=尼多娜 ニドリーノ=尼多力诺 ニャース=喵喵 ニューラ=狃拉 ネイティ=天然雀 ネイティオ=天然鸟 "
    "ネンドール=念力土偶 ノコッチ=土龙弟弟 ハスブレロ=莲帽小童 ハスボー=莲叶童子 ハネッコ=毽子草 ハブネーク=饭匙蛇 "
    "ハリテヤマ=铁掌力士 バネブー=跳跳猪 バルビート=电萤虫 パウワウ=小海狮 パッチール=晃晃斑 パラセクト=派拉斯特 "
    "ヒマナッツ=向日种子 ヒメグマ=熊宝宝 ピッピ=皮皮 ブルー=布鲁 ブーバー=鸭嘴火兽 プラスル=正电拍拍 ヘラクロス=赫拉克罗斯 "
    "ベトベター=臭泥 ベトベトン=臭臭泥 ペルシアン=猫老大 ホーホー=咕咕 マイナン=负电拍拍 マクノシタ=幕下力士 "
    "マグマッグ=熔岩虫 マタドガス=双弹瓦斯 マユルド=盾甲茧 マルマイン=顽皮雷弹 ミルタンク=大奶罐 ムウマ=梦妖 メリープ=咩利羊 "
    "モルフォン=摩鲁蛾 ヤジロン=天秤偶 ヤドラン=呆壳兽 ヤドン=呆呆兽 ヤミカラス=黑暗鸦 ヤミラミ=勾魂眼 ヤンヤンマ=蜻蜻蜓 "
    "ユキワラシ=雪童子 ユンゲラー=勇基拉 ヨマワル=夜巡灵 ヨーギラス=幼基拉斯 ライボルト=雷电兽 ラクライ=落雷兽 "
    "ラルトス=拉鲁拉丝 ルナトーン=月石 レアコイル=三合一磁怪 レディバ=芭瓢虫 ロゼリア=毒蔷薇 ワンリキー=腕力 "
    "ズバット=超音蝠 イシツブテ=小拳石 コイル=小磁怪 ビリリダマ=霹雳电球 ピカチュウ=皮卡丘 ゴース=鬼斯 ゴースト=鬼斯通 "
    "カラカラ=卡拉卡拉 パラス=派拉斯 クラブ=大钳蟹 コダック=可达鸭 ヤミラミ=勾魂眼").split())


def zh_name(sp, jp):
    """Species name in the display language: English by internal id; Chinese
    by id for the original list, else by ROM name."""
    if LANG == "en":
        from rng.names_en import species_en
        return species_en(sp) or jp or ""
    from rng.names_zh import species_zh
    return species_zh(sp) or ZH_NAMES.get(sp) or ZH_BY_JP.get(jp or "", jp or "")


def species_label(sp, jp):
    """The species name in the display language only (Chinese / English)."""
    return zh_name(sp, jp)


NOFLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0)

# palette: white cards on a pale page, navy tabs, one blue for the main actions
NAVY, NAVY_DK = "#1f3354", "#1f2633"
BG, PANEL, PANEL_HD, LINE = "#f3f5f9", "#ffffff", "#f1f3f7", "#d8dde7"
BLUE, BLUE_DK, RED = "#1764e8", "#1250c0", "#d9534f"
ROW_A, ROW_B, SEL = "#ffffff", "#fafbfd", "#dce8fd"
MUTED, GREEN, ORANGE = "#6b7280", "#16a34a", "#f59e0b"
FONT = "Microsoft YaHei UI"


def map_species(game, method="scent"):
    """Species for the map where this game's current save will be hunted
    (method: 'scent' = Sweet Scent, 'fish' = fishing).
    Returns (title, info_text, [(label, species_id)])."""
    if not os.path.isfile(GAMES[game][2]):
        return (L("尚未导入游戏", "Game not imported"),
                L("请把对应的 .gba 游戏文件拖进窗口。",
                  "Drop the matching .gba game into the window."), [])
    if method == "fish":
        return fish_species(game)
    return scent_species(game)


ROD_RANGES = ((0, 2), (2, 5), (5, 10))          # fishing table slots of the Old / Good / Super Rod


def fish_species(game):
    """Fishing: the fishing table of the map the save stands on."""
    _, code, rom_path, _default = GAMES[game]
    sav = os.path.splitext(rom_path)[0] + ".sav"
    try:
        from rng.rom_data import RomData
        from automation.save_info import read_save
        from rng.fishing_model import ROD_NAMES
        if not os.path.exists(sav):
            return L("当前位置（还没有存档）", "Current location (no save yet)"), L("请先点击「导入存档」，也可以直接拖入 .sav 文件。", "Click Import save or drop a .sav file."), []
        info = read_save(sav)
        rom = RomData(rom_path)
        g, n = info["map"]
        where = rom.map_name(g, n)
        text = f"TID {info['tid']:05d}"
        table = rom.fishing_table(g, n)
        if not table:
            return (L(f"当前位置：{where}", f"Current location: {where}"),
                    text + L("\n⚠ 存档所在的地图钓不到鱼；在游戏里走到能钓鱼的水边，再点「读取当前位置」", "\n⚠ No fishing on the saved map; walk to water where you can fish in the game, then click “Read current position”"), [])
        rods = {}
        for rod, (a, b) in enumerate(ROD_RANGES):
            for sp, *_ in table[a:b]:
                rods.setdefault(sp, [])
                if rod not in rods[sp]:
                    rods[sp].append(rod)
        def rods_text(rs):
            return "/".join(ROD_NAMES[r].replace("钓竿", "").replace(" Rod", "") for r in rs)
        out = [(L(f"{species_label(sp, rom.name(sp))}（{rods_text(rs)}）", f"{species_label(sp, rom.name(sp))} ({rods_text(rs)})"), sp)
               for sp, rs in rods.items()]
        return L(f"当前位置：{where}", f"Current location: {where}"), text, out
    except Exception as e:
        return L("当前位置", "Current location"), L(f"读取存档失败: {e}", f"Could not read the save: {e}"), []


def scent_species(game):
    """Sweet Scent: the land / surfing table where the save will be hunted."""
    _, code, rom_path, _default = GAMES[game]
    sav = os.path.splitext(rom_path)[0] + ".sav"
    rates = [20, 20, 10, 10, 10, 10, 5, 5, 4, 4, 1, 1]
    try:
        from rng.rom_data import RomData
        from automation.save_info import read_save, hunt_map
        if not os.path.exists(sav):
            return L("当前位置（还没有存档）", "Current location (no save yet)"), L("请先点击「导入存档」，也可以直接拖入 .sav 文件。", "Click Import save or drop a .sav file."), []
        info = read_save(sav)
        rom = RomData(rom_path)
        where = rom.map_name(*info["map"])
        hm = hunt_map(rom, info)
        text = f"TID {info['tid']:05d}"
        if not hm:
            return L("当前位置（附近没有遇敌地点）", "Current location (no encounter area nearby)"), text + L("\n⚠ 附近找不到能遇到野生宝可梦的地图（草丛 / 洞窟 / 室内）", "\n⚠ No map with wild Pokémon nearby (grass / cave / indoors)"), []
        g, n, how = hm
        water = L("冲浪", "Surf") in how
        if water:
            text += L("\n存档在冲浪水面上：用水上遭遇表", "\nSaved on water (surfing): the surfing table is used")
            rates = [60, 30, 5, 4, 1]
        elif how != L("当前地图", "current map"):
            text += L(f"\n→ 会{how}到 {rom.map_name(g, n)}", f"\n→ {how} → {rom.map_name(g, n)}")
        table = (rom.water_table(g, n) if water else rom.land_table(g, n)) or []
        out, seen = [], set()
        for sp, *_ in table:
            if sp in seen:
                continue
            seen.add(sp)
            rate = sum(rates[i] for i, t in enumerate(table) if t[0] == sp)
            out.append((f"{species_label(sp, rom.name(sp))}  {rate}%", sp))
        return L(f"当前位置：{rom.map_name(g, n)}{'·水上' if water else ''}", f"Current location: {rom.map_name(g, n)}{' · water' if water else ''}"), text, out
    except Exception as e:
        return L("当前位置", "Current location"), L(f"读取存档失败: {e}", f"Could not read the save: {e}"), []


class Panel(tk.Frame):
    """White card with a thin border and a bold title."""
    def __init__(self, parent, title):
        super().__init__(parent, bg=PANEL, highlightbackground=LINE, highlightthickness=1)
        self.head = tk.Frame(self, bg=PANEL)
        self.head.pack(fill="x", padx=16, pady=(12, 0))
        self.title = tk.Label(self.head, text=title, bg=PANEL, fg=NAVY_DK, anchor="w", font=(FONT, 13, "bold"))
        self.title.pack(side="left")
        self.body = tk.Frame(self, bg=PANEL, padx=16, pady=10)
        self.body.pack(fill="both", expand=True)


def log_text(parent, height):
    """运行日志: a word-wrapped Text with its own vertical scrollbar."""
    box = tk.Frame(parent, bg=PANEL)
    box.pack(fill="both", expand=True)
    t = tk.Text(box, height=height, wrap="word", font=("Consolas", 10), bg="white", fg="#2b2f45",
                relief="flat", highlightthickness=1, highlightbackground=LINE)
    sb = ttk.Scrollbar(box, orient="vertical", command=t.yview)
    t.configure(yscrollcommand=sb.set)
    sb.pack(side="right", fill="y")
    t.pack(side="left", fill="both", expand=True)
    t.tag_config("ok", foreground="#0a7d22", font=("Consolas", 10, "bold"))
    t.tag_config("err", foreground=RED, font=("Consolas", 10, "bold"))
    return t


def append_log(t, text, tag=None):
    t.append(text, tag)


def scroll_column(parent, width):
    """Fixed-width left column that gets a scrollbar (and wheel scrolling)
    when the window is too short for its settings."""
    outer = tk.Frame(parent, bg=BG, width=width)
    outer.pack(side="left", fill="y")
    outer.pack_propagate(False)
    cv = tk.Canvas(outer, bg=BG, highlightthickness=0, bd=0)
    sb = ttk.Scrollbar(outer, orient="vertical", command=cv.yview)
    cv.configure(yscrollcommand=sb.set)
    inner = tk.Frame(cv, bg=BG)
    item = cv.create_window(0, 0, window=inner, anchor="nw")
    cv.pack(side="left", fill="both", expand=True)

    def sync(_=None):
        cv.configure(scrollregion=(0, 0, inner.winfo_reqwidth(), inner.winfo_reqheight()))
        need = inner.winfo_reqheight() > cv.winfo_height() > 1
        if need and not sb.winfo_ismapped():
            sb.pack(side="right", fill="y", before=cv)
        elif not need and sb.winfo_ismapped():
            sb.pack_forget()
            cv.yview_moveto(0)
    inner.bind("<Configure>", sync)
    cv.bind("<Configure>", lambda e: (cv.itemconfigure(item, width=e.width), sync()))

    def wheel(e):
        w = e.widget.winfo_containing(e.x_root, e.y_root) if hasattr(e.widget, "winfo_containing") else None
        if w is None or not str(w).startswith(str(outer)) or not sb.winfo_ismapped():
            return
        if w.winfo_class() in ("Listbox", "Text", "TCombobox", "TSpinbox"):
            return                          # those scroll themselves / must not change
        cv.yview_scroll(int(-e.delta / 120) or (-1 if e.delta > 0 else 1), "units")
    outer.bind_all("<MouseWheel>", wheel, add="+")
    return inner


def flat_button(parent, text, cmd, kind="normal"):
    """primary: solid blue; normal: white with a thin grey border; link: blue
    text and border (the in-card 「按条件重新筛选」); danger: red text."""
    bg, fg, active, border = {"primary": (BLUE, "white", BLUE_DK, BLUE),
                              "normal": ("white", NAVY_DK, PANEL_HD, "#c4cad6"),
                              "link": ("white", BLUE, "#eef4ff", BLUE),
                              "danger": ("white", RED, "#fbe9e9", RED)}[kind]
    return tk.Button(parent, text=text, command=cmd, bg=bg, fg=fg, activebackground=active,
                     activeforeground=fg, relief="flat", bd=0, padx=18, pady=7, cursor="hand2",
                     font=(FONT, 11, "bold"), disabledforeground="#a3a9b7",
                     highlightthickness=1, highlightbackground=border, highlightcolor=border)


# ---------------------------------------------------------------- shared page parts
# The 野生 and 定点 pages are built from the same pieces, so they look and work alike.


def method_row(page, owner, choices=None):
    """野生刷闪: 「刷闪方式：甜甜香气 | 钓鱼」 above the actions."""
    row = tk.Frame(page, bg=BG)
    row.pack(fill="x", padx=12, pady=(12, 0))
    tk.Label(row, text=L("刷闪方式", "Method"), bg=BG, fg=NAVY_DK, font=(FONT, 11, "bold")).pack(side="left", padx=(2, 10))
    owner.method_buttons = {}
    for value, text in choices or (("scent", L("🌸  甜甜香气", "🌸  Sweet Scent")), ("fish", L("🎣  钓鱼", "🎣  Fishing"))):
        b = tk.Radiobutton(row, text=text, variable=owner.method, value=value, indicatoron=0, command=owner.change_method,
                           font=(FONT, 11), padx=16, pady=4, relief="flat", bd=0, cursor="hand2",
                           bg="#e5e9f2", fg=NAVY_DK, selectcolor=BLUE, activebackground="#d5dbe8",
                           highlightthickness=0)
        b.pack(side="left", padx=(0, 6))
        owner.method_buttons[value] = b
    owner.paint_method()


def can_reseed(owner):
    return GAMES[owner.game.get()][1].startswith(("AXV", "AXP", "BPR", "BPG"))


def show_reset(owner):
    owner.b_reset.pack_forget()
    owner.b_auto_reseed.pack_forget()
    if can_reseed(owner):
        for widget in (owner.b_reset, owner.b_auto_reseed):
            widget.pack(side="left", before=owner.hint_lbl, padx=(10, 0))
    else:
        owner.auto_reseed.set(False)


def reset_options(owner, mode, extra):
    """Only a deliberate button press may restart a game. Never use the filter timer."""
    options = list(extra or ())
    if mode not in ("capture", "search") or owner.tools.starting or not can_reseed(owner):
        return options
    manual = "--reset-seed" in options
    auto = owner.auto_reseed.get()
    if not (manual or auto):
        return options
    if owner.tools.timer:
        owner.tools.root.after_cancel(owner.tools.timer)
        owner.tools.timer = None
    if manual:
        first = L("立即重启，换一个新种子搜索。", "Restart now and search a new seed.")
    else:
        first = L("先搜索当前种子。", "Search the current seed first.")
    if auto:
        options.append("--auto-reseed")
        first += L("没找到目标就自动重启换种子，直到列出目标或点击「停止」。",
                   " If no targets match, keep restarting until results appear or you click Stop.")
    else:
        first += L("本次只搜索一个新种子。", " Only one new seed will be searched.")
    warning = L("请先在当前站位用游戏菜单保存。重启会丢失未保存的进度。",
                "Save in game at this position first. Restarting discards unsaved progress.")
    if messagebox.askokcancel(L("重启换种子", "Restart for a new seed"), warning + "\n\n" + first):
        return options
    return None


def action_row(page, owner, hint, reset=False):
    """Import and launch, then capture the player's current position."""
    row = tk.Frame(page, bg=BG)
    row.pack(fill="x", padx=12, pady=(12, 0))
    def import_and_open():
        if hasattr(owner, "quick"):
            return owner.quick.choose_save(owner)
        if owner.choose_save():
            owner.start("manual")
    owner.b_import = flat_button(row, L("↑  导入存档", "↑  Import save"), import_and_open)
    owner.b_import.pack(side="left", padx=(0, 10))
    owner.b_capture = flat_button(row, L("◎  读取当前位置", "◎  Read current position"), lambda: owner.start("capture"), "primary")
    owner.b_capture.pack(side="left")
    owner.hint_lbl = tk.Label(row, text=hint, bg=BG, fg=MUTED, font=(FONT, 9), justify="left", wraplength=430,
                              anchor="w")
    owner.hint_lbl.pack(side="left", padx=(16, 0), fill="x")


    if reset:
        owner.b_reset = flat_button(row,L("重启换种子","Restart for new seed"),lambda: owner.start("capture",["--reset-seed"]),"primary")
        owner.auto_reseed = tk.BooleanVar(master=row, value=False)
        owner.b_auto_reseed = tk.Checkbutton(
            row, text=L("未找到目标时自动重启换种子", "Auto-restart if no targets match"),
            variable=owner.auto_reseed, font=(FONT, 10), bg=BG, fg=NAVY_DK,
            activebackground=BG, highlightthickness=0, cursor="hand2")
        show_reset(owner)


def position_bar(page, owner, title, detail):
    """Full-width strip under the actions: 「当前位置：…」 | details. The pages
    update owner.cond_title (bold part) and owner.save_lbl (details)."""
    bar = tk.Frame(page, bg=PANEL, highlightbackground=LINE, highlightthickness=1)
    bar.pack(fill="x", padx=12, pady=(12, 0))
    owner.cond_title = tk.Label(bar, text=title, bg=PANEL, fg=NAVY_DK, font=(FONT, 13, "bold"), anchor="w")
    owner.cond_title.pack(side="left", padx=(16, 0), pady=10)
    tk.Frame(bar, bg=LINE, width=1).pack(side="left", fill="y", padx=16, pady=12)
    owner.save_lbl = tk.Label(bar, text=detail, bg=PANEL, fg="#374151", font=(FONT, 10), anchor="w",
                              justify="left", wraplength=760)
    owner.save_lbl.pack(side="left", fill="x", expand=True, pady=8)
    owner.save_lbl.bind("<Configure>", lambda e: owner.save_lbl.config(wraplength=max(120, e.width - 8)))


def footer_bar(page, owner, app):
    """Bottom bar: ● status … 选项 / 停止 / 刷选中目标."""
    f = tk.Frame(page, bg=BG, padx=14, pady=10)
    f.pack(fill="x", side="bottom")
    tk.Frame(page, bg=LINE, height=1).pack(fill="x", side="bottom", padx=12)
    owner.dot = tk.Label(f, text="●", bg=BG, fg=GREEN, font=(FONT, 12))
    owner.dot.pack(side="left")
    owner.status = tk.Label(f, text=L("就绪", "Ready"), bg=BG, fg=NAVY_DK, font=(FONT, 11))
    owner.b_run = flat_button(f, L("→  刷选中目标", "→  Hunt selected target"), owner.run_selected, "primary")
    owner.b_run.pack(side="right")
    owner.b_run.config(state="disabled")
    owner.b_stop = flat_button(f, L("■  停止", "■  Stop"), owner.stop)
    owner.b_stop.pack(side="right", padx=10)
    owner.b_stop.config(state="disabled")
    flat_button(f, L("⚙  选项", "⚙  Options"), app.options).pack(side="right")
    from wait_progress import WaitProgress
    owner.wait_progress = WaitProgress(owner.status, L, FONT, BLUE, NAVY_DK, MUTED, BG, LINE)


def set_running_dot(owner, running):
    owner.dot.config(fg=ORANGE if running else GREEN)


def run_button_state(button, ok):
    """「刷选中目标」 is solid blue only while a usable row is selected."""
    if ok:
        button.config(state="normal", bg=BLUE, fg="white", highlightbackground=BLUE)
    else:
        button.config(state="disabled", bg="#e5e9f2", highlightbackground="#e5e9f2")


def cond_label(body, text, row):
    tk.Label(body, text=text, bg=PANEL, font=(FONT, 11), fg="#374151").grid(
        row=row, column=0, sticky="nw", pady=(8, 0), padx=(0, 12))


def condition_panels(owner, left, first_row=0):
    """「筛选条件」 card: 仅闪光 / 搜索范围 / 性别 / 性格 at rows
    first_row..first_row+3, a collapsible 「个体值条件」 and the 「按条件重新筛选」
    button. Rows before first_row and from first_row+4 on are free for the
    page's own conditions. Returns (grid, next free row)."""
    p = Panel(left, L("筛选条件", "Filters"))
    p.pack(fill="x")
    b = tk.Frame(p.body, bg=PANEL)
    b.pack(fill="x")
    b.columnconfigure(1, weight=1)
    r = first_row
    owner.shiny = tk.BooleanVar(value=True)
    owner.max_wait = tk.StringVar(value=str(DEFAULT_FRAMES))
    owner.gender = tk.StringVar(value=L("任意", "Any"))
    owner.nature = tk.StringVar(value=L("任意", "Any"))
    tk.Checkbutton(b, text=L(" 仅闪光", " Shiny only"), variable=owner.shiny, bg=PANEL, activebackground=PANEL,
                   font=(FONT, 11), fg=NAVY_DK, selectcolor="white").grid(row=r, column=0, columnspan=2,
                                                                          sticky="w", pady=(4, 0))
    cond_label(b, L("搜索范围（帧）", "Search range (frames)"), r + 1)
    ttk.Entry(b, textvariable=owner.max_wait, width=12, font=("Consolas", 11)).grid(row=r + 1, column=1, pady=(8, 0), sticky="we")
    cond_label(b, L("性别", "Gender"), r + 2)
    ttk.Combobox(b, textvariable=owner.gender, state="readonly", width=12, font=(FONT, 11),
                 values=[L("任意", "Any"), L("公 ♂", "Male ♂"), L("母 ♀", "Female ♀")]).grid(row=r + 2, column=1, sticky="we", pady=(8, 0))
    cond_label(b, L("性格", "Nature"), r + 3)
    ttk.Combobox(b, textvariable=owner.nature, state="readonly", width=12, font=(FONT, 11),
                 values=[L("任意", "Any")] + (list(NATURES_EN) if LANG == "en" else
                                              [f"{z} {e}" for z, e in zip(NATURES_ZH, NATURES_EN)])
                 ).grid(row=r + 3, column=1, sticky="we", pady=(8, 0))

    cond_label(b, L("特性", "Ability"), r + 4)
    owner.ability_box = ttk.Combobox(b, state="readonly", width=12, font=(FONT, 11),
                                     values=[L("任意", "Any")], height=14)
    owner.ability_ids = [None]
    owner.ability_box.current(0)
    owner.ability_box.grid(row=r + 4, column=1, sticky="we", pady=(8, 0))

    # 个体值条件: folded until clicked
    tk.Frame(p.body, bg=LINE, height=1).pack(fill="x", pady=(14, 0))
    toggle = tk.Label(p.body, text=L("+  个体值条件", "+  IV conditions"), bg=PANEL, fg=NAVY_DK, font=(FONT, 11, "bold"),
                      cursor="hand2", anchor="w")
    toggle.pack(fill="x", pady=8)
    ivf = tk.Frame(p.body, bg=PANEL)
    owner.ivs = {}
    for i, (k, label) in enumerate(STATS):
        rr, c = divmod(i, 2)
        tk.Label(ivf, text=label, bg=PANEL, font=(FONT, 10), fg="#374151", width=3,
                 anchor="w").grid(row=rr, column=3 * c, pady=3)
        mode = tk.StringVar(value=L("不指定", "Any"))
        val = tk.StringVar(value="31")
        ttk.Combobox(ivf, textvariable=mode, state="readonly", width=5,
                     values=[L("不指定", "Any"), L("等于", "="), L("至少", "≥"), L("至多", "≤")]).grid(row=rr, column=3 * c + 1)
        ttk.Spinbox(ivf, from_=0, to=31, width=3, textvariable=val,
                    font=("Consolas", 11)).grid(row=rr, column=3 * c + 2, padx=(2, 6))
        owner.ivs[k] = (mode, val)
    tk.Button(ivf, text=L("全部不指定", "Clear all"), relief="flat", bg=PANEL_HD, fg=NAVY_DK, font=(FONT, 9), cursor="hand2",
              command=lambda: [m.set(L("不指定", "Any")) for m, _ in owner.ivs.values()]
              ).grid(row=3, column=0, columnspan=6, sticky="e", pady=(4, 0))
    sep = tk.Frame(p.body, bg=LINE, height=1)
    sep.pack(fill="x")

    iv_open = [False]

    def flip(_=None):
        if iv_open[0]:
            ivf.pack_forget()
            toggle.config(text=L("+  个体值条件", "+  IV conditions"))
        else:
            ivf.pack(fill="x", pady=(0, 8), before=sep)
            toggle.config(text=L("−  个体值条件", "−  IV conditions"))
        iv_open[0] = not iv_open[0]
    toggle.bind("<Button-1>", flip)
    flip()                                   # unfolded at start (user)
    owner.b_search = flat_button(p.body, L("🔍  按条件重新筛选", "🔍  Filter again"), lambda: owner.start("search"), "link")
    owner.b_search.pack(fill="x", pady=(14, 2))
    return b, r + 5


def condition_args(owner):
    """main.py options for 闪光 / 性别 / 性格 / 个体值, and the search range."""
    args = []
    if owner.shiny.get():
        args.append("--shiny")
    ability = abilities.selected(owner)
    if ability:
        args += ["--ability-id", str(ability)]
    g = owner.gender.get()
    if g.startswith(L("公", "Male")):
        args += ["--gender", "M"]
    elif g.startswith(L("母", "Female")):
        args += ["--gender", "F"]
    if owner.nature.get() != L("任意", "Any"):
        args += ["--nature", str(NATURES_EN.index(owner.nature.get().split(" ")[-1]))]
    flag = {L("等于", "="): "--iv", L("至少", "≥"): "--min-iv", L("至多", "≤"): "--max-iv"}
    for k, (mode, val) in owner.ivs.items():
        if mode.get() == L("不指定", "Any"):
            continue
        try:
            n = int(val.get())
        except ValueError:
            n = -1
        if not 0 <= n <= 31:
            raise ValueError(L(f"{dict(STATS)[k]} 的个体值必须是 0-31", f"The {dict(STATS)[k]} IV must be 0-31"))
        args += [flag[mode.get()], f"{k}={n}"]
    return args, parse_frames(owner.max_wait.get())


# data columns of the 预测目标 table; only SHOWN_COLS are displayed (状态 /
# PID / 闪光 stay in the data: an unusable row is greyed, a shiny one gets ★)
TABLE_COLS = [("status", L("可用状态", "Status"), 150), ("wait", L("帧数", "Frames"), 82), ("pid", "PID", 90), ("species", L("种类", "Species"), 135),
              ("lv", L("等级", "Level"), L(56, 62)), ("gender", L("性别", "Gender"), L(58, 76)), ("nature", L("性格", "Nature"), 90),
              ("ability", L("特性", "Ability"), 116), ("ivs", L("个体值", "IVs"), 205), ("shiny", L("闪光", "Shiny"), 44), ("eta",L("预计用时","Est. time"),88)]
SHOWN_COLS = ("wait", "eta", "species", "lv", "gender", "nature", "ability", "ivs")


def target_table(owner, right, cols, intro, display=None):
    """Right card: 预测目标 table (自动筛选) and a
    collapsible 运行日志 under it."""
    p = Panel(right, L("预测目标", "Predicted targets"))
    p.pack(fill="both", expand=True)
    if display is None:
        from hunt_ui import Tools
        owner.tools = Tools(owner,p.head,flat_button,PANEL,GREEN,FONT)
    else:
        owner.b_refresh = flat_button(p.head, L("刷新目标", "Refresh targets"), lambda: owner.start("capture"))
        owner.b_refresh.config(padx=14, pady=4, font=(FONT, 10, "bold"))
        owner.b_refresh.pack(side="right")
    logbox = tk.Frame(p.body, bg=PANEL, highlightbackground=LINE, highlightthickness=1)
    logbox.pack(side="bottom", fill="x", pady=(12, 0))
    toggle = tk.Label(logbox, text=L("+  运行日志", "+  Run log"), bg=PANEL, fg=NAVY_DK, font=(FONT, 11, "bold"),
                      cursor="hand2", anchor="w", padx=12, pady=8)
    toggle.pack(fill="x")
    logf = tk.Frame(logbox, bg=PANEL, padx=8)
    from run_feedback import RunLog
    owner.out = RunLog(owner, log_text(logf, 9))
    # Keep prediction rows visible on laptops without changing the normal layout.
    auto_folded = False

    def fit_log(event):
        nonlocal auto_folded
        if event.height < 2:
            return
        if event.height < 220 and log_open[0] and not auto_folded:
            flip()
            auto_folded = True
        elif event.height >= 220 and auto_folded:
            if not log_open[0]:
                flip()
            auto_folded = False
        lines = min(9, max(1, (event.height - 215) // 16))
        if int(owner.out.view["height"]) != lines:
            owner.out.view.configure(height=lines)

    p.body.bind("<Configure>", fit_log, add="+")

    log_open = [False]

    def flip(event=None):
        nonlocal auto_folded
        if event is not None:
            auto_folded = False
        if log_open[0]:
            logf.pack_forget()
            toggle.config(text=L("+  运行日志", "+  Run log"))
        else:
            logf.pack(fill="both", expand=True, pady=(0, 8))
            toggle.config(text=L("−  运行日志", "−  Run log"))
            owner.out.view.see("end")
        log_open[0] = not log_open[0]
    toggle.bind("<Button-1>", flip)
    flip()                                   # unfolded at start (user)

    wrap = tk.Frame(p.body, bg=PANEL, highlightbackground=LINE, highlightthickness=1)
    wrap.pack(fill="both", expand=True)
    owner.tree = tree = ttk.Treeview(wrap, columns=[c[0] for c in cols], show="headings", style="T.Treeview",
                                     selectmode="browse", displaycolumns=display or SHOWN_COLS)
    for key, title, w in cols:
        tree.heading(key, text=title, anchor="w")
        tree.column(key, width=w, anchor="w", stretch=key == "ivs")
    tree.tag_configure("a", background=ROW_A)
    tree.tag_configure("b", background=ROW_B)
    tree.tag_configure("recommended", background="#dff7eb", foreground="#096443")
    tree.tag_configure("unavailable", background="#eeeeee", foreground="#9a9a9a")
    sb = ttk.Scrollbar(wrap, orient="vertical", command=tree.yview)
    tree.configure(yscrollcommand=sb.set)
    if not display:
        tree.column("ivs", minwidth=165)
        horizontal = ttk.Scrollbar(wrap, orient="horizontal", command=tree.xview)
        def update_scroll(first, last):
            horizontal.set(first, last)
            if float(first) <= 0 and float(last) >= 1:
                horizontal.pack_forget()
            elif not horizontal.winfo_manager():
                horizontal.pack(side="bottom", fill="x", before=tree)
        tree.configure(xscrollcommand=update_scroll)
    tree.pack(side="left", fill="both", expand=True)
    sb.pack(side="right", fill="y")
    return tree


def species_cell(name, shiny):
    return ("★ " if shiny else "") + name


def hunt_body(page, owner, app):
    """Footer (packed first so it is never squeezed out), then the scrollable
    left column and the right side. Returns (left, right)."""
    footer_bar(page, owner, app)
    body = tk.Frame(page, bg=BG, padx=12, pady=12)
    body.pack(fill="both", expand=True)
    left = scroll_column(body, 370)
    right = tk.Frame(body, bg=BG)
    right.pack(side="left", fill="both", expand=True, padx=(14, 0))
    return left, right


WILD_HINTS = {
    "scent": L("甜甜香气：站在能遇敌的地方（草丛 / 洞窟 / 冲浪水面），打开队伍菜单，光标停在「甜甜香气」上（不按 A），\n"
               "然后点「读取当前位置」。", "Sweet Scent: stand where wild Pokémon appear (grass / cave / surfing water), open the party menu and leave the cursor on Sweet Scent (do not press A),\nthen click “Read current position”."),
    "fish": L("钓鱼：把钓竿登记到 SELECT，在大地图上面朝水面站好（不开菜单），\n"
              "然后点「读取当前位置」。", "Fishing: register the rod to SELECT and stand on the map facing the water (no menu open),\nthen click “Read current position”."),
}
WILD_HINT = WILD_HINTS["scent"]
WILD_INTRO = (L("步骤：右上角选游戏版本 → 选刷闪方式（甜甜香气 / 钓鱼）→ 导入存档后游戏自动打开 → 进入存档，站好位置（甜甜香气：打开队伍菜单，光标停在甜甜香气上；钓鱼：钓竿登记到 SELECT，面朝水面）→ "
              "读取当前位置 → 在表格里选中一行 → 「刷选中目标」（或双击该行）。\n"
              "运行时不要动模拟器窗口。命中后模拟器停在遭遇画面，直接捕捉即可。\n", "Steps: pick the game version at the top right → pick the method (Sweet Scent / Fishing) → Import save to launch the game → Continue and get in position (Sweet Scent: party menu open, cursor on Sweet Scent; Fishing: rod registered to SELECT, facing the water) → Read current position → select a row in the table → “Hunt selected target” (or double-click the row).\nDo not touch the emulator window while it runs. On a hit the emulator stops on the encounter screen; just catch it.\n"))


def wild_iv_text(row):
    options = row.get("iv_options") or [row["ivs"]]
    values = list(dict.fromkeys("/".join(map(str, o)) for o in options))
    prefix = (L("已验 ", "Verified ") if row.get("iv_verified") else
              L("待验 ", "Check ") if row.get("retry") else
              L("可能 ", "Possible ") if len(values) > 1 else "")
    return prefix + L(" 或 ", " or ").join(values)


def selected_identity(row):
    keys = ("pid", "species_id", "level", "ivs", "iv_options", "press", "shiny", "retry", "iv_verified")
    return json.dumps({key: row[key] for key in keys if key in row}, separators=(",", ":"))


class App:
    def __init__(self, root):
        self.root = root
        self.proc = None
        self.mode = None
        self.q = queue.Queue()
        self.rows = []
        self.live_ready_id = None
        self.target_context = {}
        self.next_target_check = 0
        self.executing_row = None
        root.title(APP_NAME)
        # fit small / scaled screens (e.g. 1366x768 at 125%): never taller than the screen
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        root.geometry(f"{min(1240, sw - 40)}x{min(820, sh - 90)}+{max(0, (sw - min(1240, sw - 40)) // 2)}+10")
        root.minsize(min(1000, sw - 40), min(600, sh - 90))
        root.configure(bg=BG)
        self._style()
        self.game = tk.StringVar(value=L("绿宝石 (日版)", "Emerald (JP)"))
        self.game_list = list(GAMES)
        self.selected_game = self.game.get()
        self.method = tk.StringVar(value="scent")          # 野生刷闪: 'scent' / 'fish'
        self.shown_method = self.method.get()
        title, self.save_text, self.species = map_species(self.game.get(), self.method.get())
        self.limit = tk.StringVar(value="0")
        self.cp_every = tk.StringVar(value="5000")
        self.recal = tk.BooleanVar(value=False)
        self.release_on_shiny = tk.BooleanVar(value=True)
        self.manual_control = False

        self._header()
        # one window, four pages: switching never opens another window
        self.nb = ttk.Notebook(root, style="Pages.TNotebook")
        self.nb.pack(fill="both", expand=True, padx=12)
        page = self.page_wild = tk.Frame(self.nb, bg=BG)
        self.page_static = tk.Frame(self.nb, bg=BG)
        self.page_tid = tk.Frame(self.nb, bg=BG)
        self.nb.add(page, text=L("野生刷闪", "Wild shiny"))
        self.nb.add(self.page_static, text=L("定点刷闪", "Static shiny"))
        self.page_egg = tk.Frame(self.nb, bg=BG)
        self.nb.add(self.page_egg, text=L("孵蛋刷闪", "Breeding"))
        self.nb.add(self.page_tid, text=L("表里 ID", "Trainer ID"))
        method_row(page, self)
        action_row(page, self, "", reset=True)                     # no hint beside the buttons (user)
        position_bar(page, self, title, self.save_text)
        left, right = hunt_body(page, self, self)
        self._conditions(left)
        self._results(right)
        from gui_starter import StarterWindow
        from gui_tidsid import TidSidWindow
        self.starter_win = StarterWindow(self, self.page_static)
        self.tidsid_win = TidSidWindow(self, parent=self.page_tid)
        from gui_egg import EggPage
        self.egg_win = EggPage(self, self.page_egg, GAMES, flat_button)
        self.nb.bind("<<NotebookTabChanged>>", lambda e: self.sync_header_game())
        self.sync_header_game()
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        root.after(100, self.pump)

    # ------------------------------------------------------------ layout
    def _style(self):
        s = ttk.Style()
        s.theme_use("clam")
        s.configure("T.Treeview", background=ROW_A, fieldbackground=ROW_A, rowheight=36,
                    font=(FONT, 11), foreground=NAVY_DK, borderwidth=0)
        s.configure("T.Treeview.Heading", background=PANEL_HD, foreground=NAVY_DK, relief="flat",
                    font=(FONT, 11, "bold"), padding=(10, 8), borderwidth=0)
        s.map("T.Treeview.Heading", background=[("active", "#e6e9f0")])
        s.map("T.Treeview", background=[("selected", SEL)], foreground=[("selected", NAVY_DK)])
        s.configure("TCombobox", padding=4, arrowsize=14, fieldbackground="white", bordercolor="#c4cad6",
                    lightcolor="white", darkcolor="white", arrowcolor=NAVY_DK, background="white")
        s.map("TCombobox", fieldbackground=[("readonly", "white")], selectbackground=[("readonly", "white")],
              background=[("active", PANEL_HD), ("readonly", "white")],
              selectforeground=[("readonly", NAVY_DK)])
        # Scrolling the mouse over a dropdown/spinbox must not silently change a condition.
        for cls in ("TCombobox", "TSpinbox"):
            self.root.bind_class(cls, "<MouseWheel>", lambda e: "break")
        self.root.option_add("*TCombobox*Listbox.font", (FONT, 11))
        self.root.option_add("*TCombobox*Listbox.selectBackground", SEL)
        self.root.option_add("*TCombobox*Listbox.selectForeground", NAVY_DK)
        s.configure("TSpinbox", padding=3, arrowsize=12, bordercolor="#c4cad6", lightcolor="white",
                    darkcolor="white")
        s.configure("Vertical.TScrollbar", background="#d5dae3", troughcolor=PANEL, bordercolor=PANEL,
                    lightcolor="#d5dae3", darkcolor="#d5dae3", arrowcolor=MUTED, arrowsize=12)
        s.configure("Horizontal.TProgressbar", background=BLUE, troughcolor=PANEL_HD, bordercolor=PANEL_HD,
                    lightcolor=BLUE, darkcolor=BLUE)
        s.configure("Pages.TNotebook", background=BG, borderwidth=1, tabmargins=(0, 8, 0, 0),
                    bordercolor=LINE, lightcolor=BG, darkcolor=BG)
        s.configure("Pages.TNotebook.Tab", background="#e9ecf2", foreground=NAVY_DK, padding=(34, 9),
                    font=(FONT, 12, "bold"), borderwidth=0, lightcolor=BG, bordercolor=BG)
        s.map("Pages.TNotebook.Tab", background=[("selected", NAVY)], foreground=[("selected", "white")],
              padding=[("selected", (34, 9))], expand=[("selected", (0, 0, 0, 0))],
              lightcolor=[("selected", NAVY)], bordercolor=[("selected", NAVY)])

    def _header(self):
        """Title on the left; the creator credit and 「游戏版本」 on the right.
        The game picker belongs to whichever page is open."""
        h = tk.Frame(self.root, bg=PANEL)
        h.pack(fill="x")
        try:                                 # smooth (pre-rendered, anti-aliased) poké ball
            self.ball_img = tk.PhotoImage(file=os.path.join(os.path.dirname(ROOT), "pilot_ball.png"))
            tk.Label(h, image=self.ball_img, bg=PANEL).pack(side="left", padx=(18, 8), pady=8)
        except tk.TclError:
            tk.Label(h, text="●", bg=PANEL, fg="#e3412f", font=(FONT, 20)).pack(side="left", padx=(18, 8))
        tk.Label(h, text=APP_NAME, bg=PANEL, fg=NAVY_DK, font=(FONT, 19, "bold")).pack(side="left")
        self.export_button = flat_button(h, L("一键导出", "Quick export"), self.export_save, "link")
        self.export_button.config(font=(FONT, 10, "bold"), padx=8, pady=5)
        self.export_button.pack(side="left", padx=12)
        self.header_game = tk.StringVar()
        self.header_box = ttk.Combobox(h, textvariable=self.header_game, state="readonly", width=14,
                                       font=(FONT, 12))
        self.header_box.pack(side="right", padx=(8, 20))
        self.header_box.bind("<<ComboboxSelected>>", lambda e: self.change_game())
        self.region_box = ttk.Combobox(h, state="readonly", width=5, font=(FONT, 11),
                                       values=(L("日版", "JP"), L("美版", "US")))
        self.region_box.pack(side="right", padx=(8, 0))
        tk.Label(h, text=L("游戏版本", "Game version"), bg=PANEL, fg=NAVY_DK, font=(FONT, 12, "bold")).pack(side="right")
        credit = tk.Label(h, text=L("b站Ja5sWi3", "bilibili Ja5sWi3"), bg=PANEL, fg="#5b6478", font=(FONT, 16, "bold"))
        credit.pack(side="right", padx=(0, 18))
        def fit_header(event):
            if event.width < 1120 and credit.winfo_manager():
                credit.pack_forget()
            elif event.width >= 1120 and not credit.winfo_manager():
                credit.pack(side="right", padx=(0, 18))

        h.bind("<Configure>", fit_header)
        tk.Frame(self.root, bg=LINE, height=1).pack(fill="x")

    def export_save(self):
        self.flow.export(self.current_page())

    def export_notice(self, path):
        messagebox.showinfo(L("存档已导出", "Save exported"), str(path), parent=self.root)

    def import_game(self):
        from tkinter import filedialog
        if self.any_running():
            messagebox.showinfo(APP_NAME, L("请先停止当前任务。", "Stop the running task first."))
            return
        path = filedialog.askopenfilename(parent=self.root, title=L("选择日版游戏文件", "Select a Japanese game"),
                                          filetypes=[("GBA ROM", "*.gba")])
        if not path:
            return
        try:
            label = import_game_file(path)
        except (OSError, ValueError) as exc:
            messagebox.showerror(APP_NAME, str(exc), parent=self.root)
            return
        page = self.current_page()
        page.game.set(label)
        page.on_game()
        self.sync_header_game()
        messagebox.showinfo(APP_NAME, L("游戏已导入，可在右上角选择。", "Game imported. Select it at the top right."), parent=self.root)

    def current_page(self):
        sel = self.nb.select()
        return {str(self.page_static): self.starter_win, str(self.page_tid): self.tidsid_win, str(self.page_egg): self.egg_win}.get(sel, self)

    def sync_header_game(self):
        page = self.current_page()
        # Keep the full game keys for ROM selection and show only titles here.
        titles = [key.split(" (", 1)[0] for key in page.game_list]
        self.header_box.config(values=titles)
        self.header_box.current(page.game_list.index(page.game.get()))

    def change_game(self):
        page = self.current_page()
        if getattr(page, "proc", None):
            messagebox.showinfo(L("请稍候", "Please wait"), L("任务运行中，不能切换游戏。", "A task is running; the game cannot be changed now."))
        else:
            page.game.set(page.game_list[self.header_box.current()])
            page.on_game()
        self.sync_header_game()

    def on_game(self):
        self.switch_game()

    def _conditions(self, left):
        b, row = condition_panels(self, left)
        cond_label(b, L("种类", "Species"), row)
        self.sp_var = tk.StringVar(value=L("任意", "Any"))
        self.sp_box = ttk.Combobox(b, textvariable=self.sp_var, state="readonly", width=12, height=15,
                                   font=(FONT, 11))
        self.sp_box.grid(row=row, column=1, sticky="we", pady=(8, 0))
        self.sp_var.trace_add("write", self.update_abilities)
        self.set_species(self.species)

    def update_abilities(self, *_):
        sp = self.selected_species()
        ids = [sp] if sp else [n for _, n in self.species]
        abilities.choices(self, GAMES[self.game.get()][2], [201 if isinstance(n, tuple) else n for n in ids])

    def set_species(self, species, keep_id=None):
        """Fill 「种类」 with the map's species (label, id); select keep_id if listed, else 任意."""
        self.species = species
        self.sp_box.config(values=[L("任意", "Any")] + [label for label, _ in species])
        self.sp_var.set(next((label for label, sp in species if sp == keep_id), L("任意", "Any")))

    def selected_species(self):
        return next((sp for label, sp in self.species if label == self.sp_var.get()), None)

    def _results(self, right):
        cols = TABLE_COLS[:2] + [("press", L("按键种子", "Press seed"), 90)] + TABLE_COLS[2:]
        target_table(self, right, cols, WILD_INTRO)
        self.tree.bind('<<TreeviewSelect>>', self.on_target_selected)
        self.tree.bind('<Button-1>', self.guard_row_click)
        self.tree.bind('<Up>', lambda e: self.navigate_row(-1))
        self.tree.bind('<Down>', lambda e: self.navigate_row(1))
        self.tree.bind('<Double-1>', self.double_click_row)

    # ------------------------------------------------------------ helpers
    def log(self, text, tag=None):
        append_log(self.out, text, tag)

    def any_running(self):
        """A task is running on some page (only one at a time: they share the emulator)."""
        return bool(self.proc or getattr(getattr(self,"egg_win",None),"proc",None) or getattr(self.starter_win, "proc", None) or getattr(self.tidsid_win, "proc", None))

    def switch_game(self):
        if self.proc:
            self.game.set(self.selected_game)
            return
        self.selected_game = self.game.get()
        show_reset(self)
        self.live_ready_id = None
        title, self.save_text, self.species = map_species(self.game.get(), self.method.get())
        self.cond_title.config(text=title)
        self.save_lbl.config(text=self.save_text)
        self.set_species(self.species)
        self.tree.delete(*self.tree.get_children())
        self.tools.summary.config(text="")
        self.tools.filter_context=None
        self.rows = []
        self.refresh_run_button()
        self.log(L("\n已切换到 ", "\nSwitched to ") + self.game.get() + "\n")

    def choose_save(self, path=None):
        if self.any_running():
            messagebox.showinfo(L("请稍候", "Please wait"), L("请先停止当前任务，再导入存档。", "Stop the running task before importing a save."))
            return
        from tkinter import filedialog
        from automation.save_info import read_save
        if path is None and hasattr(self, "quick") and not self.quick.can_replace_save():
            return
        path = path or filedialog.askopenfilename(title=L("导入存档后自动打开游戏", "Import save and launch game"),
                                          filetypes=[(L("GBA 存档", "GBA save"), "*.sav"), (L("所有文件", "All files"), "*.*")])
        if not path:
            return
        game = self.game.get()
        _, code, rom_path, _ = GAMES[game]
        try:
            info = read_save(path)
        except Exception as e:
            messagebox.showerror(L("存档无效", "Invalid save"), L(f"无法读取这个存档：{e}", f"This save cannot be read: {e}"))
            return
        want = "frlg" if code[:3] in ("BPR", "BPG") else "rse"
        if info["engine"] != want:
            messagebox.showerror(L("存档不匹配", "Wrong game"), L(f"这个存档不是{game}的存档。请先在右上角「游戏版本」选对游戏。", f"This is not a save for {game}. Pick the right game under “Game version” at the top right first."))
            return
        if not info["sweet_scent"] and self.method.get() == "scent" and not messagebox.askyesno(
                L("没有甜甜香气", "No Sweet Scent"), L("这个存档的队伍里没有会甜甜香气的宝可梦，用甜甜香气刷不了，只能把刷闪方式换成「钓鱼」。仍然要导入吗？", "Nobody in this save's party knows Sweet Scent, so Sweet Scent cannot be used; only “Fishing” works with it. Import it anyway?")):
            return
        try:
            from main import kill_stale_emulators
            from automation.manual_session import import_save
            kill_stale_emulators()
            _, backup = import_save(path, rom_path, code)
        except (OSError, ValueError) as e:
            messagebox.showerror(L('导入失败', 'Import failed'), str(e))
            return
        self.log(L(f"\n已导入: {path}\n原文件不变；旧存档与就绪点已备份到 {backup}\n\n", f"\nImported: {path}\nThe original file is unchanged; the old save and ready point were backed up to {backup}\n\n"))
        self.switch_game()
        self.invalidate_other_page(self)
        if hasattr(self, "quick"):
            self.quick.imported(code)
        return True

    def invalidate_other_page(self, source):
        # The two pages share one emulator and one manual session per game.
        other = self.starter_win if source is self else self
        if source.game.get() != other.game.get():
            return
        had_results = bool(other.rows or getattr(other, "live_ready_id", None))
        other.discard_predictions()
        if other is self:
            self.cond_title.config(text=L("当前位置：待读取", "Current location: not read yet"))
            self.save_lbl.config(text=L("请重新点击「读取当前位置」。", "Click Read current position again."))
        if had_results:
            other.status.config(text=L("另一页面已重新定位或导入存档，请重新读取当前位置。",
                                       "Setup or save changed on another page. Read the current position again."))

    def options(self):
        d = tk.Toplevel(self.root, bg=PANEL, padx=16, pady=12)
        d.title(L("选项", "Options"))
        d.transient(self.root)
        d.resizable(False, False)
        tk.Label(d, text=L("搜索最多列出几行（0=全部）", "Most rows listed by a search (0 = all)"), bg=PANEL, font=(FONT, 10)).grid(row=0, column=0, sticky="w", pady=4)
        ttk.Spinbox(d, from_=0, to=500, width=6, textvariable=self.limit).grid(row=0, column=1, padx=8)
        tk.Label(d, text=L("自动存档间隔（至少 1000 帧，0 关闭）", "Auto-save every N frames during long waits (0 = off)"), bg=PANEL, font=(FONT, 10)).grid(row=1, column=0, sticky="w", pady=4)
        ttk.Spinbox(d, from_=0, to=1000000, increment=5000, width=8, textvariable=self.cp_every).grid(row=1, column=1, padx=8)
        tk.Label(d, text=L("没刷中时，重试会从离目标最近的自动存档接着跑，不用从头等。\n"
                         "断点仅用于相同站位。槽 12 已占用时不写磁盘。", "After a miss, a retry continues from the auto-save closest to the target instead of waiting from the start.\nDisk checkpoints require an unused slot 12 and an unchanged start state."), bg=PANEL, fg="#6b7599",
                 font=(FONT, 9), justify="left").grid(row=2, column=0, columnspan=2, sticky="w", pady=(0, 4))
        tk.Checkbutton(d, text=L("重新校准（换了地图或存档后勾选一次）", "Recalibrate (tick once after changing map or save)"), variable=self.recal, bg=PANEL,
                       activebackground=PANEL, font=(FONT, 10)).grid(row=3, column=0, columnspan=2, sticky="w", pady=4)
        tk.Checkbutton(d, text=L('命中闪光后停止脚本，恢复手动操作', 'Stop the script on a shiny hit and give control back to you'), variable=self.release_on_shiny,
                       bg=PANEL, font=(FONT, 10)).grid(row=4, column=0, columnspan=2, sticky="w", pady=4)
        tk.Button(d, text=L("确定", "OK"), command=d.destroy, width=8).grid(row=5, column=1, sticky="e", pady=(10, 0))

    def checkpoint_interval(self):
        try:
            interval = int(self.cp_every.get())
            if interval != 0 and not 1000 <= interval <= 1000000:
                raise ValueError
        except (ValueError, tk.TclError):
            raise ValueError(L("自动存档间隔必须是 1000～1000000 的整数，0 表示关闭。",
                               "Checkpoint interval must be 0–1000000. Use 0 to turn it off."))
        return str(interval)

    def criteria_args(self):
        cond, mw = condition_args(self)
        sel = self.selected_species()
        if isinstance(sel, tuple):          # Tanoby Unown letter: the slots that give it
            for slot in sel[1]:
                cond += ["--slot", str(slot)]
        elif sel is not None:
            cond += ["--species", str(sel)]
        args = ["--game", GAMES[self.game.get()][0]] + cond + ([] if cond else ["--any"])
        if self.release_on_shiny.get():
            args.append('--release-on-shiny')
        try:
            limit = int(self.limit.get())
            if not 0 <= limit <= 500:
                raise ValueError
        except ValueError:
            raise ValueError(L("列出行数必须是 0～500 的整数，0 表示全部。",
                               "The row limit must be 0–500. Use 0 for all rows."))
        args += ["--max-wait", str(mw), "--limit", str(limit),
                 "--checkpoint-every", self.checkpoint_interval()]
        if self.recal.get():
            args.append("--calibrate")
        return args

    # ------------------------------------------------------------ actions
    def start(self, mode, extra=None):
        if self.proc:
            return
        if self.any_running():
            messagebox.showinfo(L("请稍候", "Please wait"), L("其他页面还有任务在运行（同一时间只能运行一个任务）。", "A task is still running on another page (only one task can run at a time)."))
            return
        self.manual_control = False
        self.handoff_warning = ""
        if mode != 'run':
            self.executing_row = None
        previous = self.calibrated_method() if mode in ('search', 'run') else None
        if mode == 'search':
            from automation.target_status import snapshot
            _, code, rom, _ = GAMES[self.game.get()]
            current = snapshot(rom, code)
            ready_id = current.get('ready_id')
            if not previous or not ready_id or (self.live_ready_id and self.live_ready_id != ready_id):
                self.discard_predictions()
                messagebox.showinfo(L("请先读取当前位置", "Read the current position first"),
                                    L("没有可用的当前位置。请在游戏中站好，再点「读取当前位置」。",
                                      "No valid position. Set up in the game and click Read current position."))
                return
        if previous and previous != self.method.get():
            messagebox.showinfo(L('请先读取当前位置', 'Read the current position first'),
                                L(f"现在选的是「{self.method_name()}」，上次读取的是{self.method_name(self.calibrated_method())}的位置。\n"
                                  f"请在游戏里站好（甜甜香气：打开队伍菜单，光标停在甜甜香气上；钓鱼：钓竿登记到 SELECT，面朝水面），再点「读取当前位置」。",
                                  f"“{self.method_name()}” is selected, but the position read last time was for {self.method_name(self.calibrated_method())}.\n"
                                  f"Set up in the game (Sweet Scent: party menu open, cursor on Sweet Scent; Fishing: rod registered to SELECT, facing the water), then click “Read current position”."))
            return
        if mode in ('search', 'run'):
            from main import check_interrupted_capture
            try:
                check_interrupted_capture(GAMES[self.game.get()][1])
            except RuntimeError as e:
                messagebox.showinfo(L('请先记录当前位置', 'Record the current position first'), str(e))
                return
        try:
            if mode == 'manual':
                args = ['--game', GAMES[self.game.get()][0], '--manual-open']
            else:
                if mode == 'capture' and '--reset-seed' not in (extra or ()) and not self.auto_reseed.get():
                    self.sp_var.set(L("任意", "Any"))
                if mode == 'run':
                    # The selected row already fixes the encounter and frame.
                    args = ['--game', GAMES[self.game.get()][0], '--method', self.method.get()]
                    if self.release_on_shiny.get():
                        args.append('--release-on-shiny')
                    args += ['--checkpoint-every', self.checkpoint_interval()]
                else:
                    args = self.criteria_args()
        except ValueError as e:
            messagebox.showerror(L("条件有误", "Invalid conditions"), str(e))
            return
        extra = reset_options(self, mode, extra)
        if extra is None:
            return
        if mode == "search":
            args += ["--search-only", "--table"]
            args += ['--ready-id', ready_id, '--method', self.method.get()]
            self.tree.delete(*self.tree.get_children())
            self.tools.summary.config(text="")
            self.tools.filter_context=None
            self.rows = []
        if mode in ('manual', 'capture'):
            self.live_ready_id = None
            self.tree.delete(*self.tree.get_children())
            self.tools.summary.config(text="")
            self.tools.filter_context=None
            self.rows = []
        if mode in ('capture', 'manual'):
            args += ['--method', self.method.get()]
        if mode == 'capture':
            args += ['--capture-current', '--search-only', '--table']      # row limit from Options (0 = all)
        args += extra or []
        self.reset_search = "--reset-seed" in args or "--auto-reseed" in args
        self.mode = mode
        self.out.begin(mode)
        self.wait_progress.begin(args)
        self.log("\n" + "─" * 70 + L("\n条件: ", "\nConditions: ") + " ".join(args) + "\n")
        env = child_env(dict(os.environ, PYTHONIOENCODING="utf-8"))
        self.tools.begin(mode,args,env)
        import worker_control
        worker_log = os.path.join(ROOT, 'logs', 'worker_' + uuid.uuid4().hex + '.log')
        open(worker_log, 'wb').close()
        command = worker_control.command(worker_log) + args
        self.proc = worker_control.spawn(command, cwd=ROOT, env=env, creationflags=NOFLAGS)
        threading.Thread(target=self.reader, args=(self.proc, worker_log), daemon=True).start()
        if mode in ("manual", "capture"):
            self.invalidate_other_page(self)
        self.busy(True, {"search": L("正在搜索目标…（会自动开启模拟器读取种子）", "Searching for targets… (the emulator opens automatically to read seeds)"),
                         "run": L("正在执行目标…不要动模拟器", "Running the target… do not touch the emulator"),
                         'manual': L('正在打开游戏…', 'Opening the game…'), 'capture': L('正在读取当前位置、校准并列出目标…', 'Reading the current position, calibrating and listing targets…')}[mode])

    def run_selected(self):
        if getattr(self, "pending_run", None) or getattr(self.proc, "cancelled", False):
            return
        if self.proc and not self.searching():
            return
        self.refresh_target_status()
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo(L("提示", "Note"), L("先点「读取当前位置」列出目标，再在右边表格里点选你想要的那只。", "Click “Read current position” to list targets first, then pick the one you want in the table on the right."))
            return
        row = self.rows[int(sel[0])]
        reason = self.row_unavailable(row)
        if reason:
            self.status.config(text=reason)
            return
        stop_first = L("\n\n搜索还没结束，会先停止搜索再执行。", "\n\nThe search is still running; it stops first.") if self.searching() else ""
        if row.get("retry"):
            stop_first += L("\n\n待验个体值。先刷选中行，未达标会自动回档，按原筛选条件尝试范围内的其他同种目标。可随时停止。",
                            "\n\nIVs need verification. On a miss, the game reloads and tries other frames for this species within the original filters and range. Stop anytime.")
        if not messagebox.askyesno(L("执行目标", "Run target"), L("预计过帧 ","Est. wait ")+self.tools.estimate(row)+"\n"+L(f"执行这个目标？\n\n帧数 {row['wait']}   PID {row['pid']}\n"
                                   f"{row['species']} Lv{row['level']}  {row['nature']}  "
                                   f"IV {wild_iv_text(row)}", f"Run this target?\n\nFrames {row['wait']}   PID {row['pid']}\n{row['species']} Lv{row['level']}  {row['nature']}  IV {wild_iv_text(row)}") + stop_first):
            return
        if not self.tree.exists(sel[0]) or self.rows[int(sel[0])] is not row:
            return
        extra = ['--target-wait', str(row['wait']), '--target-row', selected_identity(row)]
        if row.get('ready_id'):
            extra += ['--ready-id', row['ready_id']]
        extra += ['--target-snapshot', json.dumps(row['snapshot'], ensure_ascii=False)]
        if self.searching():
            # stop the search (the Lua side ends its recording at once; the
            # seeds recorded so far stay cached) and run when it has exited
            self.pending_run = (extra, int(sel[0]))
            from worker_control import cancel
            self.wait_progress.end()
            cancel(self.proc, target=dict(row["snapshot"]))
            self.status.config(text=L("正在停止搜索，然后执行目标…", "Stopping the search, then running the target…"))
            return
        self.executing_row = int(sel[0])
        self.start('run', extra)

    def reader(self, proc, worker_log=None):
        from worker_control import finish
        try:
            App._read_output(self, proc, worker_log)
        except OSError as exc:
            # Keep the task busy until it actually exits. Stop remains available.
            self.q.put(L("[错误] 无法读取任务日志，请停止后重试。", "[Error] Cannot read the task log. Stop and retry.") + str(exc) + "\n")
            proc.handoff_error = L("日志读取中断，请重新读取当前位置。", "Log interrupted. Read the current position again.")
        finally:
            finish(proc)
            self.q.put(None)

    def _read_output(self, proc, worker_log):
        if worker_log:
            pending = b''
            with open(worker_log, 'rb') as stream:
                while True:
                    pending += stream.read()
                    while b'\n' in pending:
                        line, pending = pending.split(b'\n', 1)
                        self.q.put(line.decode('utf-8', 'replace') + '\n')
                    if proc.poll() is not None:
                        tail = stream.read()
                        if tail:
                            pending += tail
                            continue
                        if pending:
                            self.q.put(pending.decode('utf-8', 'replace'))
                        break
                    time.sleep(0.05)
        else:
            for raw in proc.stdout:
                self.q.put(raw.decode('utf-8', 'replace'))

    def discard_predictions(self):
        self.rows = []
        self.tree.delete(*self.tree.get_children())
        self.tools.summary.config(text="")
        self.tools.filter_context=None
        self.live_ready_id = None
        self.executing_row = None
        if self.mode == "capture":
            self.cond_title.config(text=L("当前位置：待读取", "Current location: not read yet"))
            self.save_lbl.config(text=L("请重新点击「读取当前位置」。", "Click Read current position again."))
        self.refresh_run_button()

    def pump(self):
        try:
            while True:
                line = self.q.get_nowait()
                if line is None and getattr(self, "pending_run", None):
                    extra, row_index = self.pending_run          # search stopped for a target
                    self.pending_run = None
                    error = getattr(self.proc, 'handoff_error', '')
                    if not getattr(self.proc, 'released', True):
                        error = L('模拟器连接或任务已变化，已取消刷取。请确认游戏窗口和 Lua 状态后重新读取当前位置。', 'Emulator connection or task changed. Check the game and Lua, then read the position again.')
                    elif self.proc.returncode and not getattr(self.proc, 'cancelled', False):
                        error = L('搜索中断，请重新读取当前位置。', 'Search interrupted. Read the position again.')
                    self.proc = None
                    if error:
                        self.discard_predictions()
                        self.out.end("stop")
                        self.busy(False, error)
                        self.log(error + "\n", "err")
                        continue
                    self.last_note = ""
                    self.log(L("\n[已停止搜索] 开始执行选中的目标\n", "\n[Search stopped] Running the selected target\n"))
                    self.busy(False, "")
                    self.executing_row = row_index
                    self.start('run', extra)
                    continue
                if line is None:
                    if getattr(self.proc, "cancelled", False):
                        self.out.end("stop")
                        released = getattr(self.proc, "released", True)
                        self.proc = None
                        self.hit = False
                        if self.mode in ("capture", "search"):
                            self.discard_predictions()
                            self.last_note = ""
                        msg = L("已停止，可重新开始", "Stopped. Ready to restart.") if released else L("任务已停止，未确认模拟器已交还按键。请在 Lua 窗口点停止。", "Stopped. If controls are locked, click Stop in the Lua window.")
                        self.log(msg+"\n")
                        self.busy(False, msg)
                        continue
                    code = self.proc.returncode if self.proc else 0
                    if hasattr(self, "quick"):
                        self.quick.completed(self, code)
                    self.tools.ended(code)
                    self.proc = None
                    msg = None
                    if self.mode == 'manual' and code == 0:
                        msg = (L('请在游戏里面朝水面站好（钓竿登记在 SELECT），再点「读取当前位置」', 'In the game, face the water (rod registered to SELECT), then click “Read current position”')
                               if self.method.get() == "fish" else
                               L('请在游戏里打开队伍菜单，光标停在甜甜香气上，再点「读取当前位置」', 'In the game, open the party menu with the cursor on Sweet Scent, then click “Read current position”'))
                        self.sp_var.set(L("任意", "Any"))
                        self.cond_title.config(text=L('当前位置：待读取', 'Current location: not read yet'))
                        self.save_lbl.config(text=L('请在游戏里走到要刷的地方，再点「读取当前位置」，种类与表格会按实时地图刷新。', 'Walk to where you want to hunt in the game, then click “Read current position”; the species list and table follow the live map.'))
                    if self.mode in ("search", "capture"):
                        if code != 0:
                            self.discard_predictions()
                        elif self.rows:
                            msg = L(f"找到 {len(self.rows)} 个目标 — 点选你想要的那只", f"Found {len(self.rows)} targets — pick the one you want")
                        else:
                            msg = L("没有找到目标", "No targets found")
                            reason = getattr(self, "last_note", "") or L("当前范围内没有符合条件的目标。", "No matches in the current range.")
                            if not self.tools.auto_run: messagebox.showwarning(L("没有预测目标", "No predicted targets"), reason.strip() +
                                                   L("\n\n可以：扩大「搜索范围」、去掉一些条件（例如个体值“等于”），再搜索一次。", "\n\nYou can widen the “Search range” or drop some conditions (e.g. IVs set to “=”) and search again."))
                    if self.mode == "run" and code != 0:
                        self.hit = False
                        msg = getattr(self, "last_note", "").strip()
                        if not msg:
                            msg = (L("未命中所选目标，请刷新后重试", "Target missed. Refresh and retry.")
                                   if code == 2 else L("请检查游戏画面，重新读取当前位置。", "Check the game and read the position again."))
                        if self.executing_row is not None and self.executing_row < len(self.rows):
                            self.rows[self.executing_row]["unavailable"] = msg
                            self.refresh_target_status()
                    if code:
                        msg = self.out.failed(self.mode, getattr(self, "last_note", ""), code)
                    else:
                        self.out.end()
                    self.last_note = ""
                    self.busy(False, msg or (L("完成", "Done") if code == 0 else L("已结束", "Finished")))
                    continue
                if line.startswith('MAP\t'):
                    try:
                        data = json.loads(line[4:])
                    except json.JSONDecodeError:
                        # Cancellation can leave a partial final log record.
                        continue
                    self.show_live_map(data)
                    continue
                if line.startswith("WILDTRY\t"):
                    try:
                        data = json.loads(line.split("\t", 1)[1])
                    except json.JSONDecodeError:
                        continue
                    self.tools.selected = data
                    self.tools.actual = ""
                    self.wait_progress.begin(["--target-wait", str(data["wait"])])
                    continue
                if line.startswith("ROW\t"):
                    try:
                        data = json.loads(line[4:])
                    except json.JSONDecodeError:
                        # Cancellation can leave a partial final log record.
                        continue
                    self.add_row(data)
                    self.status.config(text=L(f"已找到 {len(self.rows)} 个目标，继续搜索中…", f"Found {len(self.rows)} targets so far, still searching…"))
                    continue
                if self.tools.feed(line):continue
                self.wait_progress.feed(line, len(self.rows))
                if line.startswith((L('[重启]', '[Reset]'), L('[等待]', '[Waiting]'), L('[录制]', '[Recording]'))):
                    self.status.config(text=line.strip().split("]", 1)[-1].strip())
                    self.log(line)
                    continue
                if line.startswith(L("[进度]", "[Progress]")):
                    self.status.config(text=line.strip().split("]", 1)[-1].strip() + L(f"，已找到 {len(self.rows)} 个", f", {len(self.rows)} found"))
                    continue
                if line.startswith(L("[复核]", "[Retry]")):
                    self.status.config(text=line.split("]", 1)[-1].strip())
                    if L("搜索范围内没有命中", "No hit in this range") in line:
                        self.last_note = line
                if line.startswith(L("[错误]", "[Error]")) or L("没有满足条件的目标", "no targets meet the conditions") in line:
                    self.last_note = line
                    self.note_open = line.startswith(L("[错误]", "[Error]"))
                elif getattr(self, "note_open", False) and not line.startswith(("[", "ROW\t", "MAP\t")):
                    self.last_note += line                    # the advice printed under an error
                else:
                    self.note_open = False
                if line.startswith("wait="):
                    continue  # already shown in the table
                tag = "ok" if (L("[成功]", "[Success]") in line or L("[暂停]", "[Paused]") in line) else "err" if (L("[错误]", "[Error]") in line or L("[失败]", "[Failed]") in line) else None
                self.log(line, tag)
                if L("[成功]", "[Success]") in line:
                    self.hit = True
                if line.startswith(L("[按键交还]", "[Input handoff]")):
                    self.handoff_warning = line.split("]", 1)[1].strip()
                if L('[手动操作]', '[Manual]') in line:
                    self.manual_control = True
                if L('[结束] 未命中', '[End] Not hit') in line and self.executing_row is not None:
                    if self.executing_row < len(self.rows):
                        self.rows[self.executing_row]['unavailable'] = L('本次未命中，刷新后再试', 'Missed this time; refresh and try again')
        except queue.Empty:
            pass
        if time.time() >= self.next_target_check:
            self.refresh_target_status()
            self.next_target_check = time.time() + 1
        self.root.after(100, self.pump)

    def add_row(self, r):
        i = len(self.rows)
        self.rows.append(r)
        g = {"M": "♂", "F": "♀", "-": "—"}.get(r.get("gender") or "", "")
        sp = r.get("species_id")
        name = zh_name(sp, r.get("species", "")) + (L(f"（{r['letter']}）", f" ({r['letter']})") if r.get("letter") else "")
        self.tree.insert("", "end", iid=str(i), tags=("a" if i % 2 == 0 else "b",), values=(
            L('验证中', 'Checking'), f"{r['wait']:,}", r["press"], r["pid"], species_cell(name, r["shiny"]), r.get("level") or "",
            g, r["nature"], abilities.name(r.get("ability_id")),
            wild_iv_text(r),
            "★" if r["shiny"] else ""))
        self.tools.insert(i,r)

    def method_name(self, method=None):
        return {"scent": L("甜甜香气", "Sweet Scent"), "fish": L("钓鱼", "Fishing")}[method or self.method.get()]

    def paint_method(self):
        for value, b in getattr(self, "method_buttons", {}).items():
            on = self.method.get() == value
            b.config(bg=BLUE if on else "#e5e9f2", fg="white" if on else NAVY_DK,
                     activeforeground="white" if on else NAVY_DK)

    def change_method(self):
        """甜甜香气 <-> 钓鱼: new hint and species list; listed targets belong to
        the other method, so the table is cleared."""
        if self.proc:
            self.method.set(self.shown_method)
            self.paint_method()
            return
        if getattr(self, "shown_method", None) == self.method.get():
            return
        self.shown_method = self.method.get()
        self.paint_method()
        self.live_ready_id = None
        title, self.save_text, self.species = map_species(self.game.get(), self.method.get())
        self.cond_title.config(text=title)
        self.save_lbl.config(text=self.save_text)
        self.set_species(self.species)
        self.tree.delete(*self.tree.get_children())
        self.tools.summary.config(text="")
        self.tools.filter_context=None
        self.rows = []
        self.refresh_run_button()
        self.log(L("\n刷闪方式：", "\nMethod: ") + self.method_name() + "\n")
        self.status.config(text=L("已切换为", "Switched to ") + self.method_name())

    def calibrated_method(self):
        """'fish' / 'scent' of the position read last time for this game (None: none)."""
        from emulator import memory_discovery as md
        try:
            cal = md.load_cfg(GAMES[self.game.get()][1]).get("calibration") or {}
        except Exception:
            return None
        if not cal:
            return None
        return "fish" if cal.get("method") == "fish" else "scent"

    def show_live_map(self, data):
        selected_id = self.selected_species() if self.mode == 'search' or getattr(self,'reset_search',False) else None
        self.live_ready_id = data.get('ready_id')
        species = [(species_label(item['id'], item['name']), item['id'])
                   for item in data['species']]
        # Tanoby Chambers: one entry per Unown letter (the letter is fixed by the slot)
        species += [(L(f"未知图腾（{item['letter']}）", f"Unown ({item['letter']})"), ("letter", tuple(item['slots'])))
                    for item in data.get('letters') or []]
        self.set_species(species, selected_id)
        how = ""
        if data.get("method") == "fish":
            from rng.fishing_model import ROD_NAMES
            how = L(f" · {ROD_NAMES.get(data.get('rod'), '钓竿')}", f" · {ROD_NAMES.get(data.get('rod'), 'rod')}")
        if data.get("lead"):
            how += L(f" · 首位特性：{data['lead']}", f" · Lead ability: {data['lead']}")
        self.cond_title.config(text=L('当前位置：', 'Current location: ') + data['name'] + how)
        self.save_lbl.config(text=L(f"TID {data['tid']:05d}   SID {data['sid']:05d}"
                                  "      换了位置后再点「读取当前位置」", f"TID {data['tid']:05d}   SID {data['sid']:05d}      Click “Read current position” again after moving"))

        if data.get('method') == 'fish' and data.get('feebas_tile') is not None:
            tile = (L('当前水格可钓到丑丑鱼。可在上方选择丑丑鱼。', 'Feebas tile confirmed. Select Feebas above.')
                    if data['feebas_tile'] else
                    L('普通钓点。要钓丑丑鱼，请换一个水格后重新读取。', 'Regular tile. For Feebas, face a different tile and read again.'))
            self.save_lbl.config(text=tile)

    def refresh_run_button(self):
        selected = self.tree.selection()
        ready = not getattr(self.proc, "cancelled", False) and not getattr(self, "pending_run", None) and (not self.proc or self.searching()) and bool(selected) and \
            not self.row_unavailable(self.rows[int(selected[0])])
        run_button_state(self.b_run, ready)

    def searching(self):
        """A search / position read is running: its listed rows can be run
        (that stops the search first)."""
        return bool(self.proc) and self.mode in ("search", "capture")

    def row_unavailable(self, row):
        from automation.target_status import unavailable_reason
        if self.proc and not self.searching():
            return L('任务进行中', 'A task is running')
        return row.get('unavailable') or unavailable_reason(row.get('snapshot'), self.target_context)

    def refresh_target_status(self):
        if not self.rows:
            return
        from automation.target_status import snapshot
        _, code, rom, _ = GAMES[self.game.get()]
        self.target_context = snapshot(rom, code)
        for i, row in enumerate(self.rows):
            reason = self.row_unavailable(row)
            item = str(i)
            if not self.tree.exists(item):
                continue
            self.tree.set(item, 'status', reason or L('可执行', 'Ready to run'))
            self.tree.item(item, tags=self.tools.style(i,reason))
            if reason and item in self.tree.selection():
                self.tree.selection_remove(item)
        self.refresh_run_button()

    def guard_row_click(self, event):
        self.refresh_target_status()
        item = self.tree.identify_row(event.y)
        if item and self.row_unavailable(self.rows[int(item)]):
            self.tree.selection_remove(*self.tree.selection())
            self.status.config(text=self.row_unavailable(self.rows[int(item)]))
            return 'break'

    def on_target_selected(self, event=None):
        for item in self.tree.selection():
            if self.row_unavailable(self.rows[int(item)]):
                self.tree.selection_remove(item)
        self.refresh_run_button()

    def double_click_row(self, event):
        item = self.tree.identify_row(event.y)
        if not item or self.row_unavailable(self.rows[int(item)]):
            return 'break'
        self.run_selected()
        return 'break'

    def navigate_row(self, step):
        selected = self.tree.selection()
        start = int(selected[0]) if selected else (-1 if step > 0 else len(self.rows))
        for i in range(start + step, len(self.rows) if step > 0 else -1, step):
            if not self.row_unavailable(self.rows[i]):
                self.tree.selection_set(str(i))
                self.tree.focus(str(i))
                self.tree.see(str(i))
                break
        return 'break'

    def busy(self, running, text):
        for button in (self.b_import, self.b_capture, self.b_reset, self.b_auto_reseed, self.b_refresh):
            button.config(state='disabled' if running else 'normal')
        self.b_search.config(state="disabled" if running else "normal")
        self.refresh_run_button()
        self.b_stop.config(state="normal" if running else "disabled")
        set_running_dot(self, running)
        if not running:
            self.tools.disable()
            self.wait_progress.end()
            if getattr(self,"mode",None)=="run":self.tools.refresh()
            if getattr(self,"hit",False): self.tools.result()
        if not running and getattr(self, "hit", False):
            text = L('★ 闪光已命中，脚本已停止，可直接手动捕捉', '★ Shiny hit! The script has stopped; catch it by hand') if self.manual_control else L('★ 命中目标！模拟器已暂停在遭遇画面', '★ Target hit! The emulator is paused on the encounter screen')
            text = getattr(self, "handoff_warning", "") or text
            self.hit = False
        self.status.config(text=text, fg=RED if self.out.issue else NAVY_DK)

    def stop(self):
        if self.proc:
            self.tools.disable()
            self.wait_progress.end()
            self.status.config(text=L("正在停止…", "Stopping…"))
            from worker_control import cancel
            self.pending_run = None
            self.proc.handoff = None
            cancel(self.proc)
            self.log(L("\n[正在停止] 等待任务退出…\n", "\n[Stopping] Waiting for worker exit…\n"))

    def on_close(self):
        if self.any_running() and not messagebox.askyesno(L("退出", "Quit"), L("还在运行，确定停止并退出吗？", "Still running. Stop and quit?")):
            return
        self.stop()
        for page in (self.starter_win, self.tidsid_win, self.egg_win):
            if getattr(page, "proc", None):
                page.stop()
        def close_when_ready():
            if self.any_running():
                self.root.after(100, close_when_ready)
            else:
                self.egg_win.detach()
                self.root.destroy()
        close_when_ready()


def run_gui(setup=None):
    from app_paths import initialize
    initialize()
    root = tk.Tk()
    try:
        root.tk.call("tk", "scaling", 1.25)
    except tk.TclError:
        pass
    app = App(root)
    if setup:
        setup(app)
    if os.environ.get("GBA_GUI_DEMO"):  # sample rows, only for screenshots/docs
        for w, p, pid, sp, lv, g, n, iv in [
                (598, "B25698D6", "9B8C843B", 290, 4, "F", L("温顺", "Gentle"), [21, 5, 22, 12, 19, 6]),
                (35620, "FBE52D5C", "247D3BC9", 286, 5, "M", L("坦率", "Docile"), [13, 8, 30, 20, 31, 22]),
                (40454, "45E87006", "D0B2CF07", 286, 5, "F", L("胆小", "Timid"), [9, 8, 24, 4, 3, 0])]:
            app.add_row({"wait": w, "press": p, "pid": pid, "species_id": sp, "species": "", "level": lv,
                         "gender": g, "nature": n, "ivs": iv, "shiny": True})
    root.mainloop()


if __name__ == "__main__":
    run_gui()
