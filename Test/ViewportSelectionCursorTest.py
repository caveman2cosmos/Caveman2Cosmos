"""Run the production cursor controller without the native scene renderer."""
from pathlib import Path
import importlib.util
import sys
import types
sys.dont_write_bytecode=True

class Engine:
    visible=True
    circle=True
    writes=[]
    def getSelectionCursorVisibility(self):return self.visible
    def setSelectionCursorVisibility(self,value):
        if not value:self.circle=False
        elif not self.visible:self.circle=True
        self.visible=value
        self.writes.append(value)
class Unit:
    def getX(self):return 50
    def getY(self):return 40
class UI:
    head=Unit()
    def getHeadSelectedUnit(self):return self.head
class World:
    pending=False
    switching=False
    resident=False
    enabled=True
    def isMidSwitch(self):return self.switching
    def hasPendingMinimapNavigation(self):return self.pending
    def viewportsEnabled(self):return self.enabled
    def isInViewport(self,x,y):
        assert (x,y)==(50,40)
        return self.resident
class Game:
    mapId=0
    initialized=True
    def isFinalInitialized(self):return self.initialized
    def getCurrentMap(self):return self.mapId
class GC:
    def getGame(self):return game
    def getMapByIndex(self,i):
        assert i==0
        return world
engine=Engine();ui=UI();world=World();game=Game()
class Win32:
    ready=True
    isRenderWindowReady=staticmethod(lambda:Win32.ready)
    getRenderWindowEpoch=staticmethod(lambda:0)
extension=types.ModuleType('CvPythonExtensions')
extension.Win32=Win32
for name,value in {'CyEngine':lambda:engine,'CyInterface':lambda:ui,'CyGlobalContext':GC,'CyArtFileMgr':object,'HitTestTypes':object,'WidgetTypes':object}.items():
    setattr(extension,name,value)
sys.modules['CvPythonExtensions']=extension
path=Path(__file__).resolve().parents[1]/'Assets/Python/Screens/ViewportMinimap.py'
spec=importlib.util.spec_from_file_location('selection_cursor_production',path)
module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
view=module.ViewportMinimap()
original=ui.head
Win32.ready=False
view.updateSelectionCursor();assert engine.visible and not engine.writes
Win32.ready=True
game.initialized=False
view.updateSelectionCursor();assert engine.visible and not engine.writes
game.initialized=True
view.updateSelectionCursor()
assert not engine.visible and view.hiddenSelectionCursor is True and ui.head is original
view.updateSelectionCursor();assert engine.writes==[False]
world.pending=True;world.resident=True
view.updateSelectionCursor();assert not engine.visible
world.pending=False;world.switching=True
view.updateSelectionCursor();assert not engine.visible
world.switching=False
# Native indicator return can raise the visibility flag while the scene's old
# selection primitive has been released. A True -> True write cannot refresh it.
engine.visible=True;engine.circle=False
view.updateSelectionCursor();assert engine.visible and engine.circle and view.hiddenSelectionCursor is None and ui.head is original
assert engine.writes[-2:]==[False,True]
count=len(engine.writes);view.updateSelectionCursor();assert len(engine.writes)==count
world.resident=False;view.updateSelectionCursor()
ui.head=None;view.updateSelectionCursor();assert engine.visible
ui.head=original;engine.visible=False;view.updateSelectionCursor()
world.resident=True;view.updateSelectionCursor();assert engine.visible is False
engine.visible=True;world.resident=False;view.updateSelectionCursor()
world.enabled=False;view.updateSelectionCursor();assert engine.visible
world.enabled=True;view.updateSelectionCursor()
game.mapId=-1;view.updateSelectionCursor();assert engine.visible
# Exercise the real gameUpdate callback, which must run even when the minimap
# does not need repainting or a HUD refresh has not been requested.
game.mapId=0;world.resident=False;engine.visible=True
view=module.ViewportMinimap()
screens=types.ModuleType('CvScreensInterface')
screens.mainInterface=types.SimpleNamespace(viewportMinimap=view)
sys.modules['CvScreensInterface']=screens
eventSource=(path.parents[1]/'CvEventManager.py').read_text(encoding='utf-8')
handler=eventSource.split('\tdef onGameUpdate(self, argsList):',1)[1].split('\n####################',1)[0]
namespace={}
exec('class Handler:\n\tbNetworkMP=False\n\tdef onGameUpdate(self,argsList):'+handler,namespace)
namespace['Handler']().onGameUpdate(())
assert not engine.visible and view.hiddenSelectionCursor is True and ui.head is original
print('PASS production selection cursor: offscreen hidden without deselection, deferred transitions, native return refreshes stale circle once, no idle writes, clear/map reset and pre-existing hidden cursor respected')
