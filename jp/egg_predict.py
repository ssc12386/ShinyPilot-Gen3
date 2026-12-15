"""Predict pickup from a measured pre-confirmation seed and local calibration."""
from array import array
from frame_range import MAX_FRAMES
from rng.emerald_rng import advance, LCRNG

ORDER = ('hp','atk','def','spe','spa','spd')


def predict(seed, model, emerald, parents, template):
    offset, pid_gap, iv_gap, inherit_gap = model
    rng = LCRNG(advance(seed, offset))
    mon = template.copy()
    if not emerald:
        mon['pid'] = (mon['pid'] & 0xffff) | (rng.next16() << 16)
        mon['nature'] = mon['pid'] % 25
        for _ in range(pid_gap):
            rng.next16()
    first = rng.next16()
    for _ in range(iv_gap):
        rng.next16()
    second = rng.next16()
    for _ in range(inherit_gap):
        rng.next16()
    ivs = {stat: ((first if i < 3 else second) >> (5 * (i % 3))) & 31
           for i, stat in enumerate(ORDER)}
    # Reproduce each game's index-removal bug, including repeated inherited stats.
    pool = list(ORDER)
    inherited = []
    for i in range(3):
        key = pool[rng.next16() % (6 - i)]
        inherited.append(key)
        index = i if emerald else ORDER.index(key)
        if index < len(pool):
            del pool[index]
    for key in inherited:
        ivs[key] = parents[rng.next16() & 1]['ivs'][key]
    mon['ivs'] = ivs
    return mon


def calibrate(samples, emerald, parents):
    # Reject ambiguous fits, including weak samples from identical parents.
    if len({s for s, _ in samples}) < 5:
        return None
    template = samples[0][1]
    found = None
    for offset in range(40):
        for gap in ((0,) if emerald else (0, 1)):
            for mid in (0, 1):
                for end in (0, 1):
                    model = offset, gap, mid, end
                    if all(predict(s, model, emerald, parents, template) == m for s, m in samples):
                        if found is not None:
                            return None
                        found = model
    return found

def dominant_model(samples,em,parents):
    # A VBlank can fall either between IV words or before inheritance.
    # Require the exact same PID timing for every trial, a unique dominant
    # IV method, and confirmation on independent distant samples.
    if len(samples)<9:return None
    first=samples[0][2]
    ranks=[]
    for offset in range(40):
        if not em and any(advance(s,offset+1)>>16!=m['pid']>>16 for _,s,m in samples):continue
        for gap in ((0,) if em else (0,1)):
            for mid in (0,1):
                for end in (0,1,2):
                    model=offset,gap,mid,end
                    good=[predict(s,model,em,parents,first)==m for _,s,m in samples]
                    if sum(good)>=len(samples)*.75 and any(good[-2:]):
                        ranks.append((sum(good),model))
    ranks.sort(reverse=True)
    if ranks and (len(ranks)==1 or ranks[0][0]>ranks[1][0]):return ranks[0][1]


# Compact frame rows are used both by the worker and the saved-position list.
import base64
from struct import Struct
from rng.emerald_rng import next_state
from rng.pokemon import gender_of
from rng.rom_data import RomData
from i18n import L


_RECORD=Struct('<III')
class Forecast:
    def __init__(self,template=None):
        self.template=template
        self.raw=bytearray()
    def add(self,n,pid,ivbits=0):
        self.raw.extend(_RECORD.pack(n,pid,ivbits))
    def __len__(self):return len(self.raw)//12
    def __getitem__(self,i):
        if i<0:i+=len(self)
        if not 0<=i<len(self):raise IndexError
        n,pid,bits=_RECORD.unpack_from(self.raw,i*12)
        m=dict(pid=pid,nature=pid%25)
        if self.template:
            m=dict(self.template,**m)
            m['ivs']={s:(bits>>(5*j))&31 for j,s in enumerate(ORDER)}
        return [n,m]
    def shift(self,offset):
        for i in range(len(self)):
            n,p,b=_RECORD.unpack_from(self.raw,i*12)
            _RECORD.pack_into(self.raw,i*12,n+offset,p,b)
    def matches(self,row):
        lo,hi=0,len(self)
        while lo<hi:
            mid=(lo+hi)//2
            if self[mid][0]<row[0]:lo=mid+1
            else:hi=mid
        return lo<len(self) and self[lo]==list(row)
    def dump(self):
        return dict(template=self.template,frames=base64.b64encode(self.raw).decode('ascii'))
    @classmethod
    def load(cls,data):
        if not isinstance(data,dict):return data
        f=cls(data['template'])
        f.raw=base64.b64decode(data['frames'],validate=True)
        if len(f.raw)%12 or len(f)>MAX_FRAMES:raise ValueError('Invalid prediction data')
        return f
    def visible(self,count,tid,sid,shiny,nature,rules):
        tests=[(ORDER.index(s)*5,op,v) for s,op,v in rules]
        for i,(n,p,bits) in enumerate(_RECORD.iter_unpack(self.raw)):
            if n>=count:break
            if shiny and (tid^sid^(p>>16)^(p&65535))>=8:continue
            if nature and p%25!=nature-1:continue
            if self.template:
                if tests and not all((((bits>>s)&31)==v,((bits>>s)&31)>=v,((bits>>s)&31)<=v)[op] for s,op,v in tests):continue
            yield i,self[i]

