"""「定点刷闪」: fixed (static battle / gift / egg) Pokemon of FireRed and
LeafGreen (JP). The player stops in front of the Pokemon / NPC / ball (or on
the tile before a trigger); the program recognises which target it is from
the live map, position, facing direction and the object faced, and then works
the same way for every target:

  * from the ready state it presses A, waits 500 frames, presses A ... until a
    press makes the game create the Pokemon (enemy party for battles, the next
    party slot for gifts/eggs). The state before that last press is the
    "checkpoint" - for Zapdos it is the ready state itself (setwildbattle runs
    right after A), for Lapras it is the text box before givemon, for Snorlax
    the YES/NO question, and so on. Nothing about the text is assumed.
  * the RNG seed at the start of every frame after the checkpoint is recorded
    (or proven to advance exactly once per frame);
  * 6 real presses at different frames measure the number of RNG advances
    from the press frame to the generation (all must agree);
  * every target is CreateMon(..., USE_RANDOM_IVS, no fixed PID, OT = player)
    in pret pokefirered: PID = Random32 (low half first), then 2 x Random for
    the IVs = Method 1 (checked against every real press).

Only reads memory, presses buttons, advances frames and uses savestates.
"""
import datetime
import hashlib
import json
import os
import re
import struct
import uuid

from app_paths import ROOT
from emulator.controller import BridgeError
from rng.emerald_rng import advance, distance, next_state
from rng.pk3 import decode
from rng.pokemon import is_shiny, gender_of, fmt_ivs, nature_name, nature_short, STATS
from automation.starter import method1, Pred, criteria_match
from i18n import L  # noqa: E402

SLOT_READY, SLOT_CHECK, SLOT_SUCCESS = 3, 4, 10
CAL_WAITS = (0, 1, 2, 9, 40, 177)
STEP_IDLE = 500                 # frames after each A while looking for the checkpoint
MAX_STEPS = 30                  # Celio's Sapphire talk needs 15 presses

# RAM per game (JP, all observed live). Ruby / Sapphire keep the save blocks
# at fixed addresses (sb1 / sb2), Emerald and FRLG behind pointers. flags /
# vars: offsets of the event flags and variables in SaveBlock1.
_FRLG = {"rng": 0x03005040, "sb1_ptr": 0x03005048, "sb2_ptr": 0x0300504C, "party": 0x020241E4,
         "enemy": 0x02023F8C, "objects": 0x02036D6C, "flags": 0xEE0, "vars": 0x1000}
_RS = {"rng": 0x03004748, "sb1": 0x02025494, "sb2": 0x02024C04, "party": 0x03004290,
       "enemy": 0x030044F0, "objects": 0x030047D0, "flags": 0x1220, "vars": 0x1340}
RAMS = {"BPRJ": _FRLG, "BPGJ": _FRLG, "AXVJ": _RS, "AXPJ": _RS,
        "BPEJ": {"rng": 0x03005AE0, "sb1_ptr": 0x03005AEC, "sb2_ptr": 0x03005AF0, "party": 0x02024190,
                 "enemy": 0x020243E8, "objects": 0x02036FF0, "flags": 0x1270, "vars": 0x139C}}
RAM = _FRLG
FRLG_CODES = ("BPRJ", "BPGJ")
RSE_CODES = ("AXVJ", "AXPJ", "BPEJ")
CODES = FRLG_CODES + RSE_CODES
DIRS = {1: (0, 1), 2: (0, -1), 3: (-1, 0), 4: (1, 0)}        # facing: down, up, left, right
DIR_ZH = {1: L("下", "down"), 2: L("上", "up"), 3: L("左", "left"), 4: L("右", "right")}
FLAG_FOUGHT_HO_OH = 0x2F3

# key -> target. kind: battle | gift | egg.  obj: (map group, map num, local id)
# of the object to face; coord: tile to step on (Ho-Oh). need: flags that must
# be set (1) / clear (0) for the event to run, with the reason shown.
# status: "verified" only after a live hit of a predicted target (per game).
T = {}


def target(key, **kw):
    kw["key"] = key
    T[key] = kw


target("starter_bulbasaur", name=L("妙蛙种子（御三家）", "Bulbasaur (starter)"), species=1, level=5, kind="gift", obj=(4, 3, 5),
       where=L("真新镇 大木研究所", "Pallet Town, Oak's Lab"), how=L("站在桌上左边那颗精灵球正下方，按 ↑ 面朝球，不要按 A。", "Stand right below the left Poké Ball on the table, press ↑ to face it, do not press A."),
       need=[], note=L("程序自动按 A 选球、选「はい」，在「げんきが いいぞ!」时按准帧确认。", "The program presses A, picks the ball, chooses “はい” (Yes) and confirms on the exact frame at “げんきが いいぞ!”."))
target("starter_squirtle", name=L("杰尼龟（御三家）", "Squirtle (starter)"), species=7, level=5, kind="gift", obj=(4, 3, 6),
       where=L("真新镇 大木研究所", "Pallet Town, Oak's Lab"), how=L("站在桌上中间那颗精灵球正下方，按 ↑ 面朝球，不要按 A。", "Stand right below the middle Poké Ball on the table, press ↑ to face it, do not press A."), need=[], note=L("同上。", "Same as above."))
target("starter_charmander", name=L("小火龙（御三家）", "Charmander (starter)"), species=4, level=5, kind="gift", obj=(4, 3, 7),
       where=L("真新镇 大木研究所", "Pallet Town, Oak's Lab"), how=L("站在桌上右边那颗精灵球正下方，按 ↑ 面朝球，不要按 A。", "Stand right below the right Poké Ball on the table, press ↑ to face it, do not press A."), need=[], note=L("同上。", "Same as above."))
target("snorlax12", name=L("卡比兽（12号道路）", "Snorlax (Route 12)"), species=143, level=30, kind="battle", obj=(3, 30, 5),
       where=L("12号道路 桥南端睡着的卡比兽", "Route 12, the sleeping Snorlax at the south end of the bridge"), how=L("站在卡比兽正下方一格，按 ↑ 面朝它，不要按 A。", "Stand one tile below Snorlax, press ↑ to face it, do not press A."),
       need=[(0x23D, 1, L("需要宝可梦之笛", "Needs the Poké Flute")), (0x054, 0, L("这只卡比兽已经醒过了", "This Snorlax has already been woken"))],
       note=L("程序按 A、选「はい」吹笛子，在生成前的最后一句按准帧确认。", "The program presses A, chooses “はい” (Yes) to play the flute, and confirms on the exact frame at the last line before generation."))
target("snorlax16", name=L("卡比兽（16号道路）", "Snorlax (Route 16)"), species=143, level=30, kind="battle", obj=(3, 34, 10),
       where=L("16号道路 西门外睡着的卡比兽", "Route 16, the sleeping Snorlax outside the west gate"), how=L("站在卡比兽正下方一格，按 ↑ 面朝它，不要按 A。", "Stand one tile below Snorlax, press ↑ to face it, do not press A."),
       need=[(0x23D, 1, L("需要宝可梦之笛", "Needs the Poké Flute")), (0x080, 0, L("这只卡比兽已经醒过了", "This Snorlax has already been woken"))], note=L("同12号道路。", "Same as Route 12."))
target("electrode1", name=L("顽皮雷弹（无人发电厂·南）", "Electrode (Power Plant, south)"), species=101, level=34, kind="battle", obj=(1, 95, 8),
       where=L("无人发电厂 南侧的道具球", "Power Plant, the item ball on the south side"), how=L("站在这颗「道具球」正下方，按 ↑ 面朝它，不要按 A。", "Stand right below this “item ball”, press ↑ to face it, do not press A."),
       need=[(0x2D0, 0, L("这只顽皮雷弹已经打过了", "This Electrode has already been fought"))], note=L("对它按 A 的瞬间就生成；在大地图上按准帧按 A。", "It is generated the moment you press A on it; the program presses A on the exact frame on the map."))
target("electrode2", name=L("顽皮雷弹（无人发电厂·北）", "Electrode (Power Plant, north)"), species=101, level=34, kind="battle", obj=(1, 95, 7),
       where=L("无人发电厂 北侧的道具球", "Power Plant, the item ball on the north side"), how=L("站在这颗「道具球」正下方，按 ↑ 面朝它，不要按 A。", "Stand right below this “item ball”, press ↑ to face it, do not press A."),
       need=[(0x2D1, 0, L("这只顽皮雷弹已经打过了", "This Electrode has already been fought"))], note=L("同上。", "Same as above."))
target("zapdos", name=L("闪电鸟", "Zapdos"), species=145, level=50, kind="battle", obj=(1, 95, 6),
       where=L("无人发电厂 最里面", "Power Plant, the far end"), how=L("站在闪电鸟正下方一格，按 ↑ 面朝它，不要按 A。", "Stand one tile below Zapdos, press ↑ to face it, do not press A."),
       need=[(0x2BF, 0, L("闪电鸟已经打过了", "Zapdos has already been fought"))], note=L("按 A 的瞬间生成（叫声之前）；在大地图上按准帧按 A。", "Generated the moment A is pressed (before its cry); the program presses A on the exact frame on the map."))
target("articuno", name=L("急冻鸟", "Articuno"), species=144, level=50, kind="battle", obj=(1, 87, 3),
       where=L("双子岛 地下4层", "Seafoam Islands B4F"), how=L("站在急冻鸟正下方一格，按 ↑ 面朝它，不要按 A。", "Stand one tile below Articuno, press ↑ to face it, do not press A."),
       need=[(0x2BE, 0, L("急冻鸟已经打过了", "Articuno has already been fought"))], note=L("按 A 的瞬间生成；在大地图上按准帧按 A。", "Generated the moment A is pressed; the program presses A on the exact frame on the map."))
target("moltres", name=L("火焰鸟", "Moltres"), species=146, level=50, kind="battle", obj=(1, 101, 1),
       where=L("1号岛 灯火山 山顶", "One Island, Mt. Ember summit"), how=L("站在火焰鸟正下方一格，按 ↑ 面朝它，不要按 A。", "Stand one tile below Moltres, press ↑ to face it, do not press A."),
       need=[(0x2BD, 0, L("火焰鸟已经打过了", "Moltres has already been fought"))], note=L("按 A 的瞬间生成；在大地图上按准帧按 A。", "Generated the moment A is pressed; the program presses A on the exact frame on the map."))
target("mewtwo", name=L("超梦", "Mewtwo"), species=150, level=70, kind="battle", obj=(1, 74, 3),
       where=L("华蓝洞窟 地下1层 最里面", "Cerulean Cave B1F, the far end"), how=L("站在超梦正下方一格，按 ↑ 面朝它，不要按 A。", "Stand one tile below Mewtwo, press ↑ to face it, do not press A."),
       need=[(0x2BC, 0, L("超梦已经打过了", "Mewtwo has already been fought"))], note=L("程序按 A 后在「ミュウ!」这句停住，按准帧按 A 才生成。", "After pressing A the program stops at the line “ミュウ!”; it is generated only when A is pressed on the exact frame."))
target("hypno", name=L("引梦貘人（3号岛 果树林）", "Hypno (Three Island, Berry Forest)"), species=97, level=30, kind="battle", obj=(1, 109, 1),
       where=L("3号岛 果树林 迷路的女孩", "Three Island, Berry Forest, the lost girl"), how=L("站在女孩旁边一格，面朝她，不要按 A。", "Stand next to the girl facing her, do not press A."),
       need=[(0x07A, 0, L("女孩已经被救出（不在果树林）", "The girl has already been rescued (not in Berry Forest)"))],
       note=L("对女孩按 A，两句对话后引梦貘人出现；程序在生成前最后一句按准帧确认。", "Press A on the girl; Hypno appears after two lines. The program confirms on the exact frame at the last line before generation."))
target("lugia", name=L("洛奇亚", "Lugia"), species=249, level=70, kind="battle", obj=(2, 38, 1),
       where=L("肚脐岩 最底层（需要配信道具「神秘船票」）", "Navel Rock, bottom floor (needs the event item MysticTicket)"), how=L("站在洛奇亚正下方一格，按 ↑ 面朝它，不要按 A。", "Stand one tile below Lugia, press ↑ to face it, do not press A."),
       need=[(0x2F2, 0, L("洛奇亚已经打过了", "Lugia has already been fought")), (0x2F5, 0, L("洛奇亚已经飞走了", "Lugia has flown away"))],
       note=L("按 A 后有一段震动和叫声动画，之后生成。", "After pressing A there is a shaking and cry animation, then generation."))
target("hooh", name=L("凤王", "Ho-Oh"), species=250, level=70, kind="battle", coord=(2, 37, 9, 12),
       where=L("肚脐岩 山顶（需要配信道具「神秘船票」）", "Navel Rock, summit (needs the event item MysticTicket)"), how=L("沿着山顶中间往上走，停在凤王落下处的前一格（再走一步就会触发），面朝上，不要再往前走。", "Walk up the middle of the summit and stop one step before where Ho-Oh lands (one more step triggers it), facing up; do not walk further."),
       need=[(FLAG_FOUGHT_HO_OH, 0, L("凤王已经打过了", "Ho-Oh has already been fought")), (0x2F6, 0, L("凤王已经飞走了", "Ho-Oh has flown away"))],
       note=L("往上走一步踩到触发点后有一段动画，之后生成；程序在大地图上按准帧按 ↑。", "Stepping up onto the trigger starts an animation, then generation; the program presses ↑ on the exact frame on the map."), press="UP")
target("deoxys", name=L("代欧奇希斯", "Deoxys"), species=410, level=30, kind="battle", obj=(2, 56, 1),
       where=L("诞生之岛（需要配信道具「极光船票」）", "Birth Island (needs the event item AuroraTicket)"), how=L("先解三角谜题：三角形每被按一次 A 就会移到别处，每次走最短的路到它旁边、面朝它再按 A，一共 10 次"
           "（步数有限，绕远路三角形会回到原位）；第 10 次后三角形回到岛中间，站在它正下方一格、面朝它，停住不要按 A。",
           "Solve the triangle puzzle first: each time you press A on the triangle it moves somewhere else; take the shortest path to it, face it and press A again, 10 times in all (steps are limited: a detour sends the triangle back). After the 10th press the triangle is back in the middle of the island: stand one tile below it facing it and stop without pressing A."),
       need=[(0x2E4, 0, L("代欧奇希斯已经打过了", "Deoxys has already been fought")), (0x2F7, 0, L("代欧奇希斯已经飞走了", "Deoxys has flown away"))],
       note=L("最后一次按 A 后石头碎裂、代欧奇希斯走近，之后生成（实测按键后第 500 次随机数）。"
            "站位来自 pret 的 sDeoxysCoords / sDeoxysStepCaps，实机走通。", "After the last A press the rock breaks and Deoxys approaches, then generation (measured: random number 500 after the press). The positions come from pret's sDeoxysCoords / sDeoxysStepCaps and were walked in the emulator."))
