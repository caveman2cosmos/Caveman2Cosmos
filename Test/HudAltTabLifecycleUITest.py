# Execute with the real BtS Python 2.4 host. Native widget failures are injected
# into the production minimap and the production first-redraw initialization.
import sys,types
ROOT=globals().get('C2C_MINIMAP_TEST_ROOT')
if not ROOT:ROOT=__file__.replace('\\','/').rsplit('/Test/',1)[0]
class Win32:
 ready=True
 epoch=0
 isRenderWindowReady=staticmethod(lambda:Win32.ready)
 getRenderWindowEpoch=staticmethod(lambda:Win32.epoch)
class World:
 def plotsInitialized(self):return True
 def viewportsEnabled(self):return True
 def getGridWidth(self):return 2
 def getGridHeight(self):return 2
 def getViewportMinimapColors(self,team):return '\0'*8
 def isMidSwitch(self):return False
class Game:
 def getCurrentMap(self):return 0
 def getActiveTeam(self):return 0
 def getActivePlayer(self):return 0
class GC:
 def getGame(self):return Game()
 def getMapByIndex(self,i):return World()
 def getInfoTypeForString(self,n):return 0
 def getTeam(self,i):return object()
 def getActivePlayer(self):return object()
class Art:
 def getInterfaceArtInfo(self,n):return self
 def getPath(self):return 'texture'
class Types:
 WIDGET_GENERAL=HITTEST_NOHIT=HITTEST_SOLID=GAME_FONT=MAIN_INTERFACE=Flag_DIRTY_BIT=0
 INTERFACE_SHOW=1
 INTERFACE_HIDE_ALL=2
 INTERFACE_MINIMAP_ONLY=3
 INTERFACE_ADVANCED_START=4
ext=types.ModuleType('CvPythonExtensions');sys.modules['CvPythonExtensions']=ext
ext.Win32=Win32;ext.CyGlobalContext=GC;ext.CyArtFileMgr=Art
def forbidden():raise AssertionError('Native scene access while inactive')
ext.CyEngine=ext.CyInterface=forbidden;ext.HitTestTypes=ext.WidgetTypes=Types
m=types.ModuleType('ViewportMinimap');execfile(ROOT+'/Assets/Python/Screens/ViewportMinimap.py',m.__dict__)
clock=[0.0];m.time=types.ModuleType('time');m.time.clock=lambda:clock[0]
class Screen:
 def __init__(self):self.calls=[];self.fail=None;self.error=RuntimeError
 def __getattr__(self,name):
  def call(*args):
   self.calls.append((name,args))
   if self.fail==name:raise self.error('injected native widget failure')
  return call
screen=Screen();view=m.ViewportMinimap();view.frame=(0,0,100,80)
view.drawRaster=lambda *a:None;view.drawOutline=lambda *a:None
Win32.ready=False
view.update(screen,True)
for name in ("sampleCamera","updateSelectionCursor"):
 if hasattr(view,name):getattr(view,name)()
assert not screen.calls and view.renderEpoch is None
Win32.ready=True;screen.fail='addDrawControl'
view.update(screen,True)
assert view.rect and view.context is None and not view.visible
assert view.retryAt==0.25
calls=len(screen.calls);clock[0]=0.249;view.update(screen,True)
assert len(screen.calls)==calls,'Retry must wait outside the failed native call'
screen.fail=None;clock[0]=0.25;view.update(screen,True)
assert view.context==(0,0,2,2) and view.visible
assert [x for x in screen.calls if x[0]=='deleteWidget'],'Partial widgets were not replaced'
rows=view.rows;pixels=view.pixels;screen.calls=[]
Win32.epoch+=2;clock[0]=1;view.update(screen,True)
assert view.visible and view.rows is rows and view.pixels==pixels
assert len([x for x in screen.calls if x[0]=='show'])==4
assert not [x for x in screen.calls if x[0] in ('deleteWidget','addDrawControl')], 'Alt+Tab should reuse the existing raster'
screen.fail='show';screen.error=ValueError;view.visible=False
try:view.update(screen,True)
except ValueError:pass
else:raise AssertionError('Unrelated programming exceptions must propagate')
screen.error=RuntimeError;screen.calls=[];clock[0]=2
# The exact first-redraw prefix must establish the required help area before
# the failing optional overlay, and must still finish the core flag setup.
source=open(ROOT+'/Assets/Python/Screens/CvMainInterface.py').read()
start=source.index('\tdef redraw(self):');end=source.index('\t\t# Miscellaneous buttons',start)
class UI:
 dirty=True
 def isDirty(self,i):return self.dirty
 def setDirty(self,i,value):self.dirty=value
 def getShowInterface(self):return 1
ui=UI()
scope={'Win32':Win32,'CyIF':ui,'GAME':Game(),'GC':GC(),'CyGInterfaceScreen':lambda *a:screen,
 'CvScreenEnums':Types,'InterfaceDirtyBits':Types,'InterfaceVisibility':Types,'FontTypes':Types,'WidgetTypes':Types}
exec 'class Host:\n'+source[start:end] in scope
h=scope['Host']();h.bInitMiMap=h.bInitialize=True;h.iInterfaceType=1;h.bSetStartZoom=False
h.xMidL=100;h.xMidR=3000;h.yBotBar=1200;h.yRes=1440;h.hBotBar=240
h.initMinimap=lambda:view.update(screen,True)
Win32.ready=False;h.redraw();assert not screen.calls and ui.dirty and h.bInitMiMap
Win32.ready=True;h.redraw()
names=[x[0] for x in screen.calls]
assert names.index('setHelpTextArea')<names.index('show')<names.index('addFlagWidgetGFC')
assert not h.bInitMiMap and not h.bInitialize and not ui.dirty
assert view.context is None and not view.visible
screen.fail=None;clock[0]=2.25;view.update(screen,True);assert view.visible
print 'PASS actual Python 2.4 HUD: inactive calls suppressed, help before optional widget failure, bounded retry, core initialization completes, epoch resume retains raster'
