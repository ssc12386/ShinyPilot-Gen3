"""Availability is tied to the recorded snapshot, never the live frame clock."""
import hashlib
import json
import os
from app_paths import ROOT
from i18n import L  # noqa: E402


def state_dir():
    """Folder VBA-RR really writes savestates to: vba.ini saveDir (it can be the
    ASCII alias of a program folder with Chinese characters), else the default."""
    default = os.path.join(ROOT, 'emulator', 'vba-rr', 'save')
    try:
        with open(os.path.join(ROOT, 'emulator', 'vba-rr', 'vba.ini'), 'rb') as f:
            for line in f.read().decode('mbcs', 'replace').splitlines():
                if line.startswith('saveDir='):
                    path = line.split('=', 1)[1].strip()
                    if path and os.path.isdir(path):
                        return path
    except OSError:
        pass
    return default


def snapshot(rom, code):
    try:
        with open(os.path.join(ROOT, 'config', 'addresses_'+code+'.json'), encoding='utf-8') as f:
            cfg = json.load(f)
        name = os.path.splitext(os.path.basename(rom))[0]+'2.sgm'
        state = os.path.join(state_dir(), name)
        if not os.path.isfile(state):
            state = os.path.join(ROOT, 'emulator', 'vba-rr', 'save', name)
        if not os.path.isfile(state):
            return {'error':L('就绪存档缺失，请刷新', 'Ready save missing; please refresh')}
        with open(state, 'rb') as f:
            ready_hash = hashlib.sha256(f.read()).hexdigest()
        # The imported-save copy only exists when ① was used; a hunt captured
        # from the live game (② + ③) does not need it, so a missing copy must
        # not make every target "unverified".
        sav = os.path.splitext(rom)[0]+'.sav'
        save_hash = None
        if os.path.isfile(sav):
            with open(sav, 'rb') as f:
                save_hash = hashlib.sha256(f.read()).hexdigest()
        calibration = hashlib.sha256(json.dumps(cfg.get('calibration'), sort_keys=True).encode()).hexdigest()
        return {'code':code, 'ready_id':cfg.get('ready_id'), 'state':ready_hash,
                'save':save_hash, 'calibration':calibration}
    except (OSError, ValueError) as e:
        return {'error':L('无法读取就绪数据（%s），请刷新', 'Cannot read the ready data (%s); please refresh') % (getattr(e, 'filename', None) or e)}


def unavailable_reason(expected, current):
    if not expected:
        return L('目标未验证，请刷新', 'Target not verified; please refresh')
    if expected.get('error'):
        return expected['error']          # say what was missing when the list was made
    if current.get('error'):
        return current['error']
    for key, reason in [('code',L('游戏已切换', 'Game switched')), ('ready_id',L('位置已刷新', 'Position refreshed')),
                        ('state',L('就绪存档已改变', 'Ready save changed')), ('save',L('导入存档已改变', 'Imported save changed')),
                        ('calibration',L('校准数据已改变', 'Calibration data changed'))]:
        if expected.get(key) != current.get(key):
            return reason+L('，请刷新', '; please refresh')
    return ''