def pickup_table(seed,model,em,parents,template,count,cancel,progress,accept,observed=None):
    # Sliding RNG window. Only the calibrated gaps vary between game builds.
    offset,gap,mid,end=model
    a=advance(seed,offset)
    window=array('H')
    for i in range(count+12):
        if not i%8192 and cancel.is_set():return []
        a=next_state(a)
        window.append(a>>16)
    pp=[[p['ivs'][s] for s in ORDER] for p in parents]
    low=template['pid']&65535
    out=Forecast(template)
    for n in range(count):
        if not n%2048:
            if cancel.is_set():return []
            progress(L('乱数预测领取目标','Predicting pickup frames'),n,count)
        pid=template['pid'] if em else low|(window[n]<<16)
        j=n if em else n+1+gap
        bits=(window[j]&32767)|((window[j+1+mid]&32767)<<15)
        j+=2+mid+end
        pool=[0,1,2,3,4,5]
        for x in range(3):
            key=pool[window[j+x]%(6-x)]
            idx=x if em else key
            if idx<len(pool):del pool[idx]
            shift=5*key
            bits=(bits&~(31<<shift))|(pp[window[j+x+3]&1][key]<<shift)
        if observed and n in observed:
            actual=observed[n]
            bits=sum(actual['ivs'][s]<<(5*i) for i,s in enumerate(ORDER))
            pid=actual['pid']
        if accept:
            out.raw.clear()
        out.add(n,pid,bits)
        if accept and accept(out[0][1]):return [out[0]]
    progress(L('乱数预测领取目标','Predicting pickup frames'),count,count)
    return [] if accept else out

def parent_traits(path,parents):
    rom=RomData(path)
    a,b=parents
    groups=[];sex=[]
    for p in parents:
        i=rom.base_stats+28*p['species']
        groups.append(set(rom.rom[i+20:i+22]))
        sex.append(gender_of(p['pid'],rom.gender_ratio(p['species'])))
    ditto=[i for i,p in enumerate(parents) if p['species']==132]
    if (15 in groups[0] or 15 in groups[1] or len(ditto)==2 or
        (not ditto and (set(sex)!={'M','F'} or not groups[0]&groups[1]))):
        raise ValueError(L('这两只亲代无法生蛋，请更换亲代。','These parents cannot breed.'))
    parent=parents[ditto[0] if ditto else sex.index('F')]
    score=(20,50,70)[int(a['species']==b['species'])+int(a['otid']!=b['otid'])]
    return score,parent['pid']%25 if parent['item']==195 else None

def egg_pid(roll,clock,score,stone):
    if ((roll>>16)*100)//65535>=score:return 0
    s=next_state(roll)
    t=next_state(clock&65535)
    if stone is not None:
        inherit=(s>>16)<32767
        s=next_state(s)
        if inherit:
            for _ in range(2401):
                p=(t&0xffff0000)|(s>>16)
                if p and p%25==stone:break
                t=next_state(t);s=next_state(s)
            return p
    return (t&0xffff0000)|((s>>16)%65534+1)

def generation_table(seed,clock,delay,score,stone,count,cancel,progress,shiny,nature,tid,sid,first):
    roll=advance(seed,delay)
    out=Forecast()
    for n in range(count):
        if not n%1024:
            if cancel.is_set():return []
            progress(L('乱数预测生蛋目标','Predicting generation frames'),n,count)
        p=egg_pid(roll,clock+n,score,stone)
        if p and (not shiny or (tid^sid^(p>>16)^(p&65535))<8) and (nature is None or p%25==nature):
            out.add(n,p)
            if first:break
        roll=next_state(roll)
    return out