target("magikarp", name=L("鲤鱼王（4号道路宝可梦中心）", "Magikarp (Route 4 Pokémon Center)"), species=129, level=5, kind="gift", obj=(16, 0, 2),
       where=L("4号道路 宝可梦中心 卖鲤鱼王的大叔", "Route 4 Pokémon Center, the Magikarp salesman"), how=L("站在大叔面前、面朝他，不要按 A。身上要有 500 元，队伍要有空位。", "Stand in front of the man facing him, do not press A. You need ¥500 and a free party slot."),
       need=[(0x249, 0, L("已经买过鲤鱼王", "Magikarp already bought"))], note=L("程序按 A，在「500 元买鲤鱼王吗？」选「はい」时按准帧。", "The program presses A and presses on the exact frame when choosing “はい” (Yes) at “buy a Magikarp for ¥500?”."))
target("hitmonlee", name=L("沙瓦郎（格斗道场）", "Hitmonlee (Fighting Dojo)"), species=106, level=25, kind="gift", obj=(14, 2, 6),
       where=L("金黄市 格斗道场 左边的精灵球", "Saffron City, Fighting Dojo, the left Poké Ball"), how=L("站在左边精灵球正下方，按 ↑ 面朝球，不要按 A。队伍要有空位。", "Stand right below the left Poké Ball, press ↑ to face it, do not press A. You need a free party slot."),
       need=[(0x278, 0, L("已经拿过道场的宝可梦", "The dojo Pokémon has already been taken")), (0x060, 0, L("精灵球不在（需要先打败道场主人）", "The Poké Ball is not there (beat the dojo master first)"))],
       note=L("程序按 A，在「要沙瓦郎吗？」选「はい」时按准帧。", "The program presses A and presses on the exact frame when choosing “はい” (Yes) at “want Hitmonlee?”."))
target("hitmonchan", name=L("艾比郎（格斗道场）", "Hitmonchan (Fighting Dojo)"), species=107, level=25, kind="gift", obj=(14, 2, 7),
       where=L("金黄市 格斗道场 右边的精灵球", "Saffron City, Fighting Dojo, the right Poké Ball"), how=L("站在右边精灵球正下方，按 ↑ 面朝球，不要按 A。队伍要有空位。", "Stand right below the right Poké Ball, press ↑ to face it, do not press A. You need a free party slot."),
       need=[(0x278, 0, L("已经拿过道场的宝可梦", "The dojo Pokémon has already been taken")), (0x061, 0, L("精灵球不在（需要先打败道场主人）", "The Poké Ball is not there (beat the dojo master first)"))], note=L("同上。", "Same as above."))
target("lapras", name=L("拉普拉斯（西尔佛公司7楼）", "Lapras (Silph Co. 7F)"), species=131, level=25, kind="gift", obj=(1, 53, 2),
       where=L("西尔佛公司 7楼 左边的职员", "Silph Co. 7F, the employee on the left"), how=L("站在职员右边一格，按 ← 面朝他，不要按 A。队伍要有空位。", "Stand one tile right of the employee, press ← to face him, do not press A. You need a free party slot."),
       need=[(0x246, 0, L("已经拿过拉普拉斯", "Lapras has already been taken"))], note=L("程序按 A，在给拉普拉斯前的最后一句按准帧确认。", "The program presses A and confirms on the exact frame at the last line before Lapras is given."))
target("eevee", name=L("伊布（玉虹公寓）", "Eevee (Celadon Mansion)"), species=133, level=25, kind="gift", obj=(10, 11, 2),
       where=L("玉虹市 玉虹公寓 屋顶房间里的精灵球", "Celadon City, Celadon Mansion, the Poké Ball in the rooftop room"), how=L("站在精灵球正下方，按 ↑ 面朝球，不要按 A。队伍要有空位。", "Stand right below the Poké Ball, press ↑ to face it, do not press A. You need a free party slot."),
       need=[(0x057, 0, L("已经拿过伊布", "Eevee has already been taken"))], note=L("对球按 A 的瞬间就生成；在大地图上按准帧按 A。", "Generated the moment A is pressed on the ball; the program presses A on the exact frame on the map."))
target("fossil", name=L("化石复活（红莲岛研究所）", "Fossil revival (Cinnabar Island lab)"), species=None, level=5, kind="gift", obj=(12, 4, 2),
       where=L("红莲岛 宝可梦研究所 实验室里的研究员", "Cinnabar Island, Pokémon Lab, the researcher in the lab"), how=L("化石已交给研究员并出去走一圈，回来后站在研究员旁边、面朝他（他会走动，等他走到你面前时停住），不要按 A。队伍要有空位。", "Give the fossil to the researcher and take a walk outside; when you come back, stand next to him facing him (he walks around: stop when he is in front of you), do not press A. You need a free party slot."),
       need=[], note=L("种类由交出的化石决定（贝壳→菊石兽，甲壳→化石盔，琥珀→化石翼龙）。", "The species depends on the fossil handed in (Helix → Omanyte, Dome → Kabuto, Amber → Aerodactyl)."))
target("prize", name=L("游戏城兑换宝可梦", "Game Corner prize Pokémon"), species=None, level=None, kind="gift", obj=(10, 15, 3),
       where=L("玉虹市 游戏城对面的兑换所 左边柜台", "Celadon City, the prize exchange across from the Game Corner, left counter"), how=L("站在左边柜台前、面朝店员（隔着柜台），不要按 A。要有代币盒、足够代币和空位。", "Stand in front of the left counter facing the clerk (across the counter), do not press A. You need the Coin Case, enough coins and a free slot."),
       need=[(0x243, 1, L("需要代币盒", "Needs the Coin Case"))], note=L("在界面选要换的宝可梦；程序按 A、选那一项、选「はい」时按准帧。", "Pick the prize in the window; the program presses A, chooses it, and presses on the exact frame when choosing “はい” (Yes)."))
target("togepi", name=L("波克比蛋（5号岛 水之迷宫）", "Togepi egg (Five Island, Water Labyrinth)"), species=175, level=5, kind="egg", obj=(3, 55, 1),
       where=L("5号岛 水之迷宫 最里面的绅士", "Five Island, Water Labyrinth, the gentleman at the far end"), how=L("队伍第一只亲密度满，站在绅士正下方面朝他，不要按 A。队伍要有空位。", "The first party Pokémon must have max friendship; stand right below the gentleman facing him, do not press A. You need a free party slot."),
       need=[(0x2DA, 0, L("已经拿过蛋", "The egg has already been taken"))], note=L("程序按 A，在给蛋前的最后一句按准帧确认；蛋的闪光按你自己的表里 ID 判断。", "The program presses A and confirms on the exact frame at the last line before the egg is given; whether the egg is shiny depends on your own TID/SID."))

# Hoenn starters (Ruby / Sapphire / Emerald): Birch's bag on Route 101
# (pret Route101_EventScript_BirchsBag -> special ChooseStarter -> the chosen
# index -> ScriptGiveMon(species, 5): CreateMon with random IVs = Method 1).
# The starter is chosen on the bag screen (default cursor: the middle ball).
target("hoenn_starter", name=L("御三家（小田卷博士的背包）", "Starter (Professor Birch's bag)"), species=None, level=5, kind="gift", obj=(0, 16, 3),
       codes=RSE_CODES, where=L("101号道路 小田卷博士掉在地上的背包", "Route 101, Professor Birch's bag on the ground"),
       how=L("救博士的剧情开始后（博士被追着跑），站在背包旁边一格、面朝背包（背包正下方按 ↑ 最方便），不要按 A。"
           "在左边「选择」里选要哪一只。", "Once the rescue scene has started (the professor being chased), stand one tile next to the bag facing it (right below it pressing ↑ is easiest), do not press A. Choose which one under “Which starter” on the left."),
       need=[], note=L("程序按 A 打开背包，左右选球、按 A，在「このポケモンに する？」选「はい」时按准帧。"
                     "种类按界面的选择：木守宫 / 火稚鸡 / 水跃鱼。", "The program presses A to open the bag, picks the ball with left/right and A, and presses on the exact frame when choosing “はい” (Yes) at “このポケモンに する？”. The species follows the choice in the window: Treecko / Torchic / Mudkip."))
# ------------------------------------------------------------ Hoenn (RSE)
# Found in the ROMs with tools/static_scan.py (exact givemon / giveegg /
# setwildbattle commands tied to the map event that runs them); map ids are
# the same in the JP Ruby, Sapphire and Emerald unless a dict per game is
# given. species=None: learned from the first real press (fossils, Johto
# starters). Coord targets: stand on the tile before the trigger, facing it.
RS = ("AXVJ", "AXPJ")
E = ("BPEJ",)
target("castform", name=L("飘浮泡泡（天气研究所）", "Castform (Weather Institute)"), species=385, level=25, kind="gift", obj=(32, 1, 5),
       codes=RSE_CODES, where=L("119号道路 天气研究所 2楼 最里面的研究员", "Route 119, Weather Institute 2F, the researcher at the far end"),
       how=L("打败研究所里的坏人后，站在研究员面前、面朝他，不要按 A（红蓝宝石里他会走动，等他走到你面前时停住）。队伍要有空位。", "After beating the villains in the institute, stand in front of the researcher facing him, do not press A (in Ruby/Sapphire he walks around: stop when he is in front of you). You need a free party slot."), need=[],
       note=L("绿宝石打赢海洋队女干部后，画面一回到研究所就点「读取当前位置」。不用推进对白。",
              "In Emerald, click Read current position as soon as the lab reappears after the battle. Leave the dialogue open."))
target("wynaut_egg", name=L("小果然蛋（釜炎镇）", "Wynaut egg (Lavaridge Town)"), species=360, level=5, kind="egg", obj=(0, 12, 9),
       codes=RSE_CODES, where=L("釜炎镇 温泉旁边的老奶奶", "Lavaridge Town, the old lady by the hot spring"), how=L("站在老奶奶面前、面朝她，不要按 A。队伍要有空位。", "Stand in front of the old lady facing her, do not press A. You need a free party slot."), need=[],
       note=L("程序按 A、选「はい」，在给蛋时按准帧；蛋的闪光按你自己的表里 ID 判断。", "The program presses A, chooses “はい” (Yes) and presses on the exact frame when the egg is given; whether the egg is shiny depends on your own TID/SID."))
target("beldum", name=L("铁哑铃（大吾家）", "Beldum (Steven's house)"), species=398, level=5, kind="gift", obj=(14, 7, 2),
       codes=RSE_CODES, where=L("绿岭市 大吾的家 桌上的精灵球", "Mossdeep City, Steven's house, the Poké Ball on the table"), how=L("站在精灵球旁边、面朝球，不要按 A。队伍要有空位。", "Stand next to the Poké Ball facing it, do not press A. You need a free party slot."), need=[],
       note=L("通关后才能拿。程序按 A，在给铁哑铃时按准帧。", "Only after the Elite Four. The program presses A and presses on the exact frame when Beldum is given."))
target("hoenn_fossil", name=L("化石复活（得文公司）", "Fossil revival (Devon Corporation)"), species=None, level=20, kind="gift", obj=(11, 1, 5),
       codes=RSE_CODES, where=L("卡那兹市 得文公司 2楼 化石研究员", "Rustboro City, Devon Corporation 2F, the fossil researcher"),
       how=L("化石已交给研究员并出去走一圈，回来后站在研究员面前、面朝他，不要按 A。队伍要有空位。", "Give the fossil to the researcher and take a walk outside; when you come back, stand in front of him facing him, do not press A. You need a free party slot."), need=[],
       note=L("种类由交出的化石决定（根状化石→触手百合，爪子化石→太古羽虫），程序从实测读出。", "The species depends on the fossil handed in (Root Fossil → Lileep, Claw Fossil → Anorith); the program reads it from the measurement."))
target("johto_starter", name=L("城都御三家（小田卷研究所）", "Johto starters (Birch's lab)"), species=None, level=5, kind="gift",
       obj=[(1, 4, 4), (1, 4, 5), (1, 4, 6)], codes=E, where=L("未白镇 小田卷博士研究所 桌上的精灵球（全国图鉴后）", "Littleroot Town, Professor Birch's lab, the Poké Balls on the table (after the National Dex)"),
       how=L("站在想要的那颗精灵球旁边、面朝球，不要按 A。队伍要有空位。", "Stand next to the Poké Ball you want, facing it, do not press A. You need a free party slot."), need=[],
       note=L("种类由球决定（菊草叶 / 火球鼠 / 小锯鳄），程序从实测读出。", "The species depends on the ball (Chikorita / Cyndaquil / Totodile); the program reads it from the measurement."))
target("regirock", name=L("雷吉洛克", "Regirock"), species=401, level=40, kind="battle", obj=(24, 6, 1), codes=RSE_CODES,
       where=L("沙漠遗迹 最里面", "Desert Ruins, the far end"), how=L("站在雷吉洛克正下方一格，按 ↑ 面朝它，不要按 A。", "Stand one tile below Regirock, press ↑ to face it, do not press A."), need=[],
       note=L("按 A 后叫声、之后生成；程序在生成前的最后一步按准帧。", "After pressing A there is a cry, then generation; the program presses on the exact frame at the last step before generation."))
target("regice", name=L("雷吉艾斯", "Regice"), species=402, level=40, kind="battle", obj=(24, 67, 1), codes=RSE_CODES,
       where=L("小岛横穴 最里面", "Island Cave, the far end"), how=L("站在雷吉艾斯正下方一格，按 ↑ 面朝它，不要按 A。", "Stand one tile below Regice, press ↑ to face it, do not press A."), need=[], note=L("同雷吉洛克。", "Same as Regirock."))
target("registeel", name=L("雷吉斯奇鲁", "Registeel"), species=403, level=40, kind="battle", obj=(24, 68, 1), codes=RSE_CODES,
       where=L("古代墓穴 最里面", "Ancient Tomb, the far end"), how=L("站在雷吉斯奇鲁正下方一格，按 ↑ 面朝它，不要按 A。", "Stand one tile below Registeel, press ↑ to face it, do not press A."), need=[], note=L("同雷吉洛克。", "Same as Regirock."))
target("rayquaza", name=L("烈空坐", "Rayquaza"), species=406, level=70, kind="battle",
       obj={"BPEJ": (24, 85, 2), "AXVJ": (24, 85, 1), "AXPJ": (24, 85, 1)}, codes=RSE_CODES,
       where=L("天空之柱 顶层", "Sky Pillar, top floor"), how=L("站在烈空坐正下方一格，按 ↑ 面朝它，不要按 A。", "Stand one tile below Rayquaza, press ↑ to face it, do not press A."), need=[], note=L("按 A 后生成。", "Generated after pressing A."))
target("kyogre_e", name=L("盖欧卡（海底洞窟）", "Kyogre (Marine Cave)"), species=404, level=70, kind="battle", coord=(24, 103, 9, 26), codes=E,
       where=L("海底洞窟 最里面", "Marine Cave, the far end"), how=L("站在盖欧卡前面触发点的前一格，面朝触发点（往前一步就会开始），不要再走。", "Stand one tile before the trigger in front of Kyogre, facing the trigger (one more step starts it); do not walk further."), need=[],
       note=L("程序按方向键踩上触发点，在生成前的最后一步按准帧。", "The program steps onto the trigger with the direction key and presses on the exact frame at the last step before generation."))
target("groudon_e", name=L("固拉多（大地洞窟）", "Groudon (Terra Cave)"), species=405, level=70, kind="battle", coord=(24, 105, 17, 26), codes=E,
       where=L("大地洞窟 最里面", "Terra Cave, the far end"), how=L("站在固拉多前面触发点的前一格，面朝触发点，不要再走。", "Stand one tile before the trigger in front of Groudon, facing the trigger; do not walk further."), need=[], note=L("同盖欧卡。", "Same as Kyogre."))
