"""Defer production minimap redraws during native scene teardown/rebuild."""
import sys,types,struct
ROOT=globals().get('C2C_MINIMAP_TEST_ROOT')
if not ROOT:ROOT=__file__.replace('\\','/').rsplit('/Test/',1)[0]
ext=types.ModuleType('CvPythonExtensions');sys.modules['CvPythonExtensions']=ext
class World:
 switching=True
 reads=0
 def isMidSwitch(self):return self.switching
 def plotsInitialized(self):return True
 def viewportsEnabled(self):return True
 def getGridWidth(self):
  assert not self.switching,'Geometry read during scene switch'
  return 80
 def getGridHeight(self):return 64
 def getViewportMinimapColors(self,team):
  assert not self.switching
  self.reads+=1
  return struct.pack('<5120H',*([0]*5120))
 def hasPendingMinimapNavigation(self):return False
 def getViewportMinimapView(self):return (0,0,40,26,20,13)
 def isWrapX(self):return False
 def isWrapY(self):return False
world=World()
class Game:
 def getCurrentMap(self):return 0
 def getActiveTeam(self):return 0
class GC:
 def getGame(self):return Game()
 def getMapByIndex(self,i):return world
 def getInfoTypeForString(self,name):return 0
class Art:
 def getInterfaceArtInfo(self,name):return self
 def getPath(self):return 'test.dds'
class Enums:
 WIDGET_GENERAL=0
 HITTEST_NOHIT=0
 HITTEST_SOLID=1
ext.CyGlobalContext=GC;ext.CyArtFileMgr=Art
class Win32:
 isRenderWindowReady=staticmethod(lambda:True)
 getRenderWindowEpoch=staticmethod(lambda:0)
ext.Win32=Win32
ext.CyEngine=ext.CyInterface=lambda:None
ext.HitTestTypes=ext.WidgetTypes=Enums
m=types.ModuleType('ViewportMinimap');execfile(ROOT+'/Assets/Python/Screens/ViewportMinimap.py',m.__dict__)
clock=[0];m.time=types.ModuleType('time');m.time.clock=lambda:clock[0]
class Screen:
 def __init__(self):self.widgets=set();self.calls=0
 def touch(self):
  assert not world.switching,'Native HUD call during scene switch'
  self.calls+=1
 def addDDSGFC(self,name,*args):self.touch();self.widgets.add(name)
 def addDrawControl(self,name,*args):self.touch();self.widgets.add(name)
 def setImageButton(self,name,*args):self.touch();self.widgets.add(name)
 def addLineGFC(self,*args):self.touch()
 def removeLineGFC(self,*args):self.touch()
 def setHitTest(self,*args):self.touch()
 def deleteWidget(self,name):self.touch();self.widgets.discard(name)
 def hide(self,name):self.touch()
 def moveToFront(self,name):self.touch();assert name in self.widgets
 def show(self,name):self.touch();assert name in self.widgets
screen=Screen();view=m.ViewportMinimap();view.frame=(0,0,100,100)
view.update(screen,True)
assert screen.calls==0 and world.reads==0 and view.context is None
world.switching=False;view.update(screen,True)
assert view.visible and world.reads==1
for name in (m.BACKGROUND,m.MAP,m.OUTLINE,m.CLICK):assert name in screen.widgets
calls=screen.calls;pixels=view.pixels;context=view.context
world.switching=True;clock[0]=1;view.update(screen,True)
assert screen.calls==calls and world.reads==1 and view.visible and view.pixels==pixels and view.context==context
world.switching=False;clock[0]=2;view.update(screen,True)
assert world.reads==2 and view.visible
print 'PASS actual Python 2.4 minimap transition: no native HUD calls or geometry reads during scene rebuild, initial create and stable redraw resume afterward'

# Input mapping reaches the full world, independent of viewport origin/size.
view.rect=(10,20,101,81);view.context=(0,0,80,64);view.visible=True
targets=[]
world.navigateFromMinimap=lambda x,y:targets.append((x,y)) or True
view.click(screen,10,20);assert targets[-1]==(0,63)
view.click(screen,110,100);assert targets[-1]==(79,0)
view.click(screen,60,60);assert targets[-1]==(40,31)
count=len(targets);view.click(screen,9,20);assert len(targets)==count
assert m.plotAtPoint((0,0,1,1),80,64,0,0)==(39,32)
assert m.projectPlot((10,20,101,81),80,64,79,0)==(110,100)
print 'PASS actual Python 2.4 minimap input: world corners, center, padding and one-pixel maps'
assert m.fitMap((0,0,100,100),200,100)==(0,25,100,50)
assert m.fitMap((0,0,100,100),100,200)==(25,0,50,100)
# Execute the real HUD wrapper too: the guard must cover native minimap
# ownership, even when a scene rebuild requests a stock-widget refresh.
source=open(ROOT+'/Assets/Python/Screens/CvMainInterface.py').read().replace('\r','')
method=source.split('\tdef updateViewportMinimap(',1)[1].split('\n\tdef ',1)[0].split('\n# # #',1)[0]
scope={'GC':type('Context',(),{'getMap':lambda self:world})()}
exec 'class HUD:\n\tdef updateViewportMinimap('+method in scope
world.switching=True
scope['HUD']().updateViewportMinimap(screen,True)
print 'PASS production HUD wrapper: no minimap callbacks during scene teardown'
