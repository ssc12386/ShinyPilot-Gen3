from pathlib import Path
from struct import unpack_from, unpack
from rng.pk3 import decode
from rng.names_zh import species_zh
from rng.pokemon import NATURES_ZH, STATS, is_shiny

GAMES=['绿宝石','红宝石','蓝宝石','火红','叶绿']
def u(b,p,n=4):
    return unpack_from('<I' if n==4 else '<H',b,p)[0]

def sections(data):
    best=None
    for start in [0,0xe000]:
        s={}
        for i in range(14):
            a=start+4096*i
            b=data[a:a+4096]
            if len(b)!=4096 or u(b,4088)!=0x08012025:break
            n=u(b,4084,2)
            if n>=14 or n in s:break
            s[n]=b
        if len(s)!=14 or len({u(b,4092) for b in s.values()})!=1:continue
        idx=u(s[0],4092)
        if best is None or 0<(idx-best[0])%2**32<2**31:best=idx,s
    if not best:raise ValueError('没有找到完整存档。请用游戏菜单保存，再选择 .sav 文件。')
    return best[1]

def describe(m):
    name=species_zh(m['species']) or '#'+str(m['species'])
    return name,NATURES_ZH[m['nature']],tuple(m['ivs'][a] for a in STATS)

def read(path,game):
    if Path(path).stat().st_size not in [65536,131072,65552,131088]:raise ValueError('仅支持原版 64 KB 或 128 KB 的 .sav 存档。')
    s=sections(Path(path).read_bytes())
    code=u(s[0],172)
    group=0 if game=='绿宝石' else 1 if game in GAMES[1:3] else 2
    if (2 if code==1 else 1 if code==0 else 0)!=group:
        raise ValueError('存档与当前游戏不匹配，请检查右上角的游戏版本。')
    for j,size in enumerate([(0xf2c,0x890,0xf24)[group],3968,3968,3968,(0xf08,0xc40,0xee8)[group]]):
        total=sum(unpack_from('<%dI'%(size//4),s[j]))&0xffffffff
        if (total+(total>>16))&65535!=u(s[j],4086,2):
            raise ValueError('存档校验失败，请检查游戏版本或重新在游戏中保存。')
    tid,sid=unpack_from('<HH',s[0],10)
    block=b''.join(s[i][:3968] for i in range(1,5))
    pos=0x34 if group==2 else 0x234
    count=u(block,pos)
    if count>6:raise ValueError('队伍数据异常，请重新选择存档。')
    def mon(offset):
        b=block[offset:offset+80]
        if not b[19]&2:return None
        m=decode(b)
        if not m or b[19]&1:raise ValueError('宝可梦数据校验失败，无法安全显示。')
        return m
    party=[mon(pos+4+100*i) for i in range(count)]
    if None in party:raise ValueError('无法读取队伍，请检查存档。')
    dc=(0x3030,0x2f9c,0x2f80)[group]
    parents=[mon(dc),mon(dc+(80 if group==1 else 140))]
    pid=u(block,dc+280,4 if group==0 else 2)
    steps=u(block,dc+276)
    return parents,party,pid,tid,sid,256-((steps+1)%256)