target("groudon_r", name=L("固拉多（觉醒祠堂）", "Groudon (Cave of Origin)"), species=405, level=45, kind="battle", coord=(24, 42, 9, 13),
       codes=("AXVJ",), where=L("觉醒祠堂 最深处", "Cave of Origin, the deepest room"),
       how=L("固拉多正下方那一排正中间的那一格是触发点：站在它左边一格面朝右（或右边一格面朝左），不要再走。", "The middle tile of the row right below Groudon is the trigger: stand one tile left of it facing right (or one tile right of it facing left); do not walk further."), need=[],
       note=L("红宝石。程序按方向键踩上触发点，在生成前的最后一步按准帧。", "Ruby. The program steps onto the trigger with the direction key and presses on the exact frame at the last step before generation."))
target("kyogre_s", name=L("盖欧卡（觉醒祠堂）", "Kyogre (Cave of Origin)"), species=404, level=45, kind="battle", coord=(24, 42, 9, 13),
       codes=("AXPJ",), where=L("觉醒祠堂 最深处", "Cave of Origin, the deepest room"),
       how=L("盖欧卡正下方那一排正中间的那一格是触发点：站在它左边一格面朝右（或右边一格面朝左），不要再走。", "The middle tile of the row right below Kyogre is the trigger: stand one tile left of it facing right (or one tile right of it facing left); do not walk further."), need=[],
       note=L("蓝宝石。同固拉多。", "Sapphire. Same as Groudon."))
target("electrode_h1", name=L("顽皮雷弹（基地·1）", "Electrode (hideout 1)"), species=101, level=30, kind="battle",
       obj=[(24, 24, 6), (24, 75, 6)], codes=RSE_CODES, where=L("熔岩队 / 海洋队基地里伪装成道具球的那只（上）", "The one disguised as an item ball in the Team Magma / Team Aqua hideout (upper)"),
       how=L("站在这颗「道具球」旁边、面朝它，不要按 A。", "Stand next to this “item ball” facing it, do not press A."), need=[], note=L("对它按 A 就生成；在大地图上按准帧按 A。", "Generated when you press A on it; the program presses A on the exact frame on the map."))
target("electrode_h2", name=L("顽皮雷弹（基地·2）", "Electrode (hideout 2)"), species=101, level=30, kind="battle",
       obj=[(24, 24, 8), (24, 75, 8)], codes=RSE_CODES, where=L("熔岩队 / 海洋队基地里伪装成道具球的那只（下）", "The one disguised as an item ball in the Team Magma / Team Aqua hideout (lower)"),
       how=L("站在这颗「道具球」旁边、面朝它，不要按 A。", "Stand next to this “item ball” facing it, do not press A."), need=[], note=L("同上。", "Same as above."))
for _i, _loc in enumerate(((25, 18), (6, 11), (13, 10))):
    target(f"voltorb{_i + 1}", name=L(f"霹雳电球（新紫堇·{_i + 1}）", f"Voltorb (New Mauville · {_i + 1})"), species=100, level=25, kind="battle",
           obj=(24, 53, 6 + _i), codes=RSE_CODES, where=L(f"新紫堇市 伪装成道具球的霹雳电球（第 {_i + 1} 个）", f"New Mauville, the Voltorb disguised as an item ball (no. {_i + 1})"),
           how=L("站在这颗「道具球」旁边、面朝它，不要按 A。", "Stand next to this “item ball” facing it, do not press A."), need=[], note=L("对它按 A 就生成；在大地图上按准帧按 A。", "Generated when you press A on it; the program presses A on the exact frame on the map."))
for _key, _obj, _where in (("kecleon1", (0, 34, 35), L("119号道路", "Route 119")), ("kecleon2", (0, 34, 36), L("119号道路（上方草丛附近）", "Route 119 (near the upper grass)")),
                           ("kecleon3", (0, 35, 37), L("120号道路", "Route 120")), ("kecleon4", (0, 35, 38), L("120号道路", "Route 120")),
                           ("kecleon5", (0, 35, 39), L("120号道路", "Route 120")), ("kecleon6", (0, 35, 40), L("120号道路", "Route 120")),
                           ("kecleon7", (0, 35, 41), L("120号道路", "Route 120"))):
    target(_key, name=L(f"变隐龙（{_where.split(' ')[0]}·{_key[-1]}）", f"Kecleon ({_where.split(' (')[0]} · {_key[-1]})"), species=317, level=30, kind="battle", obj=_obj,
           codes=RSE_CODES, where=_where + L(" 看不见的变隐龙", " invisible Kecleon"), how=L("背包里有得文观测镜；站在那格旁边、面朝它，不要按 A。", "Have the Devon Scope in the bag; stand next to that tile facing it, do not press A."),
           need=[], note=L("对它按 A、用得文观测镜显形后生成；程序在生成前的最后一步按准帧。", "Press A on it; it is generated after the Devon Scope reveals it. The program presses on the exact frame at the last step before generation."))
target("kecleon_bridge", name=L("变隐龙（120号道路 桥上·大吾）", "Kecleon (Route 120 bridge · Steven)"), species=317, level=30, kind="battle", obj=(0, 35, 31),
       codes=RSE_CODES, where=L("120号道路 桥上挡路的变隐龙", "Route 120, the Kecleon blocking the bridge"), how=L("拿到得文观测镜后，站在桥上那格前面、面朝它，不要按 A。", "After getting the Devon Scope, stand in front of that tile on the bridge facing it, do not press A."), need=[],
       note=L("对它按 A、用得文观测镜后生成。", "Press A on it; it is generated after using the Devon Scope."))


target("roamer", name=L("游走三兽（雷公/炎帝/水君）", "Roaming beasts (Raikou / Entei / Suicune)"), species=None, level=50, kind="roamer", obj=(32, 0, 3),
       where=L("1号岛 宝可梦中心 1楼 Celio（还没交蓝宝石的存档）", "One Island Pokémon Center 1F, Celio (a save where the Sapphire has not been handed over)"),
       how=L("背包里有蓝宝石且还没交给 Celio：站在 Celio 正下方一格，按 ↑ 面朝他，不要按 A。", "With the Sapphire in the bag and not yet given to Celio: stand one tile below Celio, press ↑ to face him, do not press A."),
       need=[(0x2DC, 1, L("还没找回蓝宝石", "The Sapphire has not been recovered yet"))],
       note=L("交出蓝宝石后的对话结束时生成（种类由御三家决定：妙蛙种子→炎帝，杰尼龟→雷公，小火龙→水君）。"
            "只有还没交蓝宝石的存档能刷，交过就不能再刷；刷到后要在关都野外遇到它。"
            "注意：第三世代游走兽有已知问题，实际遇到时个体值只有 HP 和攻击是正常的，表里显示的是生成时的个体值。", "Generated when the conversation after handing over the Sapphire ends (the species depends on your starter: Bulbasaur → Entei, Squirtle → Raikou, Charmander → Suicune). Only a save that has not handed over the Sapphire can be used; once handed over it cannot be hunted again. After the hit you still have to meet it in the wild in Kanto. Note: Gen 3 roamers have a known bug: when actually encountered only the HP and Attack IVs are correct; the table shows the IVs at generation."))

# Prize Pokemon: menu index, species, level per game (pret CeladonCity_GameCorner_PrizeRoom).
PRIZES = {"BPRJ": [(63, 9), (35, 8), (147, 18), (123, 25), (137, 26)],
          "BPGJ": [(63, 7), (35, 12), (127, 18), (147, 24), (137, 18)]}
FOSSILS = {1: 138, 2: 140, 3: 142}
# Hoenn starters in bag order (internal species ids): Treecko, Torchic, Mudkip.
HOENN_STARTERS = [(277, 5), (280, 5), (283, 5)]
STARTER_DEFAULT = 1                     # the cursor starts on the middle ball


target("sudowoodo", name=L("胡说树（对战开拓区）", "Sudowoodo (Battle Frontier)"),
       species=185, level=40, kind="battle", obj=(26, 14, 14), codes=("BPEJ",), need=[],
       where=L("绿宝石 对战开拓区东区南端", "Emerald, south end of Battle Frontier Outside East"),
       how=L("贴着胡说树站好并面朝它。打开背包的「重要物品」，选中吼吼鲸喷壶，按 A 打开操作菜单。光标停在「使用」上，不要确认。",
             "Stand next to Sudowoodo and face it. In the Key Items pocket, select the Wailmer Pail and press A to open its menu. Leave the cursor on USE without confirming."),
       note=L("点「读取当前位置」后会校准并列出预测目标。选中一行，再点「刷选中目标」。",
              "Read the current position to calibrate and list predictions. Select a row, then click Hunt selected target."))

target("mew", name=L("梦幻（遥远孤岛）", "Mew (Faraway Island)"),
       species=151, level=30, kind="battle", obj=(26, 57, 1), codes=E, need=[],
       where=L("绿宝石 遥远孤岛深处的高草丛", "Emerald, tall grass inside Faraway Island"),
       how=L("跟着晃动的草丛追到梦幻，贴着它停下，面朝它藏身的那一格。不要按 A。",
             "Follow the rustling grass. Stop one tile from Mew and face the patch it is hiding in. Do not press A."),
       note=L("梦幻藏在草里时也能识别。", "Mew can be detected while hidden in the grass."))

# Separate keys preserve the original FRLG maps, scripts and screenshots.
TV_ROAMERS = ("roaming_latias", "roaming_latios")
# Task_HandleMultichoiceInput in the two supported retail Emerald ROMs.
TV_MENU_HANDLER = {"BPEJ": 0x080E1569, "BPEE": 0x080E2059}
EMERALD_ROAMER_OFFSET = 0x31DC
for _key, _species, _cn, _en, _move in (
        ("roaming_latias", 407, "拉帝亚斯", "Latias", "UP"),
        ("roaming_latios", 408, "拉帝欧斯", "Latios", "DOWN")):
    target(_key, name=L(_cn + "（电视剧情·游走）", _en + " (TV roamer)"),
           species=_species, level=40, kind="roamer", codes=E, press="A", color_key=_move,
           where=L("未白镇，主角家一楼", "Littleroot Town, downstairs in your house"),
           how=L("通关后看电视，等妈妈问起颜色。红色和蓝色两个选项都出现时停手，回到工具点「读取当前位置」。",
                 "After the Hall of Fame, watch TV at home. When Mom asks about the color and both choices appear, leave the menu open and click Read current position."),
           need=[], note=L("工具按目标选色。红色是拉帝亚斯，蓝色是拉帝欧斯。命中后去丰缘野外遇到并捕捉它。",
                           "The tool selects red for Latias or blue for Latios. After the hit, find and catch the roamer in Hoenn."))


ISLAND_KEYS = ("mew", "latias", "latios", "lugia_e", "hooh_e", "deoxys_e")
for _key, _cn, _en, _sp, _rom in (
        ("latias", "拉帝亚斯", "Latias", 407, "AXV"),
        ("latios", "拉帝欧斯", "Latios", 408, "AXP")):
    target(_key, name=L(_cn + "（南方孤岛）", _en + " (Southern Island)"), species=_sp,
           level=50, kind="battle", codes=tuple(c for c in RSE_CODES if c.startswith(_rom) or c in E),
           coord=(26,10,13,11), press="A", need=[],
           where=L("南方孤岛深处（无限船票）", "Southern Island interior (Eon Ticket)"),
           how=L("站在中央石碑正下方一格，面朝石碑，不要按 A。", "Stand one tile below the central stone and face it. Do not press A."),
           note=L("绿宝石遇到的是没有在丰缘游走的那一只。", "In Emerald the island holds the Pokémon that did not roam Hoenn."))
target("lugia_e", name=L("洛奇亚（肚脐岩）", "Lugia (Navel Rock)"), species=249, level=70, kind="battle",
       codes=E, obj=(26,87,1), need=[], where=L("绿宝石 肚脐岩最底层（神秘船票）", "Emerald, Navel Rock bottom (MysticTicket)"),
       how=L("贴近洛奇亚，面朝它，不要按 A。", "Stand next to Lugia and face it. Do not press A."),
       note=L("由工具触发对战。", "The tool starts the battle."))
target("hooh_e", name=L("凤王（肚脐岩）", "Ho-Oh (Navel Rock)"), species=250, level=70, kind="battle",
       codes=E, coord=(26,75,12,10), press="UP", need=[], where=L("绿宝石 肚脐岩山顶（神秘船票）", "Emerald, Navel Rock summit (MysticTicket)"),
       how=L("沿中间往上走，在坐标 (12, 10) 面朝上停下。再往上一步就会触发剧情，请勿继续走。", "Face north at (12, 10). Stop one step before triggering the scene."),
       note=L("由工具向上走最后一步。", "The tool takes the final step."))
target("deoxys_e", name=L("代欧奇希斯（诞生之岛）", "Deoxys (Birth Island)"), species=410, level=30, kind="battle",
       codes=E, obj=(26,58,1), need=[], where=L("绿宝石 诞生之岛（极光船票）", "Emerald, Birth Island (AuroraTicket)"),
       how=L("步行到初始三角形正下方一格，面朝上，不要按 A。工具会自动解谜。若已解到最后一步，面朝红色三角形停下即可。",
             "On foot, face the untouched triangle from one tile below. Do not press A. The tool solves the puzzle. You can also face the final red triangle."),
       note=L("解谜中途请离岛再回来，从初始位置开始。", "If partway through the puzzle, leave and re-enter the island to reset it."))



def family(key):
    """Targets that are the same Pokemon at several spots (kecleon1..7,
    voltorb1..3, electrode_h1/2, snorlax12/16 ...) count as one choice."""
    return re.sub(r"\d+$", "", key)


def choices(code):
    """(species, level) options the user picks from in this game (prize / starter)."""
    if code in RSE_CODES:
        return HOENN_STARTERS
    return PRIZES.get(code, [])


def targets_for(code):
    options = [t for t in T.values() if code in t.get("codes", FRLG_CODES)]
    return sorted(options, key=lambda t: t["key"] not in ISLAND_KEYS)


def objs_of(t, code):
    """[(group, num, local id)] a target's object can be, in this game."""
    o = t.get("obj")
    if isinstance(o, dict):
        o = o.get(code)
    if not o:
        return []
    return list(o) if isinstance(o, list) else [o]


def coord_of(t, code):
    c = t.get("coord")
    return c.get(code) if isinstance(c, dict) else c


def place_of(t, code):
    objs = objs_of(t, code)
    return objs[0] if objs else coord_of(t, code)


DIR_KEY = {1: "DOWN", 2: "UP", 3: "LEFT", 4: "RIGHT"}      # VAR ...WHICH_FOSSIL -> Omanyte, Kabuto, Aerodactyl

UNSUPPORTED = []
ROAMER_OFF = 0x30D0             # SaveBlock1: struct Roamer {u32 ivs; u32 personality; u16 species, hp; u8 level ...}
ROAMER_SPECIES = {243: L("雷公", "Raikou"), 244: L("炎帝", "Entei"), 245: L("水君", "Suicune")}

