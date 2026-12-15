"""Gen III ROM ability numbers. 76 is unused, Air Lock is 77."""
from functools import lru_cache
from i18n import L

NAMES = [("—", "—")] + [["恶臭","Stench"],
["降雨","Drizzle"],
["加速","Speed Boost"],
["战斗盔甲","Battle Armor"],
["结实","Sturdy"],
["湿气","Damp"],
["柔软","Limber"],
["沙隐","Sand Veil"],
["静电","Static"],
["蓄电","Volt Absorb"],
["储水","Water Absorb"],
["迟钝","Oblivious"],
["无关天气","Cloud Nine"],
["复眼","Compound Eyes"],
["不眠","Insomnia"],
["变色","Color Change"],
["免疫","Immunity"],
["引火","Flash Fire"],
["鳞粉","Shield Dust"],
["我行我素","Own Tempo"],
["吸盘","Suction Cups"],
["威吓","Intimidate"],
["踩影","Shadow Tag"],
["粗糙皮肤","Rough Skin"],
["神奇守护","Wonder Guard"],
["飘浮","Levitate"],
["孢子","Effect Spore"],
["同步","Synchronize"],
["恒净之躯","Clear Body"],
["自然回复","Natural Cure"],
["避雷针","Lightning Rod"],
["天恩","Serene Grace"],
["悠游自如","Swift Swim"],
["叶绿素","Chlorophyll"],
["发光","Illuminate"],
["复制","Trace"],
["大力士","Huge Power"],
["毒刺","Poison Point"],
["精神力","Inner Focus"],
["熔岩铠甲","Magma Armor"],
["水幕","Water Veil"],
["磁力","Magnet Pull"],
["隔音","Soundproof"],
["雨盘","Rain Dish"],
["扬沙","Sand Stream"],
["压迫感","Pressure"],
["厚脂肪","Thick Fat"],
["早起","Early Bird"],
["火焰之躯","Flame Body"],
["逃跑","Run Away"],
["锐利目光","Keen Eye"],
["怪力钳","Hyper Cutter"],
["捡拾","Pickup"],
["懒惰","Truant"],
["活力","Hustle"],
["迷人之躯","Cute Charm"],
["正电","Plus"],
["负电","Minus"],
["阴晴不定","Forecast"],
["黏着","Sticky Hold"],
["蜕皮","Shed Skin"],
["毅力","Guts"],
["神奇鳞片","Marvel Scale"],
["污泥浆","Liquid Ooze"],
["茂盛","Overgrow"],
["猛火","Blaze"],
["激流","Torrent"],
["虫之预感","Swarm"],
["坚硬脑袋","Rock Head"],
["日照","Drought"],
["沙穴","Arena Trap"],
["干劲","Vital Spirit"],
["白色烟雾","White Smoke"],
["瑜伽之力","Pure Power"],
["硬壳盔甲","Shell Armor"],
["噪音","Cacophony"],
["气闸","Air Lock"]]


def name(number):
    return L(*NAMES[number]) if number and 0 < number < len(NAMES) else "—"


def pair(rom, species):
    return rom.ability(species, 0), rom.ability(species, 1)


def resolve(abilities, bit):
    first, second = abilities
    return second if bit and second else first


@lru_cache(maxsize=5)
def table(path):
    from rng.rom_data import RomData
    rom = RomData(path)
    return {sp: pair(rom, sp) for sp in range(1, 412)}


def selected(owner):
    index = owner.ability_box.current()
    return owner.ability_ids[index] if index > 0 else None


def choices(owner, path, species):
    box = owner.ability_box
    old = selected(owner)
    numbers = set()
    if species:
        try:
            data = table(path)
        except (OSError, ValueError, RuntimeError):
            data = {}
        for sp in species:
            numbers.update(n for n in data.get(sp, ()) if 0 < n < len(NAMES))
    owner.ability_ids = [None] + sorted(numbers, key=name)
    box.configure(values=[L("任意", "Any")] + [name(n) for n in owner.ability_ids[1:]])
    box.current(owner.ability_ids.index(old) if old in numbers else 0)
