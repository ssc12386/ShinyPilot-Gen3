from struct import unpack_from
from automation.static_hunt import StaticRunner
from i18n import L

SUPPORTED=frozenset(('AXVJ','AXPJ','AXVE','AXPE','BPRJ','BPGJ','BPRE','BPGE'))

def walk_to_egg(session,cancel,progress):
    if session.code not in SUPPORTED:raise ValueError(L('当前版本不支持该步行路线。','Walking route not available for this game.'))
    pp,team,pending,tid,sid,left=session.info()
    if not all(pp) or len(team)>=6 or pending:
        raise ValueError(L('需要两只亲代、队伍空位且没有待领蛋。','Two parents, a free party slot and no pending egg required.'))
    x,y,g,num,lid=(47,7,0,32,3) if session.rs else (16,15,3,15,1)
    c=session.c
    base=session.block('sb1')
    def pos():return unpack_from('<hhBB',c.read(base,6))
    actual = pos()
    if actual != (x,y,g,num):
        location = L('117 号道路', 'Route 117') if session.rs else L('四之岛', 'Four Island')
        raise ValueError(L(f'请在{location}的坐标 ({x}, {y}) 下车并关闭菜单。当前坐标为 {actual[:2]}。',
                           f'Dismount at ({x}, {y}) on {location} and close menus. Current position: {actual[:2]}.'))
    dc=base+session.offset+276
    objects=StaticRunner(str(session.rom),c)
    def actors():
        return {o['local']:o for o in objects.objects()}
    def run():
        for j in range(left):
            if cancel.is_set():return False
            progress(L('步行至生蛋判定','Walking to egg check'),j+1,left)
            xx=x-j%2
            move='INPUTS '+('LEFT' if xx==x else 'RIGHT')+':12,_:23'
            if j==left-1:break
            c.call(move)
            if pos()!=(x-(j+1)%2,y,g,num) or c.read(dc,1)[0]!=(256-left+j)%256:
                raise ValueError(L('未能正常步行，请下车并关闭菜单。','Unable to walk. Dismount and close menus.'))
        c.call('MSAVE routeRoll')
        for j in range(128):
            if cancel.is_set():return False
            progress(L('检查生蛋时机','Checking egg timing'),j+1,128)
            data=c.chain('MLOAD routeRoll','MSAVE routeTry','IDLE 1','MSAVE routeRoll','MLOAD routeTry',move,'READ %08X 6'%dc)
            b=bytes.fromhex(data[-1]['_raw'])
            if b[0]!=255:raise ValueError(L('生蛋步数不符，请重新定位。','Unexpected step count. Reposition and retry.'))
            if any(b[4:6]):break
        else:raise ValueError(L('未生成蛋，请检查亲代是否可以生蛋。','No egg. Check parent compatibility.'))
        c.inputs('_:60')
        if pos()==(x-1,y,g,num):c.inputs('RIGHT:12,_:23')
        if pos()!=(x,y,g,num):raise ValueError(L('前方有障碍，请重新定位。','Path blocked. Reposition and retry.'))
        for _ in range(5):
            if cancel.is_set():return False
            objs=actors();man=objs.get(lid);me=objs.get(255)
            if not man or not me or man['x']!=x or me['x']!=x or man['y']>=me['y']:raise ValueError(L('未找到培育屋爷爷，请重新定位。','Day-Care Man not found. Reposition and retry.'))
            if man['y']==me['y']-1 and me['facing']==2:break
            c.inputs('UP:12,_:23')
        else:raise ValueError(L('无法走到爷爷面前，请重新定位。','Cannot reach the Day-Care Man. Reposition and retry.'))
        if cancel.is_set():return False
        c.call('SAVE',9)
        return True
    session.mark=None
    c.chain('PASS 0','MSAVE eggStart')
    done=False
    try:
        c.set_fast(True)
        done=run()
        return done
    finally:
        if not done:session.restore()
        else:
            try:c.chain('RELEASE','PASS 1')
            finally:c.set_fast(False)