# Live verification records (filled from real presses, see README / logs/static_*.jsonl).
VERIFIED = {
    ("articuno", "BPGJ"): L("实机命中 2/2，闪光 PID 27FBDEE3（等待 20261 帧）", "Live hits 2/2, shiny PID 27FBDEE3 (waited 20261 frames)"),
    ("deoxys", "BPGJ"): L("实机命中 2/2，闪光 PID 9F9C6684（等待 2928 帧）", "Live hits 2/2, shiny PID 9F9C6684 (waited 2928 frames)"),
    ("eevee", "BPGJ"): L("实机命中 2/2，闪光 PID 70B289AA（等待 17092 帧）", "Live hits 2/2, shiny PID 70B289AA (waited 17092 frames)"),
    ("electrode1", "BPGJ"): L("实机命中 2/2，闪光 PID E167187D（等待 20759 帧）", "Live hits 2/2, shiny PID E167187D (waited 20759 frames)"),
    ("electrode2", "BPGJ"): L("实机命中 2/2，闪光 PID 89FB70E1（等待 957 帧）", "Live hits 2/2, shiny PID 89FB70E1 (waited 957 frames)"),
    ("fossil", "BPGJ"): L("实机命中 6/6，闪光 PID AD2E5434（等待 882 帧）（菊石兽/化石盔/化石翼龙各测）", "Live hits 6/6, shiny PID AD2E5434 (waited 882 frames) (Omanyte/Kabuto/Aerodactyl each tested)"),
    ("hitmonchan", "BPGJ"): L("实机命中 2/2，闪光 PID 0059F944（等待 663 帧）", "Live hits 2/2, shiny PID 0059F944 (waited 663 frames)"),
    ("hitmonlee", "BPGJ"): L("实机命中 2/2，闪光 PID FC000519（等待 13 帧）", "Live hits 2/2, shiny PID FC000519 (waited 13 frames)"),
    ("hooh", "BPGJ"): L("实机命中 2/2，闪光 PID D7BC2EA7（等待 3901 帧）", "Live hits 2/2, shiny PID D7BC2EA7 (waited 3901 frames)"),
    ("hypno", "BPGJ"): L("实机命中 2/2，闪光 PID B7254E3B（等待 9209 帧）", "Live hits 2/2, shiny PID B7254E3B (waited 9209 frames)"),
    ("lapras", "BPGJ"): L("实机命中 2/2，闪光 PID A04D5951（等待 1496 帧）", "Live hits 2/2, shiny PID A04D5951 (waited 1496 frames)"),
    ("lugia", "BPGJ"): L("实机命中 2/2，闪光 PID B953404D（等待 5038 帧）", "Live hits 2/2, shiny PID B953404D (waited 5038 frames)"),
    ("magikarp", "BPGJ"): L("实机命中 2/2，闪光 PID 6A689375（等待 21545 帧）", "Live hits 2/2, shiny PID 6A689375 (waited 21545 frames)"),
    ("mewtwo", "BPGJ"): L("实机命中 2/2，闪光 PID 8930702D（等待 4282 帧）", "Live hits 2/2, shiny PID 8930702D (waited 4282 frames)"),
    ("moltres", "BPGJ"): L("实机命中 2/2，闪光 PID 42FABBE5（等待 12824 帧）", "Live hits 2/2, shiny PID 42FABBE5 (waited 12824 frames)"),
    ("prize", "BPGJ"): L("实机命中 4/4，闪光 PID 0629FF31（等待 5476 帧）（火红：凯西、多边兽；叶绿：凯西、凯罗斯）", "Live hits 4/4, shiny PID 0629FF31 (waited 5476 frames) (FireRed: Abra, Porygon; LeafGreen: Abra, Pinsir)"),
    ("roamer", "BPGJ"): L("实机命中 2/2，闪光 PID 8056AA76（等待 27834 帧）", "Live hits 2/2, shiny PID 8056AA76 (waited 27834 frames)"),
    ("snorlax12", "BPGJ"): L("实机命中 2/2，闪光 PID 48EDB1F1（等待 2705 帧）", "Live hits 2/2, shiny PID 48EDB1F1 (waited 2705 frames)"),
    ("snorlax16", "BPGJ"): L("实机命中 2/2，闪光 PID 431DBA03（等待 1622 帧）", "Live hits 2/2, shiny PID 431DBA03 (waited 1622 frames)"),
    ("starter_squirtle", "BPGJ"): L("实机命中 2/2，闪光 PID A65E5F46（等待 3615 帧）", "Live hits 2/2, shiny PID A65E5F46 (waited 3615 frames)"),
    ("togepi", "BPGJ"): L("实机命中 2/2，闪光 PID D045FA61（等待 10165 帧）", "Live hits 2/2, shiny PID D045FA61 (waited 10165 frames)"),
    ("zapdos", "BPGJ"): L("实机命中 2/2，闪光 PID A5795C60（等待 5772 帧）", "Live hits 2/2, shiny PID A5795C60 (waited 5772 frames)"),
    ("articuno", "BPRJ"): L("实机命中 3/4（未中的 1 次发生在修正“大地图种子序列只检查 600 帧”之前，修正后全中），闪光 PID 014A0B51（等待 2992 帧）", "Live hits 3/4 (the one miss happened before the fix “overworld seed sequence only checked 600 frames”; all hit after it), shiny PID 014A0B51 (waited 2992 frames)"),
    ("deoxys", "BPRJ"): L("实机命中 2/2，闪光 PID B359B943（等待 5377 帧）", "Live hits 2/2, shiny PID B359B943 (waited 5377 frames)"),
    ("eevee", "BPRJ"): L("实机命中 2/2，闪光 PID 472C4D31（等待 8288 帧）", "Live hits 2/2, shiny PID 472C4D31 (waited 8288 frames)"),
    ("electrode1", "BPRJ"): L("实机命中 3/4（未中的 1 次发生在修正“大地图种子序列只检查 600 帧”之前，修正后全中），闪光 PID D211D80F（等待 9672 帧）", "Live hits 3/4 (the one miss happened before the fix “overworld seed sequence only checked 600 frames”; all hit after it), shiny PID D211D80F (waited 9672 frames)"),
    ("electrode2", "BPRJ"): L("实机命中 3/4（未中的 1 次发生在修正“大地图种子序列只检查 600 帧”之前，修正后全中），闪光 PID 3A47305B（等待 11239 帧）", "Live hits 3/4 (the one miss happened before the fix “overworld seed sequence only checked 600 frames”; all hit after it), shiny PID 3A47305B (waited 11239 frames)"),
    ("fossil", "BPRJ"): L("实机命中 6/6，闪光 PID A98CA395（等待 5619 帧）（菊石兽/化石盔/化石翼龙各测）", "Live hits 6/6, shiny PID A98CA395 (waited 5619 frames) (Omanyte/Kabuto/Aerodactyl each tested)"),
    ("hitmonchan", "BPRJ"): L("实机命中 2/2，闪光 PID 23792965（等待 12918 帧）", "Live hits 2/2, shiny PID 23792965 (waited 12918 frames)"),
    ("hitmonlee", "BPRJ"): L("实机命中 2/2，闪光 PID B37DB964（等待 4303 帧）", "Live hits 2/2, shiny PID B37DB964 (waited 4303 frames)"),
    ("hooh", "BPRJ"): L("实机命中 2/2，闪光 PID A0ADAAB4（等待 3367 帧）", "Live hits 2/2, shiny PID A0ADAAB4 (waited 3367 frames)"),
    ("hypno", "BPRJ"): L("实机命中 2/2，闪光 PID FBF7F1E9（等待 15165 帧）", "Live hits 2/2, shiny PID FBF7F1E9 (waited 15165 frames)"),
    ("lapras", "BPRJ"): L("实机命中 2/2，闪光 PID CF48C555（等待 7816 帧）", "Live hits 2/2, shiny PID CF48C555 (waited 7816 frames)"),
    ("lugia", "BPRJ"): L("实机命中 2/2，闪光 PID C7E7CDFD（等待 836 帧）", "Live hits 2/2, shiny PID C7E7CDFD (waited 836 frames)"),
    ("magikarp", "BPRJ"): L("实机命中 2/2，闪光 PID 5F095511（等待 8766 帧）", "Live hits 2/2, shiny PID 5F095511 (waited 8766 frames)"),
    ("mewtwo", "BPRJ"): L("实机命中 2/2，闪光 PID D483DE9A（等待 3378 帧）", "Live hits 2/2, shiny PID D483DE9A (waited 3378 frames)"),
    ("moltres", "BPRJ"): L("实机命中 2/2，闪光 PID 0DAD07B4（等待 25950 帧）", "Live hits 2/2, shiny PID 0DAD07B4 (waited 25950 frames)"),
    ("prize", "BPRJ"): L("实机命中 4/4，闪光 PID 014A0B56（等待 2006 帧）（火红：凯西、多边兽；叶绿：凯西、凯罗斯）", "Live hits 4/4, shiny PID 014A0B56 (waited 2006 frames) (FireRed: Abra, Porygon; LeafGreen: Abra, Pinsir)"),
    ("roamer", "BPRJ"): L("实机命中 2/2，闪光 PID 15B73F90（等待 1529 帧）", "Live hits 2/2, shiny PID 15B73F90 (waited 1529 frames)"),
    ("snorlax12", "BPRJ"): L("实机命中 2/2，闪光 PID 09D203CC（等待 898 帧）", "Live hits 2/2, shiny PID 09D203CC (waited 898 frames)"),
    ("snorlax16", "BPRJ"): L("实机命中 2/2，闪光 PID A99FA383（等待 27718 帧）", "Live hits 2/2, shiny PID A99FA383 (waited 27718 frames)"),
    ("starter_charmander", "BPRJ"): L("实机命中 2/2，闪光 PID C831C22D（等待 2736 帧）", "Live hits 2/2, shiny PID C831C22D (waited 2736 frames)"),
    ("togepi", "BPRJ"): L("实机命中 2/2，闪光 PID 49056322（等待 11061 帧）", "Live hits 2/2, shiny PID 49056322 (waited 11061 frames)"),
    ("zapdos", "BPRJ"): L("实机命中 2/2，闪光 PID CB3AC121（等待 13568 帧）", "Live hits 2/2, shiny PID CB3AC121 (waited 13568 frames)"),
    ("hoenn_starter", "BPEJ"): L("实机命中 5/5，三只都测（闪光水跃鱼/木守宫/火稚鸡 PID 39E1CA8A 等，界面完整流程 1 次）", "Live hits 5/5, all three tested (shiny Mudkip/Treecko/Torchic PID 39E1CA8A etc., full window flow once)"),
    ("hoenn_starter", "AXVJ"): L("实机命中 4/4，三只都测（闪光 PID A743137D、912A2511）", "Live hits 4/4, all three tested (shiny PID A743137D, 912A2511)"),
    ("hoenn_starter", "AXPJ"): L("实机命中 4/4，三只都测（闪光 PID A743137D、4DBCF984、A76C1357）", "Live hits 4/4, all three tested (shiny PID A743137D, 4DBCF984, A76C1357)"),
    # Hoenn targets: tools/rse_static_lab.py (test save copies, logs/rse_static_lab.jsonl)
    ("beldum", "BPEJ"): L("实机命中 1/1，闪光 PID 39E1CA8A（等待 905 帧）", "Live hits 1/1, shiny PID 39E1CA8A (waited 905 frames)"),
    ("beldum", "AXVJ"): L("实机命中 1/1，闪光 PID A72B94A5（等待 11668 帧）", "Live hits 1/1, shiny PID A72B94A5 (waited 11668 frames)"),
    ("beldum", "AXPJ"): L("实机命中 1/1，闪光 PID A72B94A5（等待 11637 帧）", "Live hits 1/1, shiny PID A72B94A5 (waited 11637 frames)"),
    ("castform", "BPEJ"): L("实机命中 1/1，闪光 PID 39E1CA8A（等待 1215 帧）", "Live hits 1/1, shiny PID 39E1CA8A (waited 1215 frames)"),
    ("castform", "AXVJ"): L("实机命中 1/1，闪光 PID D2DDE154（等待 5392 帧）", "Live hits 1/1, shiny PID D2DDE154 (waited 5392 frames)"),
    ("castform", "AXPJ"): L("实机命中 1/1，闪光 PID D2DDE154（等待 5329 帧）", "Live hits 1/1, shiny PID D2DDE154 (waited 5329 frames)"),
    ("electrode_h1", "BPEJ"): L("实机命中 1/1，闪光 PID 39E1CA8A（等待 2035 帧）", "Live hits 1/1, shiny PID 39E1CA8A (waited 2035 frames)"),
    ("electrode_h1", "AXVJ"): L("实机命中 1/1，闪光 PID 5012639B（等待 2063 帧）", "Live hits 1/1, shiny PID 5012639B (waited 2063 frames)"),
    ("electrode_h1", "AXPJ"): L("实机命中 1/1，闪光 PID 9E98AD13（等待 2661 帧）", "Live hits 1/1, shiny PID 9E98AD13 (waited 2661 frames)"),
    ("electrode_h2", "BPEJ"): L("实机命中 1/1，闪光 PID 39E1CA8A（等待 2127 帧）", "Live hits 1/1, shiny PID 39E1CA8A (waited 2127 frames)"),
    ("electrode_h2", "AXVJ"): L("实机命中 1/1，闪光 PID 8696B51C（等待 8391 帧）", "Live hits 1/1, shiny PID 8696B51C (waited 8391 frames)"),
    ("electrode_h2", "AXPJ"): L("实机命中 1/1，闪光 PID 704F43C1（等待 1814 帧）", "Live hits 1/1, shiny PID 704F43C1 (waited 1814 frames)"),
    ("groudon_e", "BPEJ"): L("实机命中 2/2，闪光 PID 39E1CA8A（等待 2035 帧）", "Live hits 2/2, shiny PID 39E1CA8A (waited 2035 frames)"),
    ("groudon_r", "AXVJ"): L("实机命中 2/2，闪光 PID 3F940C1E（等待 13077 帧）", "Live hits 2/2, shiny PID 3F940C1E (waited 13077 frames)"),
    ("hoenn_fossil", "BPEJ"): L("实机命中 2/2，闪光 PID 39E1CA8A（等待 1316 帧）", "Live hits 2/2, shiny PID 39E1CA8A (waited 1316 frames)"),
    ("hoenn_fossil", "AXVJ"): L("实机命中 1/1，闪光 PID 2B8B1805（等待 4838 帧）", "Live hits 1/1, shiny PID 2B8B1805 (waited 4838 frames)"),
    ("hoenn_fossil", "AXPJ"): L("实机命中 1/1，闪光 PID DC9BEF15（等待 9430 帧）", "Live hits 1/1, shiny PID DC9BEF15 (waited 9430 frames)"),
    ("johto_starter", "BPEJ"): L("实机命中 3/3，闪光 PID 39E1CA8A（等待 1283 帧）", "Live hits 3/3, shiny PID 39E1CA8A (waited 1283 frames)"),
    ("kecleon1", "BPEJ"): L("实机命中 1/1，闪光 PID 479DB4F6（等待 7125 帧）", "Live hits 1/1, shiny PID 479DB4F6 (waited 7125 frames)"),
    ("kecleon2", "BPEJ"): L("实机命中 1/1，闪光 PID 479DB4F6（等待 7098 帧）", "Live hits 1/1, shiny PID 479DB4F6 (waited 7098 frames)"),
    ("kecleon3", "BPEJ"): L("实机命中 1/1，闪光 PID 479DB4F6（等待 7093 帧）", "Live hits 1/1, shiny PID 479DB4F6 (waited 7093 frames)"),
    ("kecleon3", "AXVJ"): L("实机命中 1/1，闪光 PID A05F93D5（等待 1404 帧）", "Live hits 1/1, shiny PID A05F93D5 (waited 1404 frames)"),
    ("kecleon4", "BPEJ"): L("实机命中 1/1，闪光 PID 479DB4F6（等待 7140 帧）", "Live hits 1/1, shiny PID 479DB4F6 (waited 7140 frames)"),
    ("kecleon5", "BPEJ"): L("实机命中 1/1，闪光 PID 479DB4F6（等待 7149 帧）", "Live hits 1/1, shiny PID 479DB4F6 (waited 7149 frames)"),
    ("kecleon6", "BPEJ"): L("实机命中 1/1，闪光 PID 479DB4F6（等待 7234 帧）", "Live hits 1/1, shiny PID 479DB4F6 (waited 7234 frames)"),
    ("kecleon7", "BPEJ"): L("实机命中 1/1，闪光 PID 479DB4F6（等待 7115 帧）", "Live hits 1/1, shiny PID 479DB4F6 (waited 7115 frames)"),
    ("kecleon_bridge", "BPEJ"): L("实机命中 1/1，闪光 PID 479DB4F6（等待 4621 帧）", "Live hits 1/1, shiny PID 479DB4F6 (waited 4621 frames)"),
    ("kecleon_bridge", "AXPJ"): L("实机命中 1/1，闪光 PID 7586460E（等待 6211 帧）", "Live hits 1/1, shiny PID 7586460E (waited 6211 frames)"),
    ("kyogre_e", "BPEJ"): L("实机命中 3/3，闪光 PID 39E1CA8A（等待 2027 帧）", "Live hits 3/3, shiny PID 39E1CA8A (waited 2027 frames)"),
    ("kyogre_s", "AXPJ"): L("实机命中 1/1，闪光 PID 746F47E4（等待 1420 帧）", "Live hits 1/1, shiny PID 746F47E4 (waited 1420 frames)"),
    ("rayquaza", "BPEJ"): L("实机命中 1/1，闪光 PID 39E1CA8A（等待 2344 帧）", "Live hits 1/1, shiny PID 39E1CA8A (waited 2344 frames)"),
    ("rayquaza", "AXVJ"): L("实机命中 1/1，闪光 PID 2C6A1FE6（等待 23788 帧）", "Live hits 1/1, shiny PID 2C6A1FE6 (waited 23788 frames)"),
    ("rayquaza", "AXPJ"): L("实机命中 1/1，闪光 PID 715742DE（等待 9789 帧）", "Live hits 1/1, shiny PID 715742DE (waited 9789 frames)"),
    ("regice", "BPEJ"): L("实机命中 1/1，闪光 PID 39E1CA8A（等待 2316 帧）", "Live hits 1/1, shiny PID 39E1CA8A (waited 2316 frames)"),
    ("regice", "AXVJ"): L("实机命中 1/1，闪光 PID 775644DB（等待 7027 帧）", "Live hits 1/1, shiny PID 775644DB (waited 7027 frames)"),
    ("regice", "AXPJ"): L("实机命中 1/1，闪光 PID F18CC206（等待 4267 帧）", "Live hits 1/1, shiny PID F18CC206 (waited 4267 frames)"),
    ("regirock", "BPEJ"): L("实机命中 2/2，闪光 PID 39E1CA8A（等待 2150 帧）", "Live hits 2/2, shiny PID 39E1CA8A (waited 2150 frames)"),
    ("regirock", "AXVJ"): L("实机命中 1/1，闪光 PID ADBC9E37（等待 5987 帧）", "Live hits 1/1, shiny PID ADBC9E37 (waited 5987 frames)"),
    ("regirock", "AXPJ"): L("实机命中 1/1，闪光 PID E528D6A6（等待 6772 帧）", "Live hits 1/1, shiny PID E528D6A6 (waited 6772 frames)"),
    ("registeel", "BPEJ"): L("实机命中 1/1，闪光 PID 39E1CA8A（等待 2348 帧）", "Live hits 1/1, shiny PID 39E1CA8A (waited 2348 frames)"),
    ("registeel", "AXVJ"): L("实机命中 1/1，闪光 PID 3DDD0E56（等待 4027 帧）", "Live hits 1/1, shiny PID 3DDD0E56 (waited 4027 frames)"),
    ("registeel", "AXPJ"): L("实机命中 1/1，闪光 PID 2116129B（等待 3104 帧）", "Live hits 1/1, shiny PID 2116129B (waited 3104 frames)"),
    ("voltorb1", "BPEJ"): L("实机命中 1/1，闪光 PID 39E1CA8A（等待 2078 帧）", "Live hits 1/1, shiny PID 39E1CA8A (waited 2078 frames)"),
    ("voltorb1", "AXVJ"): L("实机命中 1/1，闪光 PID 6AF85973（等待 11717 帧）", "Live hits 1/1, shiny PID 6AF85973 (waited 11717 frames)"),
    ("voltorb1", "AXPJ"): L("实机命中 1/1，闪光 PID A55F96D4（等待 12088 帧）", "Live hits 1/1, shiny PID A55F96D4 (waited 12088 frames)"),
    ("voltorb2", "BPEJ"): L("实机命中 1/1，闪光 PID 39E1CA8A（等待 2133 帧）", "Live hits 1/1, shiny PID 39E1CA8A (waited 2133 frames)"),
    ("voltorb2", "AXVJ"): L("实机命中 1/1，闪光 PID CE4BFDC5（等待 11635 帧）", "Live hits 1/1, shiny PID CE4BFDC5 (waited 11635 frames)"),
    ("voltorb2", "AXPJ"): L("实机命中 1/1，闪光 PID B68F8500（等待 6854 帧）", "Live hits 1/1, shiny PID B68F8500 (waited 6854 frames)"),
    ("voltorb3", "BPEJ"): L("实机命中 1/1，闪光 PID 39E1CA8A（等待 2071 帧）", "Live hits 1/1, shiny PID 39E1CA8A (waited 2071 frames)"),
    ("voltorb3", "AXVJ"): L("实机命中 1/1，闪光 PID 136020EB（等待 8885 帧）", "Live hits 1/1, shiny PID 136020EB (waited 8885 frames)"),
    ("voltorb3", "AXPJ"): L("实机命中 1/1，闪光 PID B67B85F0（等待 6236 帧）", "Live hits 1/1, shiny PID B67B85F0 (waited 6236 frames)"),
    ("wynaut_egg", "BPEJ"): L("实机命中 1/1，闪光 PID 479DB4F6（等待 6810 帧）", "Live hits 1/1, shiny PID 479DB4F6 (waited 6810 frames)"),
    ("wynaut_egg", "AXVJ"): L("实机命中 1/1，闪光 PID 775644DB（等待 3916 帧）", "Live hits 1/1, shiny PID 775644DB (waited 3916 frames)"),
    ("wynaut_egg", "AXPJ"): L("实机命中 1/1，闪光 PID F18CC206（等待 1152 帧）", "Live hits 1/1, shiny PID F18CC206 (waited 1152 frames)"),
    # starters: all three balls also verified with automation/starter.py (README 御三家刷闪)
    ("starter_bulbasaur", "BPRJ"): L("实机命中（御三家专用流程，闪光 PID 3AD330C8）", "Live hit (starter-specific flow, shiny PID 3AD330C8)"),
    ("starter_squirtle", "BPRJ"): L("实机命中（御三家专用流程，闪光 PID 3AD330C8）", "Live hit (starter-specific flow, shiny PID 3AD330C8)"),
    ("starter_bulbasaur", "BPGJ"): L("实机命中（御三家专用流程，闪光 PID 9D33642B）", "Live hit (starter-specific flow, shiny PID 9D33642B)"),
    ("starter_charmander", "BPGJ"): L("实机命中（御三家专用流程，闪光 PID 9D33642B）", "Live hit (starter-specific flow, shiny PID 9D33642B)"),
}


