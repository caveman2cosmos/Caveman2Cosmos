# Run in Python 2.4 with SOURCE naming Assets/Python/Contrib/AutoSave.py.
import sys

class Obj:
    def __init__(self, **values): self.__dict__.update(values)
class Options:
    player = True
    background = False
    enabled = True
    def isUsePlayerName(self): return self.player
    def isCreateStartSave(self): return self.enabled
    def isCreateEndSave(self): return self.enabled
    def isCreateExitSave(self): return self.enabled
    def isCreateLateSave(self): return self.enabled
    def getInterval(self): return 5
options = Options()
saved = []
class Game:
    mode = 'single'
    def saveGame(self, path): saved.append(('native', path))
    def saveAutoSave(self, path):
        mode = 'native'
        if options.background and self.mode == 'single': mode = 'background'
        saved.append((mode, path))
    def getGameTurn(self): return 100
    def getCurrentEra(self): return 0
    def getGameSpeedType(self): return 0
    def isGameMultiPlayer(self): return self.mode != 'single'
    def isHotSeat(self): return self.mode == 'hotseat'
    def isPbem(self): return self.mode == 'pbem'
    def isPitboss(self): return self.mode == 'pitboss'
game = Game()
player = Obj(getName=lambda: u'PlayerLong', getLeaderType=lambda: 0, getHandicapType=lambda: 0)
info = lambda value: Obj(getText=lambda: value)
world = Obj(getMapScriptName=lambda: 'TestMap', getWorldSize=lambda: 0)
gc = Obj(getGame=lambda: game, getMap=lambda: world, getActivePlayer=lambda: player,
    getLeaderHeadInfo=lambda i: info(u'LeaderLong'), getEraInfo=lambda i: info(u'Ancient'),
    getGameSpeedInfo=lambda i: info(u'Normal'), getWorldInfo=lambda i: info(u'Standard'),
    getHandicapInfo=lambda i: info(u'Monarch'))
old_extensions = sys.modules.get('CvPythonExtensions')
old_textutil = sys.modules.get('TextUtil')
sys.modules['CvPythonExtensions'] = Obj(CyGlobalContext=lambda: gc, CyInterface=lambda: Obj(), CyTranslator=lambda: Obj())
sys.modules['TextUtil'] = Obj()
source = file(SOURCE, 'rb').read().replace('\r', '')
ctx = {'__name__': 'AutoSaveOptionsTest'}
try:
    exec compile(source, SOURCE, 'exec') in ctx
    ctx.update(_saveDir='profile\\Saves', options=options)
    for use_player, name in ((True, 'PlayerLo'), (False, 'LeaderLo')):
        options.player = use_player
        for mode in ('single', 'hotseat', 'pbem', 'pitboss', 'multi'):
            game.mode = mode
            for background in (False, True):
                options.background = background
                saved[:] = []
                ctx['autoSave']('[Late]', 100)
                expected = "profile\\Saves\\%s\\auto\\[Late]'#100-%s-Ancient-Norma-Stand-Monar.CivBeyondSwordSave" % (mode, name)
                assert len(saved) == 1 and saved[0][1] == expected, saved
                assert (saved[0][0] == 'background') == (background and mode == 'single')
    game.mode = 'single'
    for background in (False, True):
        options.background = background
        for prefix in ('[Start]', '[End]', '[Exit]', '[Late]'):
            options.enabled = False; saved[:] = []
            ctx['autoSave'](prefix, 100)
            assert not saved, (background, prefix)
            options.enabled = True
            ctx['autoSave'](prefix, 100)
            assert len(saved) == 1 and (prefix + "'") in saved[0][1]
        saved[:] = []
        ctx['onEndTurnReady']((101,))
        assert not saved
        ctx['onMapRegen'](())
        assert "[Start]'TestMap-LeaderLo-" in saved[0][1]
finally:
    if old_extensions is None: del sys.modules['CvPythonExtensions']
    else: sys.modules['CvPythonExtensions'] = old_extensions
    if old_textutil is None: del sys.modules['TextUtil']
    else: sys.modules['TextUtil'] = old_textutil
print 'PASS: Python 2.4 autosave names, player/leader, folders, all event options and interval with both backends'
