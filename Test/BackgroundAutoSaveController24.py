# Run in the game's actual Python 2.4 host. SOURCE names the production module.
import sys
source = file(SOURCE, 'rb').read().replace('\r', '')
ctx = {'__name__': 'BackgroundAutoSaveTest'}
exec compile(source, SOURCE, 'exec') in ctx

class Obj:
    def __init__(self, **values): self.__dict__.update(values)

events = []
checks = 0
def check(value):
    global checks
    assert value
    checks += 1

class Bridge:
    fail = False
    def begin(self, prefix): events.append(('begin', prefix))
    def finish(self, shell, output, keep, turn):
        events.append(('finish', output, keep, turn))
        if self.fail: raise RuntimeError('intentional publication failure')
    def abort(self): events.append(('abort',))

class Game:
    multi = False
    fail = False
    turn = 100
    def getGameTurn(self): return self.turn
    def isGameMultiPlayer(self): return self.multi
    def saveGame(self, shell):
        events.append(('save', shell))
        if self.fail: raise RuntimeError('intentional capture failure')

game = Game()
bridge = Bridge()
fake_os = Obj(path=Obj(join=lambda *parts: u'/'.join(parts), isfile=lambda p: False,
                       isdir=lambda p: True), remove=lambda p: events.append(('remove', p)))
ctx.update(_bridge=bridge, _session=u'session', os=fake_os,
           time=Obj(sleep=lambda n: events.append(('wait',))))
pending = [range(4), range(4), range(1)]
ctx['_pending'] = lambda: pending.pop(0)
ctx['_healthy'] = lambda: None
ctx['_submit'](game, u'output', 100, 5)
check([e[0] for e in events] == ['wait','wait','begin','save','finish'])
check(ctx['_sequence'] == 1)
check(events[-1] == ('finish', u'output', 5, 100))

for capture_failure in (True, False):
    events[:] = []
    ctx['_pending'] = lambda: []
    game.fail = capture_failure
    bridge.fail = not capture_failure
    raised = False
    try: ctx['_submit'](game, u'output', 100, 5)
    except RuntimeError: raised = True
    check(raised)
    check(events[-1] == ('abort',))
game.fail = bridge.fail = False

saved_modules = sys.modules.get('CvPythonExtensions')
sys.modules['CvPythonExtensions'] = Obj(CyGlobalContext=lambda: Obj(getGame=lambda: game),
    CyGameTextMgr=lambda: Obj(getTimeStr=lambda turn, flag: u'BC:123/test'))
ctx['_settings'] = lambda: (u'user', 5, 3)
ctx['_worker'] = Obj()
ctx['_submit'] = lambda *args: events.append(('submit', args[1:]))
ctx['_report'] = lambda message: events.append(('report', message))
try:
    events[:] = []
    check(ctx['autoSave'](False))
    check(events[0][1][0].endswith(u'AutoSave_100 - BC_123_test.CivBeyondSwordSave'))
    check(events[0][1][1:] == (100, 3))
    events[:] = []
    game.turn = 101
    check(ctx['autoSave'](False) and not events)
    check(ctx['autoSave'](True))
    check(events[0][1][0].endswith(u'AutoSave_Initial_101 - BC_123_test.CivBeyondSwordSave'))
    check(events[0][1][1:] == (101, 0))
    events[:] = []
    ctx['_settings'] = lambda: (u'user', 0, 3)
    check(ctx['autoSave'](True) and not events)
    game.multi = True
    check(not ctx['autoSave'](False))
    game.multi = False
    def fail_settings(): raise RuntimeError('unavailable runtime')
    ctx['_settings'] = fail_settings
    check(not ctx['autoSave'](False))
    check(ctx['_unavailable'] and len(events) == 1)
    check(not ctx['autoSave'](False) and len(events) == 1)
finally:
    if saved_modules is None: del sys.modules['CvPythonExtensions']
    else: sys.modules['CvPythonExtensions'] = saved_modules
print 'PASS Python 2.4 autosave controller checks:', checks

if 'BRIDGE_PATH' in globals():
    import imp
    native = imp.load_dynamic('_c2c_background_save', BRIDGE_PATH)
    assert native.protocol_version() == 2
    stats = native.capture_stats()
    assert sorted(stats.keys()) == sorted(['expandedBytes','transportBytes','compactUnitBlocks','defaultRows','overrideRows'])
    assert [value for value in stats.values() if not isinstance(value, (int,long))] == []
    print 'PASS actual Python 2.4 native bridge statistics and protocol API'