def verify_note(key, code):
    if key in ISLAND_KEYS and code in T[key]["codes"]:
        return L("按当前站位实测校准，命中后核对种类、性格值和个体值。", "Calibrated in place. Species, PID and IVs are checked against the encounter.")
    v = VERIFIED.get((key, code))
    return (L("已验证：", "Verified: ") + v) if v else L("未验证", "Not verified")


# ------------------------------------------------------------------ config / snapshot
def cfg_path(code):
    return os.path.join(ROOT, "config", f"static_{code}.json")


def load_cfg(code):
    try:
        with open(cfg_path(code), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_cfg(code, cfg):
    os.makedirs(os.path.dirname(cfg_path(code)), exist_ok=True)
    tmp = cfg_path(code) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=1)
    os.replace(tmp, cfg_path(code))


def state_file(rom, slot):
    # where VBA-RR really writes savestates (vba.ini saveDir), see target_status
    from automation.target_status import state_dir
    return os.path.join(state_dir(), os.path.splitext(os.path.basename(rom))[0] + f"{slot}.sgm")


def snapshot(rom, code):
    try:
        cfg = load_cfg(code)
        if cfg.get("rom") != os.path.basename(rom):
            return {"error": L("定点数据属于另一个游戏文件，请刷新", "The static data belongs to another game file; please refresh")}
        out = {"code": code, "ready_id": cfg.get("ready_id"), "target": cfg.get("target")}
        for key, slot in (("ready", SLOT_READY), ("check", SLOT_CHECK)):
            if not os.path.isfile(state_file(rom, slot)):
                return {"error": L("就绪存档缺失，请刷新", "Ready save missing; please refresh")}
            with open(state_file(rom, slot), "rb") as f:
                out[key] = hashlib.sha256(f.read()).hexdigest()
        with open(os.path.splitext(rom)[0] + ".sav", "rb") as f:
            out["save"] = hashlib.sha256(f.read()).hexdigest()
        out["calibration"] = hashlib.sha256(json.dumps(cfg.get("calibration"), sort_keys=True).encode()).hexdigest()
        return out
    except (OSError, ValueError):
        return {"error": L("无法读取就绪数据，请刷新", "Cannot read the ready data; please refresh")}


def unavailable_reason(expected, current):
    if not expected or expected.get("error"):
        return L("目标未验证，请刷新", "Target not verified; please refresh")
    if current.get("error"):
        return current["error"]
    for key, reason in [("code", L("游戏已切换", "Game switched")), ("ready_id", L("位置已刷新", "Position refreshed")), ("target", L("目标已改变", "Target changed")),
                        ("ready", L("就绪存档已改变", "Ready save changed")), ("check", L("检查点已改变", "Checkpoint changed")), ("save", L("导入存档已改变", "Imported save changed")),
                        ("calibration", L("校准数据已改变", "Calibration data changed"))]:
        if expected.get(key) != current.get(key):
            return reason + L("，请刷新", "; please refresh")
    return ""


class Log:
    def __init__(self, code):
        os.makedirs(os.path.join(ROOT, "logs"), exist_ok=True)
        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        self.path = os.path.join(ROOT, "logs", f"static_{code}_{stamp}.jsonl")

    def write(self, kind, **data):
        data = {"t": datetime.datetime.now().isoformat(timespec="seconds"), "kind": kind, **data}
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(json.dumps(data, ensure_ascii=False) + "\n")


def say(msg):
    print(msg, flush=True)


def iter_targets(schedule, check_seed, offset, min_wait, max_wait, crit, tid, sid, species, ratio, progress=None):
    """(wait, press_seed, Pred) for press frames in [min_wait, max_wait]; schedule =
    recorded seed per frame after the checkpoint, or None (exactly +1 per frame)."""
    press = advance(check_seed, min_wait)
    for w in range(min_wait, max_wait + 1):
        if schedule is not None:
            if w >= len(schedule):
                return
            press = schedule[w]
        pid, ivs = method1(advance(press, offset))
        p = Pred(pid, ivs, tid, sid, species, ratio)
        if criteria_match(crit, p):
            yield w, press, p
        if schedule is None:
            press = next_state(press)
        if progress and w and w % 50000 == 0:
            progress(w, max_wait)


def retry_frame(check, sched, wait, attempted, seen, press, offset, mon):
    """Find a nearby press that compensates for the *total* observed drift.

    An idle frame need not consume one RNG call. Measure against the scheduled
    seed of this attempt, then look up the adjusted seed on the original trace.
    Require both the PID and the six IVs to corroborate the offset.
    """
    def seed_at(frame):
        return advance(check, frame) if sched is None else sched[frame]

    delta = distance(seed_at(attempted), press)
    if delta >= 1 << 31:
        delta -= 1 << 32
    if abs(delta) > 8:
        return None
    actual = (mon["pid"], mon["ivs"])
    matches = [d for d in range(-8, 9) if offset+d >= 0
               and method1(advance(press, offset+d)) == actual]
    if len(matches) != 1:
        return None
    drift = delta + matches[0]
    if not 0 < abs(drift) <= 12:
        return None
    adjusted = advance(seed_at(wait), -drift)
    end = wait+13 if sched is None else min(len(sched), wait+13)
    options = [n for n in range(max(0, wait-12), end)
               if n not in seen and seed_at(n) == adjusted]
    if options:
        return min(options, key=lambda n: abs(n-wait)), drift, delta
    return None


class StaticRunner:
    def __init__(self, rom_path, ctrl):
        from rng.rom_data import RomData
        self.rom_path = rom_path
        self.rom = RomData(rom_path)
        self.code = self.rom.code
        if self.code not in CODES:
            raise RuntimeError(L("定点刷闪目前只支持日版的红宝石、蓝宝石、绿宝石、火红、叶绿。", "Static shiny hunting currently supports only the JP Ruby, Sapphire, Emerald, FireRed and LeafGreen."))
        self.ram = RAMS[self.code]
        self.c = ctrl
        self.cfg = load_cfg(self.code)
        self.log = Log(self.code)
        self.c.call("SETRNG", "%08X" % self.ram["rng"])

    # ------------------------------------------------------------ reading
    def u32(self, addr):
        return int.from_bytes(self.c.read(addr, 4), "little")

    def sb(self, n):
        fixed = self.ram.get(f"sb{n}")
        return fixed if fixed else self.u32(self.ram[f"sb{n}_ptr"])

    def current_map(self):
        """SaveBlock1.location follows map connections, even after saving and resetting."""
        return tuple(self.c.read(self.sb(1) + 4, 2))

    def trainer(self):
        return struct.unpack("<HH", self.c.read(self.sb(2) + 0x0A, 4))

    def flag(self, n):
        return (self.c.read(self.sb(1) + self.ram["flags"] + (n >> 3), 1)[0] >> (n & 7)) & 1

    def var(self, v):
        return struct.unpack("<H", self.c.read(self.sb(1) + self.ram["vars"] + 2 * (v - 0x4000), 2))[0]

    def objects(self):
        raw = self.c.read(self.ram["objects"], 16 * 0x24)
        out = []
        for i in range(16):
            b = raw[0x24 * i:0x24 * (i + 1)]
            if not b[0] & 1:
                continue
            x, y = struct.unpack_from("<hh", b, 0x10)
            out.append({"gfx": b[5], "local": b[8], "map": (b[0x0A], b[0x09]), "x": x - 7, "y": y - 7,
                        "facing": b[0x18] & 0x0F})
        return out

    def party_count(self):
        return sum(1 for i in range(6) if self.c.read(self.ram["party"] + 100 * i, 8) != bytes(8))

    def castform_scene(self, player):
        """The unclaimed Emerald gift can be reached from the post-battle cutscene."""
        return (
            self.code == "BPEJ" and player["map"] == (32, 1)
            and abs(player["x"] - 4) + abs(player["y"] - 6) <= 2
            and (self.flag(0x520) or self.var(0x40B3) == 1) and not self.flag(0x97)
        )

    def check_castform_scene(self):
        """Capture the post-battle dialogue without sending a menu-close key."""
        import time
        from automation.tid_sid import GAMES as TG

        game = TG[self.code]
        deadline = time.monotonic() + 8
        while self.u32(game["cb2"]) != game["cb2_overworld"]:
            if time.monotonic() >= deadline:
                raise RuntimeError(L("请打赢女干部，等画面回到研究所后再点「读取当前位置」。",
                                     "Finish the battle and click Read current position when the lab reappears."))
            time.sleep(0.1)
        if self.c.read(self.sb(1) + 4, 2) != bytes((32, 1)):
            raise RuntimeError(L("请在119号道路天气研究所二楼使用。", "Go to the Weather Institute, 2F."))
        if self.flag(0x97):
            raise RuntimeError(L("这个存档已经领取过飘浮泡泡。", "Castform has already been received."))
        if not self.flag(0x520) and self.var(0x40B3) != 1:
            raise RuntimeError(L("请先打赢海洋队女干部，回到研究所画面后再点「读取当前位置」。",
                                 "Defeat the Team Aqua admin first, then click Read current position back in the lab."))
        if self.party_count() >= 6:
            raise RuntimeError(L("队伍已满。请使用战前留有空位的存档。", "Use a pre-battle save with a free party slot."))
        say(L("[等待] 已接管，正在推进对白和校准。请松开按键。", "[Waiting] Advancing dialogue and calibrating. Release the controls."))
        return False

    # ------------------------------------------------------------ recognition
    def island_position(self, me, objs):
        group, n = me["map"]
        x,y,face = me["x"],me["y"],me["facing"]
        dx,dy = DIRS.get(face,(0,0))
        if n == 10:
            emerald = self.code in E
            key = ("latios" if self.var(0x40D5) == 0 else "latias") if emerald else ("latias" if self.code.startswith("AXV") else "latios")
            if not self.flag(0x8B3 if emerald else 0x853):
                raise RuntimeError(L("这份存档未开启南方孤岛船票事件。", "The Southern Island ticket event is not active in this save."))
            if (any(self.flag(f) for f in (2,0x1C8,0x1C9)) if emerald else self.flag(0xCE)):
                raise RuntimeError(L("南方孤岛的对战已触发，请使用对战前的存档。", "This encounter was already triggered. Use a pre-battle save."))
            if (x,y,face)!=(13,12,2):
                raise RuntimeError(T[key]["how"])
            return T[key],me
        key = {75:"hooh_e",87:"lugia_e",58:"deoxys_e"}[n]
        flags = {75:(0x92,0x1DC),87:(0x91,0x1DD),58:(0x1AD,0x1AC)}[n]
        if any(self.flag(f) for f in flags):
            raise RuntimeError(L("这场对战已结束，请使用对战前的存档。", "This battle is over. Use a pre-battle save."))
        obj = next((o for o in objs if o["local"]==1 and o["map"]==me["map"]),None)
        if n == 75:
            if (x,y,face)!=(12,11,2) or self.var(0x4001):
                raise RuntimeError(T[key]["how"])
        elif not obj or face not in DIRS or (x+dx,y+dy)!=(obj["x"],obj["y"]):
            raise RuntimeError(T[key]["how"])
        elif n == 58:
            level = self.var(0x4035)
            if level == 0 and (x,y,face)==(15,13,2) and (obj["x"],obj["y"])==(15,12):
                me["solve_triangle"] = True
            elif level != 10 or (obj["x"],obj["y"])!=(15,10) or self.var(0x4034)>3:
                raise RuntimeError(T[key]["note"])
        return T[key],me

    def solve_triangle(self):
        # Stand tiles and facing for each move. Check progress before the next press.
        route = ((11,13,1),(15,9,2),(19,13,1),(13,11,3),(17,11,4),
                 (15,13,1),(12,14,3),(18,14,4),(15,14,1),(15,11,2))
        def player():
            p = next((o for o in self.objects() if o["local"]==255),None)
            if not p or p["map"]!=(26,58):
                raise RuntimeError(T["deoxys_e"]["how"])
            return p["x"],p["y"],p["facing"]
        for level,(tx,ty,facing) in enumerate(route,1):
            self.c.inputs("A:1,_:85")
            if self.var(0x4035)!=level:
                raise RuntimeError(T["deoxys_e"]["note"])
            x,y,d = player()
            moves = []
            for diff,direction in ((tx-x,4 if tx>x else 3),(ty-y,1 if ty>y else 2)):
                if not diff:
                    continue
                button=DIR_KEY[direction]
                if direction!=d:
                    moves.append(button+":1,_:12")
                moves.append(f"{button}:{16*abs(diff)},_:15")
                d=direction
            if d!=facing:
                moves.append(DIR_KEY[facing]+":1,_:15")
            self.c.inputs(",".join(moves))
            if player()!=(tx,ty,facing):
                raise RuntimeError(L("三角形路线偏离，请下车，步行到初始三角形正下方一格，面朝上重新读取。", "The route changed. Dismount and read again from the starting position."))
            say(L(f"[解谜] 已完成 {level}/10", f"[Puzzle] Completed {level}/10"))
        if self.identify()[0]["key"]!="deoxys_e":
            raise RuntimeError(T["deoxys_e"]["how"])



    def identify(self, turn_toward_castform=False):
        """(target dict, details) for the live state, or raise with advice."""
        from automation.tid_sid import GAMES as TG
        g0 = TG.get(self.code)
        if g0 and self.u32(g0["cb2"]) != g0["cb2_overworld"]:
            raise RuntimeError(L("现在不在大地图上（打开了背包、菜单，或者对话还没结束）。\n"
                               "请先按 B 退回到大地图（选宝可梦的画面选「いいえ」再按 B），"
                               "然后站在目标旁边、面朝它，不要按 A，再点「读取当前位置」。程序会自己按 A 打开。", "You are not on the map right now (bag or menu open, or a conversation not finished).\nPress B back to the map first (on a Pokémon choice screen choose “いいえ” (No) and press B), then stand next to the target facing it, do not press A, and click “Read current position”. The program presses A itself."))
        objs = self.objects()
        me = next((o for o in objs if o["local"] == 0xFF), None)
        if not me:
            raise RuntimeError(L("读不到主角位置：请在大地图上（不要打开菜单）再点读取。", "Cannot read the player position: click Read again while on the map (no menu open)."))
        # The player's object keeps the map it was spawned on: after walking
        # across a map connection (Littleroot -> Route 101) its map bytes are
        # stale while x/y are already in the new map's frame. The current
        # map is SaveBlock1.location (WarpData at +4: s8 group, s8 num),
        # updated on every warp and connection transition.
        g, n = self.current_map()
        # Location first, then the maps the loaded objects were spawned on:
        # seen once (Emerald, Littleroot -> Route 101 during the Birch scene)
        # location still said Littleroot while x/y and the bag already
        # belonged to Route 101. A target only matches on its own map, tile
        # and object, so trying more maps cannot pick a wrong target.
        maps = list(dict.fromkeys([(g, n), tuple(me["map"])] +
                                  [tuple(o["map"]) for o in objs if o["local"] != 0xFF]))
        me["map"] = (g, n)
        if turn_toward_castform and self.castform_scene(me):
            return T["castform"], me
        dx, dy = DIRS.get(me["facing"], (0, 0))
        found = None
        if g==26 and ((n==10 and self.code in RSE_CODES) or (n in (58,75,87) and self.code in E)):
            return self.island_position(me, objs)
        # Mew can be invisible and changes tiles. Never apply the counter rule here.
        if self.code in E and (g, n) == T["mew"]["obj"][:2]:
            if self.flag(0x1CA):
                raise RuntimeError(L("这份存档已捕获梦幻。请换用捕获前的存档。", "Mew was already caught. Load a save from before the encounter."))
            if self.flag(0x1C7):
                raise RuntimeError(L("这份存档已击败梦幻。请换用对战前的存档。", "Mew was defeated. Load a save from before the battle."))
            mew = next((o for o in objs if o["local"] == 1 and o["gfx"] == 0xE5 and tuple(o["map"]) == (g, n)), None)
            if not mew or self.flag(0x2CE):
                raise RuntimeError(L("草丛里没找到梦幻。请离开草丛区域后再进入，等梦幻藏好。", "Mew is missing. Leave the area and re-enter, then wait for Mew to hide."))
            if not self.var(0x4001):
                raise RuntimeError(L("等梦幻藏进草丛后再追上它。", "Wait for Mew to hide before chasing it."))
            if me["facing"] not in DIRS or (me["x"] + dx, me["y"] + dy) != (mew["x"], mew["y"]):
                raise RuntimeError(L("梦幻不在正前方一格。跟着晃动的草丛追到它，贴近并面朝它，再点「读取当前位置」。",
                                     "Mew is not directly ahead. Follow the rustling grass, face Mew one tile away and read again."))
            return T["mew"], me
        for reach in (1, 2):                    # 2: talking across a counter
            tx, ty = me["x"] + dx * reach, me["y"] + dy * reach
            o = next((o for o in objs if o["local"] != 0xFF and (o["x"], o["y"]) == (tx, ty)), None)
            if o:
                for mg, mn in dict.fromkeys([(g, n), tuple(o["map"])]):
                    found = next((t for t in targets_for(self.code)
                                  if t["key"] not in ISLAND_KEYS and (mg, mn, o["local"]) in objs_of(t, self.code)), None)
                    if found:
                        g, n = me["map"] = (mg, mn)
                        break
                if found:
                    break
        if not found:
            for mg, mn in maps:
                found = next((t for t in targets_for(self.code) if t["key"] not in ISLAND_KEYS and coord_of(t, self.code)
                              and tuple(coord_of(t, self.code)[:2]) == (mg, mn)
                              and (me["x"] + dx, me["y"] + dy) == tuple(coord_of(t, self.code)[2:])), None)
                if found:
                    g, n = me["map"] = (mg, mn)
                    break
        if not found and turn_toward_castform and self.code in RSE_CODES:
            scientist = next((o for o in objs
                              if tuple(o["map"]) == (g, n)
                              and (g, n, o["local"]) in objs_of(T["castform"], self.code)), None)
            if scientist:
                offset = (scientist["x"] - me["x"], scientist["y"] - me["y"])
                direction = next((key for key, delta in DIRS.items() if delta == offset), None)
                if direction and direction != me["facing"]:
                    self.c.inputs(f"{DIR_KEY[direction]}:1,_:30")
                    try:
                        target, player = self.identify()
                        if target["key"] == "castform" and (player["x"], player["y"]) == (me["x"], me["y"]):
                            self.c.call("SAVE", SLOT_READY)
                            return target, player
                    except RuntimeError:
                        pass
                    self.c.call("LOAD", SLOT_READY)
        if not found:
            here = [t for t in targets_for(self.code)
                    if any(tuple(pl[:2]) in maps for pl in objs_of(t, self.code) + [coord_of(t, self.code) or (-1, -1)])]
            name = self.rom.map_name(g, n)
            if here:
                raise RuntimeError(L(f"在 {name}（面朝{DIR_ZH.get(me['facing'], '?')}）没有对准定点目标。"
                                   "这张地图上的目标：\n", f"At {name} (facing {DIR_ZH.get(me['facing'], '?')}) you are not lined up with a static target. Targets on this map:\n") + "\n".join(L(f"· {t['name']}：{t['how']}", f"· {t['name']}: {t['how']}") for t in here))
            raise RuntimeError(L(f"当前位置 {name} 没有支持的定点宝可梦。"
                               "请走到目标前面（见「全部定点目标与刷法」）。", f"{name} has no supported static Pokémon here. Walk up to the target (see “All static targets and how to hunt them”)."))
        problems = [why for flag, want, why in found.get("need", []) if self.flag(flag) != want]
        if found["kind"] == "roamer" and struct.unpack("<H", self.c.read(self.sb(1) + ROAMER_OFF + 8, 2))[0]:
            problems.append(L("游走兽已经生成过（蓝宝石已经交给 Celio），不能再刷", "The roamer has already been generated (the Sapphire was already given to Celio); it cannot be hunted again"))
        if found["key"] == "fossil":
            if self.var(0x406A) != 2:
                problems.append(L("研究员还没把化石复活好（交出化石后出门走一圈再回来）", "The researcher has not finished reviving the fossil (hand it over, take a walk outside and come back)"))
        if problems:
            raise RuntimeError(L(f"识别到：{found['name']}，但现在不能刷：", f"Recognised: {found['name']}, but it cannot be hunted now: ") + L("；", "; ").join(problems))
        return found, me

    def species_of(self, t, prize_index=None):
        if t["key"] == "fossil":
            return FOSSILS.get(self.var(0x4069)), 5
        if t["key"] == "prize":
            if prize_index is None:
                raise RuntimeError(L("请先在界面选择要兑换的宝可梦。", "Pick the prize Pokémon in the window first."))
            return PRIZES[self.code][prize_index]
        if t["key"] == "hoenn_starter":
            return HOENN_STARTERS[STARTER_DEFAULT if prize_index is None else prize_index]
        return t["species"], t["level"]

    def hold(self, key):
        """Frames the key is held: a step onto a coord trigger needs a held
        direction in Ruby / Sapphire / Emerald (one frame only turns the
        player there); FireRed / LeafGreen keep the verified one frame."""
        return 1 if key == "A" or self.code in FRLG_CODES else 16

    def press_key(self, t, me):
        """Key of the press that starts the event: A, or for a coord trigger
        the direction the player faces (a step onto the trigger tile)."""
        if t.get("press"):
            return t["press"]
        return DIR_KEY.get(me["facing"], "UP") if coord_of(t, self.code) and not objs_of(t, self.code) else "A"

    # ------------------------------------------------------------ checkpoint
    def _watch(self, t):
        if t["kind"] == "battle":
            return self.ram["enemy"]
        if t["kind"] == "roamer":
            return self.sb(1) + (EMERALD_ROAMER_OFFSET if t["key"] in TV_ROAMERS else ROAMER_OFF)
        return self.ram["party"] + 100 * self.party_count()

    def tv_position(self, target):
        from automation.tid_sid import GAMES
        if self.code not in target["codes"]:
            raise RuntimeError(target["how"])
        location = tuple(self.c.read(self.sb(1) + 4, 2))
        if location not in ((1, 0), (1, 2)):
            raise RuntimeError(target["how"])
        if self.c.read(self._watch(target) + 0x13, 1)[0]:
            raise RuntimeError(L("这份存档已生成游走宝可梦。请读回确认颜色之前的存档。",
                                 "The roamer has already been generated. Load a save from before confirming the color."))
        tasks = self.c.read(GAMES[self.code]["tasks"], 16 * 40)
        # Match the running menu handler and MULTI_TV_LATI in task.data[7].
        menu_open = any(tasks[i + 4] and struct.unpack_from("<I", tasks, i)[0] == TV_MENU_HANDLER[self.code]
                        and struct.unpack_from("<H", tasks, i + 22)[0] == 108 for i in range(0, len(tasks), 40))
        player = next((o for o in self.objects() if o["local"] == 0xFF), None)
        if not menu_open or not player:
            raise RuntimeError(target["how"])
        player["map"] = location
        return target, player

    def sudowoodo_position(self):
        from automation.tid_sid import GAMES
        target = T["sudowoodo"]
        group, number, local_id = objs_of(target, self.code)[0]
        objects = self.objects()
        player = next((obj for obj in objects if obj["local"] == 0xFF), None)
        tree = next((obj for obj in objects if obj["local"] == local_id
                     and obj["map"] == (group, number)), None)
        game = GAMES[self.code]
        if player and tree and self.c.read(self.sb(1) + 4, 2) == bytes((group, number)):
            dx, dy = DIRS.get(player["facing"], (0, 0))
            adjacent = (player["x"] + dx, player["y"] + dy) == (tree["x"], tree["y"])
            if adjacent and self.u32(game["cb2"]) != game["cb2_overworld"]:
                player["map"] = (group, number)
                return target, player
        raise RuntimeError(target["how"])

    def sudowoodo_checkpoint(self, target, watch):
        from automation.tid_sid import GAMES
        game = GAMES[self.code]
        before = self.c.read(watch, 8)
        # Use the item once. The watering animation ends at an A-to-dismiss
        # dialogue. Calibrate the dialogue press, not the bag transition.
        self.c.chain("INPUTS A:1", "IDLE 600")
        if self.u32(game["cb2"]) != game["cb2_overworld"] or self.c.read(watch, 8) != before:
            raise RuntimeError(target["how"])
        # The message can span multiple pages, depending on language.
        return 1 + self.find_checkpoint(target, ready_loaded=True, max_steps=5)

    def find_checkpoint(self, t, menu=None, ready_loaded=False, max_steps=MAX_STEPS):
        """Press A (+500 idle frames) from the ready state until a press makes
        the game create the Pokemon; keep the state before that press."""
        key = self.cfg.get("press_key") or t.get("press", "A")
        watch = self._watch(t)
        if t["kind"] in ("gift", "egg") and self.party_count() >= 6:
            raise RuntimeError(L("队伍已满（6 只），请空出一个位置再刷。", "The party is full (6 Pokémon); free a slot and try again."))
        before = self.c.read(watch, 8)
        if not ready_loaded:
            self.c.call("LOAD", SLOT_READY)
        self.c.call("MSAVE", "step")
        for i in range(max_steps):
            pre = []
            if menu and i == menu[0]:
                pre = [f"INPUTS {menu[1]}"]
                self.c.chain("MLOAD step", *pre, "MSAVE step")
            self.c.chain("MLOAD step", f"MSAVE st{i}")
            try:
                r = self.c.chain("MLOAD step", f"INPUTS {key}:{self.hold(key)}", f"WATCH {watch:08X} 8 {STEP_IDLE}")
                if r[-1]["data"] != before.hex().upper():
                    j = i
                    if self.code in RSE_CODES:
                        # Long automatic scenes (Groudon / Kyogre awakening):
                        # if the Pokemon is also created without this press,
                        # an earlier press decided it - step back to it.
                        while j > 0 and self._auto_generates(f"st{j}", watch, before):
                            j -= 1
                    self.c.chain(f"MLOAD st{j}", f"SAVE {SLOT_CHECK}", f"LOAD {SLOT_CHECK}")
                    say(L(f"[检查点] 在第 {j + 1} 次按键时决定生成", f"[Checkpoint] Generation is decided at press {j + 1}") + ("" if j == i else L(f"（之后是自动动画，第 {i + 1} 次按键无关）", f" (an automatic animation follows; press {i + 1} does not matter)")) +
                        L(f"；检查点 = 这次按键之前（槽 {SLOT_CHECK}）", f"; checkpoint = before this press (slot {SLOT_CHECK})"))
                    return j
            except BridgeError:
                pass                        # no generation within STEP_IDLE frames: the next text
            self.c.chain("MLOAD step", f"INPUTS {key}:{self.hold(key)}", f"IDLE {STEP_IDLE}",
                         "MSAVE step")
            key = "A"
        if ready_loaded:
            raise RuntimeError(t["how"])
        raise RuntimeError(L(f"按了 {MAX_STEPS} 次 A 也没有生成宝可梦：请确认站位、朝向和剧情前提。", f"No Pokémon was generated after pressing A {MAX_STEPS} times: check the position, facing and story prerequisites."))

    def _auto_generates(self, state, watch, before, frames=4000):
        """True if, from memory state `state`, the Pokemon appears with no key press."""
        try:
            r = self.c.chain(f"MLOAD {state}", f"WATCH {watch:08X} 8 {frames}", timeout=120)
            return r[-1]["data"] != before.hex().upper()
        except BridgeError:
            return False

    def island_schedule(self, frames):
        # Mew follows the player's steps. Check idle RNG advances on this exact
        # state before predicting; a prior capture can have the same seed.
        check = int(self.c.chain(f"LOAD {SLOT_CHECK}", "SEED")[1]["seed"], 16)
        cache = os.path.join(ROOT, "work", f"static_{self.code}_{check:08X}.bin")
        sample = min(3001, frames)
        seeds = self._trace(sample, cache)
        if len(seeds) != sample + 1 or seeds[0] != check:
            raise RuntimeError(L("活动岛校准记录不完整，请重新读取当前位置。", "Incomplete island calibration. Read the current position again."))
        if all(next_state(a) == b for a, b in zip(seeds, seeds[1:])):
            return check, None
        say(L("[校准] 乱数推进不均匀，正在记录本次实际帧序列。", "[Calibration] Uneven RNG advances. Recording the actual frame sequence."))
        return check, seeds if sample == frames else self._trace(frames, cache)

    def schedule(self, frames, overworld):
        """Recorded seeds per frame after the checkpoint (cached), or None if
        it advances exactly once per frame. In the overworld (checkpoint =
        the ready state) NPCs use extra random numbers now and then, so the
        whole range is always recorded; inside a locked script (text box)
        +1 per frame is checked on 3000 frames."""
        check = int(self.c.chain(f"LOAD {SLOT_CHECK}", "SEED")[1]["seed"], 16)
        cache = os.path.join(ROOT, "work", f"static_{self.code}_{check:08X}.bin")
        seeds = []
        # A reset may produce the same seed on a different map or menu.
        # Offline filtering reuses this trace, but each live capture must measure its own.
        if not overworld:
            seeds = self._trace(3000, cache)
            if seeds[0] != check:
                raise RuntimeError(L("检查点的起始种子已变化，请重新读取当前位置。", "Checkpoint seed changed. Read the position again."))
            if all(next_state(a) == b for a, b in zip(seeds, seeds[1:])):
                return check, None
        if len(seeds) < frames + 1:
            say(L(f"[搜索] 录制检查点之后 {frames} 帧的真实种子序列（大地图上 NPC 偶尔多用随机数；只需一次，会缓存）…", f"[Search] Recording the real seed sequence for {frames} frames after the checkpoint (NPCs on the map sometimes use extra random numbers; only once, cached)…"))
            seeds = self._trace(frames, cache)
        if seeds[0] != check:
            raise RuntimeError(L("帧记录与检查点不一致，请重新读取当前位置。", "Frame trace differs from the checkpoint. Read the position again."))
        return check, seeds

    def _trace(self, frames, cache):
        from emulator.controller import IPC
        tmp = os.path.join(IPC, "static_trace.bin")
        self.c.chain(f"LOAD {SLOT_CHECK}", f"TRACEFILE {frames} {tmp}", "MSAVE trace005", timeout=120 + frames / 40, fast=frames > 3000)
        with open(tmp, "rb") as f:
            raw = f.read()
        if len(raw) != 4*(frames+1):
            raise RuntimeError(L("定点帧记录不完整，请重新读取当前位置。", "Incomplete frame trace. Read the position again."))
        with open(cache+".tmp", "wb") as f:
            f.write(raw)
        os.replace(cache+".tmp", cache)
        return list(struct.unpack("<%dI" % (frames+1), raw))

    def trial(self, t, wait, watch, anchor=None):
        key = (self.cfg.get("press_key") or t.get("press", "A")) if self.cfg.get("check_step", 0) == 0 else "A"
        # Keep one state just before the final press. Its lifetime is one execute()
        # call and it works even with disk checkpoints disabled or unavailable.
        if anchor:
            remaining = wait - anchor["frame"]
            if not 0 <= remaining <= 64:
                raise RuntimeError(L("校正帧超出范围，请重新读取。", "Retry frame outside the checkpoint window. Read again."))
            cmds = ["MLOAD static_tail", f"IDLE {remaining}"]
            duration = remaining
        elif anchor is not None and wait >= 1000:
            cmds = [f"LOAD {SLOT_CHECK}", f"IDLE {wait-32}", "SEED", "MSAVE static_tail", "IDLE 32"]
            duration = wait
        else:
            cmds = [f"LOAD {SLOT_CHECK}"] + ([f"IDLE {wait}"] if wait else [])
            duration = wait
        cmds.extend(["SEED", f"INPUTS {key}:{self.hold(key)}", f"WATCH {watch:08X} 100 3000 10"])
        r = self.c.chain(*cmds, timeout=120 + duration / 40, fast=duration > 3000)
        if anchor:
            if r[0]["seed"] != anchor["seed"]:
                raise RuntimeError(L("校正用的即时存档已变化，请重新读取。", "Retry checkpoint changed. Read the position again."))
        elif anchor is not None and wait >= 1000:
            anchor.update(frame=wait-32, seed=r[2]["seed"])
        raw = bytes.fromhex(r[-1]["data"])
        if t["kind"] == "roamer":
            ivw, pid, species = struct.unpack_from("<IIH", raw, 0)
            m = {"pid": pid, "species": species, "level": raw[0x0C], "raw": raw[:20].hex(),
                 "ivs": {k: (ivw >> (5 * i)) & 31 for i, k in enumerate(("hp", "atk", "def", "spe", "spa", "spd"))}}
        else:
            m = decode(raw)
        return int(r[-3]["seed"], 16), m, int(r[-1]["frames"])

    def calibrate(self, t, species, tid, sid, watch, schedule):
        say(L(f"[校准] 从检查点做 {len(CAL_WAITS)} 次真实按键，测量按键到生成的随机数推进次数…", f"[Calibration] Making {len(CAL_WAITS)} real presses from the checkpoint to measure the RNG advances from button press to generation…"))
        rows = []
        for w in CAL_WAITS:
            try:
                press, m, fr = self.trial(t, w, watch)
            except BridgeError:
                raise RuntimeError(L("校准时按键后没有生成宝可梦，停止。", "No Pokémon was generated after the press during calibration; stopping."))
            if t["kind"] == "roamer" and m and species is None and m["species"] in ROAMER_SPECIES:
                species = m["species"]
                self.roamer_species = species
            elif t["kind"] != "roamer" and m and species is None and 1 <= m["species"] <= 411:
                species = m["species"]                  # decided by the game (fossil, ball)
                self.roamer_species = species
            if not m or m["species"] != species:
                raise RuntimeError(L(f"生成的宝可梦种类不对（{m and self.rom.name(m['species'])}），停止。", f"The generated species is wrong ({m and self.rom.name(m['species'])}); stopping."))
            if schedule is not None and press != schedule[w]:
                raise RuntimeError(L("实际按键帧的种子与录制的序列不一致，停止。", "The seed at the real press frame differs from the recorded sequence; stopping."))
            offs = [o for o in range(0, 2000) if method1(advance(press, o)) == (m["pid"], m["ivs"])]
            rows.append({"wait": w, "press_seed": f"{press:08X}", "pid": f"{m['pid']:08X}",
                         "ivs": fmt_ivs(m["ivs"]), "offsets": offs[:4], "frames_to_data": fr})
            say(L(f"  等待 {w:3d} 帧  PID={m['pid']:08X} IV={fmt_ivs(m['ivs'])}  偏移候选 {offs[:4]}", f"  wait {w:3d} frames  PID={m['pid']:08X} IV={fmt_ivs(m['ivs'])}  offset candidates {offs[:4]}"))
        common = set(rows[0]["offsets"])
        for r_ in rows[1:]:
            common &= set(r_["offsets"])
        if not common:
            self.log.write("calibration_failed", rows=rows)
            raise RuntimeError(L("几次实测的偏移不一致，无法可靠预测，已停止（详情见日志）。", "The measured offsets disagree, so prediction is not reliable; stopped (see the log for details)."))
        off = min(common)
        cal = {"offset": off, "trials": rows, "agreement": f"{len(rows)}/{len(rows)}",
               "date": datetime.datetime.now().isoformat(timespec="seconds")}
        say(L(f"[校准] 偏移 = {off}（{len(rows)}/{len(rows)} 次一致，Method 1）", f"[Calibration] offset = {off} ({len(rows)}/{len(rows)} agree, Method 1)"))
        return cal

    # ------------------------------------------------------------ steps
    def refresh(self, prize_index=None, max_wait=300000, expect=None):
        """expect: the target key the user picked in the window; standing
        in front of a different one (or none) is an error with directions."""
        self.c.call("LOAD", SLOT_READY)
        want = T.get(expect) if expect else None
        try:
            if expect in TV_ROAMERS:
                t, me = self.tv_position(want)
            elif expect == "sudowoodo" and self.code in T["sudowoodo"]["codes"]:
                t, me = self.sudowoodo_position()
            else:
                t, me = self.identify(turn_toward_castform=expect == "castform")
                if t["key"] == "sudowoodo":
                    raise RuntimeError(t["how"])
        except RuntimeError as e:
            if expect == "castform" and self.code == "BPEJ":
                raise RuntimeError(L("请停在打赢海洋队女干部后回到研究所的第一屏对白，不要按 A 或 B，再点「读取当前位置」。",
                                     "Stop at the first post-battle dialogue in the lab without pressing A or B, then read the current position.")) from e
            if want:
                raise RuntimeError(L(f"你选的是「{want['name']}」，但没有对准它。\n"
                                   f"去 {want['where']}：{want['how']}\n\n（{e}）", f"You chose «{want['name']}» but are not lined up with it.\nGo to {want['where']}: {want['how']}\n\n({e})"))
            raise
        if expect in ("latias","latios") and t["key"] in ("latias","latios") and expect!=t["key"]:
            raise RuntimeError(L("这份存档在南方孤岛遇到的是"+t["name"]+"，请改选它后重新读取。","Select "+t["name"]+" for this save and read again."))
        if want and family(t["key"]) != family(want["key"]):
            raise RuntimeError(L(f"你选的是“{want['name']}”，但现在站的位置对着“{t['name']}”。\n"
                               f"请走到 {want['where']}：{want['how']}\n"
                               f"或者在左边把宝可梦改成「{t['name']}」。", f"You chose «{want['name']}», but where you stand faces «{t['name']}».\nGo to {want['where']}: {want['how']}\nor change the Pokémon on the left to «{t['name']}»."))
        species, level = self.species_of(t, prize_index)
        if not species and t["key"] == "fossil":
            raise RuntimeError(L("读不到要复活的化石种类。", "Cannot read which fossil is being revived."))
        tid, sid = self.trainer()
        say(L(f"[识别] {t['name']}  ·  {self.rom.map_name(*me['map'])} 面朝{DIR_ZH.get(me['facing'])}"
            f"  ·  {self.rom.name(species) if species else '（种类按实测读出）'} Lv{level}  ·  TID/SID {tid}/{sid}", f"[Detected] {t['name']}  ·  {self.rom.map_name(*me['map'])} facing {DIR_ZH.get(me['facing'])}  ·  {self.rom.name(species) if species else '(species read from the measurement)'} Lv{level}  ·  TID/SID {tid}/{sid}"))
        menu = None
        if t["key"] == "prize":
            # A: "we exchange coins" box; A: the prize menu opens; DOWN k there.
            menu = (2, ",".join(["DOWN:1,_:12"] * prize_index) or "_:1")
        if t["key"] == "hoenn_starter":
            # A: the bag screen opens (middle ball); LEFT / RIGHT there, then A
            k = STARTER_DEFAULT if prize_index is None else prize_index
            move = "LEFT" if k < STARTER_DEFAULT else "RIGHT"
            menu = (1, ",".join([f"{move}:1,_:20"] * abs(k - STARTER_DEFAULT)) or "_:1")
        self.c.call("LOAD", SLOT_READY)
        watch = self._watch(t)
        pk = self.press_key(t, me)
        self.cfg = {"press_key": pk}
        if t["key"] in TV_ROAMERS:
            # The two-option menu clamps at either end. Normalize even if
            # the user already moved the cursor or just opened the menu.
            self.c.inputs("_:12," + t["color_key"] + ":1,_:12")
            self.c.call("SAVE", SLOT_CHECK)
            step = 0
        elif t["key"] == "sudowoodo":
            step = self.sudowoodo_checkpoint(t, watch)
        elif t["key"] in ISLAND_KEYS and t["key"] != "mew":
            if me.get("solve_triangle"):
                self.solve_triangle()
            self.c.call("SAVE", SLOT_CHECK)
            step = 0
        else:
            step = self.find_checkpoint(t, menu)
        if t["key"] in TV_ROAMERS or t["key"] in ISLAND_KEYS:
            check, sched = self.island_schedule(max_wait)
        else:
            check, sched = self.schedule(max_wait, overworld=step == 0)
        self.cfg = {"check_step": step, "press_key": pk}
        cal = self.calibrate(t, species, tid, sid, watch, sched)
        species = getattr(self, "roamer_species", species)
        self.cfg = {"ready_id": uuid.uuid4().hex, "rom": os.path.basename(self.rom_path), "target": t["key"],
                    "species": species, "level": level, "tid": tid, "sid": sid, "kind": t["kind"],
                    "watch": f"{watch:08X}", "check_seed": f"{check:08X}", "check_step": step,
                    "per_frame": "1" if sched is None else "recorded", "sched_len": len(sched) if sched else 0,
                    "prize_index": prize_index, "calibration": cal, "pos": [me["x"], me["y"]],
                    "map": list(me["map"]), "press_key": pk}
        save_cfg(self.code, self.cfg)
        self.log.write("refresh", cfg=self.cfg)
        return t

    def incremental(self, crit, maximum, progress):
        """Publish complete 20k blocks from a single checkpoint, in absolute frame order."""
        cfg = self.cfg
        end = min(maximum, cfg["sched_len"] - 1)
        yield from self.targets(crit, end, 0, progress=lambda w,m:progress(w, maximum))
        if end >= maximum:
            return
        from emulator.controller import IPC
        tmp = os.path.join(IPC, "static_trace.bin")
        cache = os.path.join(ROOT, "work", f"static_{self.code}_{cfg['check_seed']}.bin")
        series = self._sched()
        ratio = self.rom.gender_ratio(cfg["species"])
        while end < maximum:
            count = min(20000, maximum - end)
            self.c.chain("MLOAD trace005", f"TRACEFILE {count} {tmp}", "MSAVE trace005",
                         timeout=120+count/40,fast=count>3000)
            with open(tmp, "rb") as f:
                raw = f.read()
            if len(raw)!=4*(count+1) or int.from_bytes(raw[:4],"little")!=series[-1]:
                raise RuntimeError(L("帧记录不连续，请重新读取当前位置。","Frame sequence changed. Read the position again."))
            # A cancel can only discard an unfinished block. Earlier rows stay valid.
            series.extend(struct.unpack(f"<{count}I", raw[4:]))
            with open(cache+".005", "wb") as f:
                f.write(struct.pack(f"<{len(series)}I", *series))
            os.replace(cache+".005",cache)
            start=end+1
            end+=count
            cfg["sched_len"]=end+1
            save_cfg(self.code,cfg)
            yield from iter_targets(series,int(cfg["check_seed"],16),cfg["calibration"]["offset"],start,end,
                                    crit,cfg["tid"],cfg["sid"],cfg["species"],ratio)
            progress(end,maximum)


    def _sched(self):
        if self.cfg.get("per_frame") == "1":
            return None
        cache = os.path.join(ROOT, "work", f"static_{self.code}_{self.cfg['check_seed']}.bin")
        with open(cache, "rb") as f:
            raw = f.read()
        if len(raw) != 4*self.cfg["sched_len"] or not raw or int.from_bytes(raw[:4], "little") != int(self.cfg["check_seed"], 16):
            raise RuntimeError(L("定点帧记录与当前位置不符，请重新读取。", "Inconsistent frame trace. Read the position again."))
        return list(struct.unpack("<%dI" % self.cfg["sched_len"], raw))

    def targets(self, crit, max_wait, limit=0, progress=None):
        cfg = self.cfg
        sched = self._sched()
        ratio = self.rom.gender_ratio(cfg["species"])
        it = iter_targets(sched, int(cfg["check_seed"], 16), cfg["calibration"]["offset"], 0, max_wait, crit,
                          cfg["tid"], cfg["sid"], cfg["species"], ratio, progress)
        n = 0
        for row in it:
            yield row
            n += 1
            if limit and n >= limit:
                return

    def row(self, w, press, p, snap):
        return {"wait": w, "press": f"{press:08X}", "pid": f"{p.pid:08X}", "nature": nature_short(p.nature),
                "ivs": [p.ivs[k] for k in STATS], "species": self.rom.name(p.species), "species_id": p.species,
                "level": self.cfg["level"], "gender": p.gender, "shiny": p.shiny, "ready_id": self.cfg["ready_id"],
                "snapshot": snap, "static": self.cfg["target"]}

    def describe(self, pid, ivs, species, level):
        tid, sid = self.cfg["tid"], self.cfg["sid"]
        return (L(f"PID={pid:08X} {nature_name(pid % 25)} IV={fmt_ivs(ivs)} {self.rom.name(species)} Lv{level} "
                f"性别{gender_of(pid, self.rom.gender_ratio(species))}", f"PID={pid:08X} {nature_name(pid % 25)} IV={fmt_ivs(ivs)} {self.rom.name(species)} Lv{level} gender {gender_of(pid, self.rom.gender_ratio(species))}") + (L(" 闪光", " shiny") if is_shiny(pid, tid, sid) else ""))

    def execute(self, wait, release_on_shiny=True, pause_on_success=True, stop_bridge=None):
        cfg = self.cfg
        t = T[cfg["target"]]
        check = int(self.c.chain(f"LOAD {SLOT_CHECK}", "SEED")[1]["seed"], 16)
        if f"{check:08X}" != cfg["check_seed"]:
            raise RuntimeError(L("检查点存档与列表不一致，请刷新后重新选择。", "The checkpoint save differs from the list; refresh and pick again."))
        if self.trainer() != (cfg["tid"], cfg["sid"]):
            raise RuntimeError(L("检查点的训练家 ID 已变化，请重新读取当前位置。", "Trainer IDs changed. Read the position again."))
        sched = self._sched()
        if wait < 0 or (sched is not None and wait >= len(sched)):
            raise RuntimeError(L("目标帧超出记录范围，请重新读取当前位置。", "The target frame is outside the recorded range. Read the position again."))
        expect = sched[wait] if sched is not None else advance(check, wait)
        pid, ivs = method1(advance(expect, cfg["calibration"]["offset"]))
        say(L(f"[目标] {t['name']}：等待 {wait} 帧 → 按键种子 {expect:08X} → 预测 "
            f"{self.describe(pid, ivs, cfg['species'], cfg['level'])}", f"[Target] {t['name']}: wait {wait} frames → press seed {expect:08X} → predicted {self.describe(pid, ivs, cfg['species'], cfg['level'])}"))
        corrected_wait = wait
        seen = {wait}
        anchor = {}
        for retry in range(3):
            press, m, _ = self.trial(t, corrected_wait, int(cfg["watch"], 16), anchor=anchor)
            say(L("          实际: ", "          Actual: ") + (self.describe(m["pid"], m["ivs"], m["species"], cfg["level"]) if m else L("无法读取", "unreadable")))
            # A different press seed can still produce the exact selected Pokémon.
            # Do not lose it just because extra advances cancelled before generation.
            starter = t["key"] == "hoenn_starter"
            identity_ok = bool(m) and m["species"] == cfg["species"] and (not starter or
                (m.get("tid"), m.get("sid"), m.get("level")) == (cfg["tid"], cfg["sid"], cfg["level"]))
            ok = identity_ok and (m["pid"], m["ivs"]) == (pid, ivs)
            shiny = bool(m) and is_shiny(m["pid"], cfg["tid"], cfg["sid"])
            if ok or shiny or retry >= 2 or not identity_ok:
                break
            correction = retry_frame(check, sched, wait, corrected_wait, seen, press,
                                     cfg["calibration"]["offset"], m)
            if correction is None:
                break
            actual_wait, drift, press_drift = correction
            self.log.write("static_retry", selected=wait, attempted=corrected_wait, adjusted=actual_wait,
                           drift=drift, press_drift=press_drift, actual_pid=f"{m['pid']:08X}",
                           actual_ivs=fmt_ivs(m["ivs"]))
            say(L(f"[校正] 实测偏差 {drift:+d} 次，改在第 {actual_wait} 帧重试原目标。",
                  f"[Retry] Observed drift {drift:+d}. Retrying the original target at frame {actual_wait}."))
            seen.add(actual_wait)
            corrected_wait = actual_wait
        protected = not ok and shiny and identity_ok
        rec = {"target": t["key"], "wait": wait, "check_seed": cfg["check_seed"], "press_seed": f"{press:08X}",
               "executed_wait":corrected_wait,"expect_press": f"{expect:08X}", "pred_pid": f"{pid:08X}", "pred_ivs": fmt_ivs(ivs),
               "actual_pid": m and f"{m['pid']:08X}", "actual_ivs": m and fmt_ivs(m["ivs"]),
               "species": m and m["species"], "shiny": shiny, "success": ok, "protected": protected,
               "expected_species": cfg["species"], "actual_level": m and m.get("level"),
               "retry_count": retry, "expected_attempt_seed": f"{(sched[corrected_wait] if sched is not None else advance(check,corrected_wait)):08X}"}
        if not (ok or protected):
            self.log.write("execute", **rec)
            say(L("[失败] 实际生成与预测不一致。已记录实际结果，请重新读取当前位置。",
                  "[Failed] Result differs from the prediction. Read the current position again."))
            return None
        if t["key"] in TV_ROAMERS:
            say(t["note"])
        # Logging or a full disk must never turn a live encounter into a reload.
        try:
            self.c.call("SAVE", SLOT_SUCCESS)
        except (OSError, RuntimeError):
            rec["save_failed"] = True
        try:
            self.log.write("execute", **rec)
        except OSError:
            say(L("[提示] 无法写入日志，请检查剩余磁盘空间。", "[Note] Could not write log. Check free space."))
        if protected:
            say(L("[保留闪光] 实际遇到了另一只闪光，已停止重试，未计为命中所选目标。",
                  "[Other shiny] A different shiny appeared. Retries stopped. The selected target was not matched."))
        else:
            say(L("[成功] 实际生成与预测完全一致", "[Success] The real Pokémon matches the prediction exactly") + (L(" — 闪光!", " — shiny!") if shiny else ""))
        pause = pause_on_success and not (release_on_shiny and shiny)
        command = "RELEASE ; PASS 1 ; PAUSE ; QUIT" if pause else "RELEASE ; PASS 1 ; QUIT"
        acknowledged = stopped = False
        try:
            self.c.call(command, timeout=4)
            acknowledged = True
        except Exception as exc:
            say(L(f"[提示] 退出指令未确认，检查 Lua 窗口。{exc}", f"[Note] Exit not confirmed. Checking Lua window. {exc}"))
        # QUIT ends the polling loop but VBA-RR can keep gui.register alive.
        # Also try Stop after an IPC timeout, only for this worker's bridge.
        try:
            stopped = stop_bridge() if stop_bridge is not None else acknowledged
        except Exception as exc:
            say(L(f"[提示] 无法核对 Lua 窗口。{exc}", f"[Note] Unable to check Lua window. {exc}"))
        if rec.get("save_failed"):
            warn = L("未确认槽 10 保存成功。请保留游戏窗口，尽快在游戏内保存。", "Slot 10 save unconfirmed. Keep the game open and save in game as soon as possible.")
            if not stopped:
                warn += L("若按键无效，请停止本次 Lua。", " If needed, stop this Lua script.")
            if pause:
                warn += L("若已暂停，按 Ctrl+P 继续。", " If paused, press Ctrl+P.")
            say(L("[按键交还] ", "[Input handoff] ") + warn)
        elif not stopped:
            say(L("[按键交还] 已保存到槽 10。请在本次 Lua 窗口点「停止」，再点游戏画面。如已暂停，按 Ctrl+P 继续。",
                  "[Input handoff] Saved in slot 10. Click Stop in this Lua window, then click the game. If paused, press Ctrl+P."))
        elif not acknowledged:
            say(L("[按键交还] 已保存到槽 10，脚本已停止。请点游戏画面，仅在暂停时按 Ctrl+P。",
                  "[Input handoff] Saved in slot 10. Script stopped. Click the game and press Ctrl+P only if paused."))
        elif pause:
            say(L("[暂停] 已保存到槽 10，脚本已停止。回到游戏后按 Ctrl+P 继续。",
                  "[Paused] Saved in slot 10. Script stopped. Return to the game and press Ctrl+P to resume."))
        else:
            say(L("[手动操作] 已保存到槽 10，脚本已停止。点击「回到游戏」继续操作。",
                  "[Manual] Saved in slot 10. Script stopped. Click Return to game to continue."))
        if t["key"] == "hoenn_starter":
            say(L("[御三家] 等开场动画结束，出现战斗菜单后再操作。打完对战后继续剧情并在游戏内保存。",
                  "[Starter] Wait for the battle menu, finish the battle, then continue the story and save in game."))
        return rec
