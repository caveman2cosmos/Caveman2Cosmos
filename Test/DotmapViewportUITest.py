# Executes the production Python 2.4 dotmap and editor against strict engine boundaries.
import sys,types,cPickle
ROOT = globals().get('C2C_DOTMAP_TEST_ROOT')
if not ROOT: ROOT = __file__.replace('\\','/').rsplit('/Test/',1)[0]
def module(name):
 value=types.ModuleType(name);sys.modules[name]=value;return value
class Values: pass
ext=module('CvPythonExtensions')
class Game:
 def getActivePlayer(self):return 0
 def isFinalInitialized(self):return True
game=Game()
class Color:
 def __init__(self,i):self.i=i
 def isMidSwitch(self):return False
 def getType(self):return 'COLOR_'+str(self.i)
class Globals:
 def getGame(self):return game
 def getColorInfo(self,i):return Color(i)
 def getInfoTypeForString(self,name):return int(name.split('_')[-1])
gc=Globals()
class Map:
 def viewportsEnabled(self):return True
 width=300;height=200;ox=75;oy=30;vw=40;vh=26;rx=0;ry=0;wrapx=True;wrapy=False
 def getGridWidth(self):return self.width
 def getGridHeight(self):return self.height
 def isWrapX(self):return self.wrapx
 def isWrapY(self):return self.wrapy
 def isMidSwitch(self):return False
 def getType(self):return 0
 def getViewportWidth(self):return self.vw
 def getViewportHeight(self):return self.vh
 def getViewportMinimapView(self):return self.ox,self.oy,self.vw,self.vh,self.ox+10,self.oy+10
 def getMapXFromViewportX(self,x):return (self.ox+(x-self.rx)%self.vw)%self.width
 def getMapYFromViewportY(self,y):return self.oy+(y-self.ry)%self.vh
 def plot(self,x,y):return Plot(x,y)
 def getPlotUnderMouse(self):return interface.freshHover or interface.hover
 def getViewportMousePosition(self):
  plot=interface.freshHover or interface.hover
  if not plot:return (-1,-1)
  return (plot.getX()+100,plot.getY()+100)
 def pickViewportPlot(self,x,y):return Plot(x-100,y-100)
m=Map()
class Plot:
 def __init__(self,x,y,local=False,valid=True):self.x=x;self.y=y;self.local=local;self.valid=valid
 def __nonzero__(self):return self.valid
 def getX(self):
  if not self.valid:return -1
  if self.local:return ((self.x-m.ox)%m.width+m.rx)%m.vw
  return self.x
 def getY(self):
  if not self.valid:return -1
  if self.local:return (self.y-m.oy+m.ry)%m.vh
  return self.y
 def isInViewport(self):return (self.x-m.ox)%m.width<m.vw and 0<=self.y-m.oy<m.vh
 def cloneToViewport(self):return Plot(self.x,self.y,True,self.valid)
class Engine:
 def __init__(self):self.cross={};self.dots={};self.clears=0
 def check(self,x,y):assert 0<=x<m.vw and 0<=y<m.vh,('Non-viewport coordinate',x,y)
 def fillAreaBorderPlotAlt(self,x,y,layer,color,alpha):self.check(x,y);self.cross[(layer,x,y)]=(color,alpha)
 def addColoredPlotAlt(self,x,y,style,layer,color,alpha):
  self.check(x,y)
  if style==0:self.dots.pop((layer,x,y),None)
  else:self.dots[(layer,x,y)]=(style,color,alpha)
 def clearAreaBorderPlots(self,layer):
  self.clears+=1
  for key in self.cross.keys():
   if key[0]==layer:del self.cross[key]
 def clearColoredPlots(self,layer):
  for key in self.dots.keys():
   if key[0]==layer:del self.dots[key]
engine=Engine()
class Interface:
 mode=0;left=False;right=False;hover=None;freshHover=None
 def getMouseOverPlot(self):return self.hover
 def getInterfaceMode(self):return self.mode
 def setInterfaceMode(self,value):self.mode=value
 def isLeftMouseDown(self):return self.left
 def isRightMouseDown(self):return self.right
interface=Interface()
messages=[]
class MessageControl:
 def sendModNetMessage(self,*args):messages.append(args);overlay.onModNetMessage(args)
class Options:
 def getDotMapBrightness(self):return 60
 def getDotMapHighlightBrightness(self):return 100
 def isDotMapDrawDots(self):return True
 def getDotMapDotIcon(self):return 23
bug=module('BugCore');bug.game=Values();bug.game.StrategyOverlay=Options()
sd=module('SdToolKit');stored=[None]
def sdGet(*args):
 if stored[0] is None:return None
 return cPickle.loads(stored[0])
def sdSet(a,b,value):stored[0]=cPickle.dumps(value,2)
sd.sdGetGlobal=sdGet;sd.sdSetGlobal=sdSet
screens=module('CvScreensInterface');screens.showOverlayScreen=lambda:None;screens.hideOverlayScreen=lambda:None
ext.CyGlobalContext=lambda:gc;ext.CyMap=lambda:m;ext.CyEngine=lambda:engine;ext.CyInterface=lambda:interface;ext.CyMessageControl=MessageControl
ext.NiColorA=lambda *args:args
for name,values in [('PlotLandscapeLayers',{'PLOT_LANDSCAPE_LAYER_NUMPAD_HELP':2}),('PlotStyles',{'PLOT_STYLE_NONE':0,'PLOT_STYLE_WAVES':30,'PLOT_STYLE_DOT_TARGET':23}),('InterfaceModeTypes',{'INTERFACEMODE_DOTMAP':18,'INTERFACEMODE_SELECTION':0}),('NotifyCode',{'NOTIFY_CLICKED':1,'NOTIFY_CURSOR_MOVE_ON':2,'NOTIFY_CURSOR_MOVE_OFF':3}),('PopupStates',{'POPUPSTATE_IMMEDIATE':0}),('PanelStyles',{'PANEL_STYLE_BLUELARGE':0}),('WidgetTypes',{'WIDGET_GENERAL':0})]:
 value=Values()
 for key,item in values.items():setattr(value,key,item)
 setattr(ext,name,value)
overlay=module('CvStrategyOverlay');execfile(ROOT+'/Assets/Python/Contrib/CvStrategyOverlay.py',overlay.__dict__)
layer=overlay.DotMapLayer();overlay.g_DotMap=layer;overlay.COLOR_KEYS=['COLOR_1','COLOR_2','COLOR_3']
city=overlay.City((95,43),1,9,False);layer.addCity(0,city);layer.show()
assert city.point==(95,43)
assert (layer.DOT_LAYER,20,13) in engine.dots
assert len([key for key in engine.cross if key[0]==9])==21
old=engine.clears;overlay.updateViewport();assert engine.clears==old,'Idle redraw'
# Old saved markers stay global. Off-screen centers are clipped, while their
# visible fringe is still rendered. Incoming centers appear on rolling shifts.
layer.addCity(0,overlay.City((116,43),2,10,False))
assert not [key for key,value in engine.dots.items() if value[1]=='COLOR_2']
m.ox+=4;m.rx=4;overlay.updateViewport()
assert (layer.DOT_LAYER,1,13) in engine.dots
assert sorted(layer.getCities(0).keys())==[(95,43),(116,43)]
old=engine.clears;overlay.updateViewport();assert engine.clears==old
m.ox+=4;m.rx=8;overlay.updateViewport();assert engine.clears>old
assert overlay.viewportPoint((500,500)) is None
assert overlay.viewportPoint((1,-1)) is None
# World wrap is applied BEFORE viewport conversion; never wrap at scene width.
m.ox=280;m.rx=0;layer.addCity(0,overlay.City((299,43),3,11,False))
layer.redrawCities();assert overlay.viewportPoint((300,43))==(20,13)
# Full-map mode remains identity and retains the central icon.
m.ox=m.oy=m.rx=m.ry=0;m.vw=m.width;m.vh=m.height;overlay.updateViewport()
assert (layer.DOT_LAYER,95,43) in engine.dots
class EventManager:
 def __init__(self):self.handlers=[]
 def addEventHandler(self,*args):self.handlers.append(args)
 def removeEventHandler(self,*args):self.handlers.remove(args)
ev=module('CvEventInterface');ev.eventManager=EventManager()
resolution=module('ScreenResolution');resolution.y=800
class Screen:
 active=False
 def isActive(self):return self.active
 def setCloseOnEscape(self,*args):pass
 def setAlwaysShown(self,*args):pass
 def setForcedRedraw(self,*args):pass
 def setDimensions(self,*args):pass
 def getXResolution(self):return 1200
 def getYResolution(self):return 800
 def showScreen(self,*args):self.active=True
 def hideScreen(self):self.active=False
 def addPanel(self,*args):pass
 def addStackedBarGFC(self,*args):pass
 def setStackedBarColors(self,*args):pass
 def setBarPercentage(self,*args):pass
screen=Screen();ext.CyGInterfaceScreen=lambda *args:screen
editorModule=module('CvDotMapOverlayScreen');execfile(ROOT+'/Assets/Python/Screens/CvDotMapOverlayScreen.py',editorModule.__dict__)
editor=editorModule.CvDotMapOverlayScreen(1);screens.overlayScreen=editor;layer.editing=True;editor.interfaceScreen();editor.interfaceScreen()
def tick():
 overlay.onGameUpdate(None);editor.update(0);overlay.onGameUpdate(None)
assert len(ev.eventManager.handlers)==1 and interface.mode==18
# No mouse-over callback: a stationary cursor now covers a different world plot.
interface.hover=Plot(96,43);interface.left=True;tick()
assert editor.currentPoint==(96,43) and layer.hasCity(0,(96,43))
assert messages[-1][2]==96043
# The EXE still reports the old world plot after a camera jump. The editor
# must use the fresh scene pick even if that cached plot remains on-screen.
interface.left=False;tick();interface.freshHover=Plot(99,43)
tick();assert editor.currentPoint==(99,43)
interface.freshHover=None
count=len(messages);tick();assert len(messages)==count,'Held click repeated'
interface.left=False;tick()
interface.hover=Plot(97,43);interface.left=True;tick()
assert editor.currentPoint==(97,43) and layer.hasCity(0,(97,43))
interface.left=False;tick();interface.right=True;tick()
assert not layer.hasCity(0,(97,43)) and layer.hasCity(0,(96,43))
interface.right=False;tick()
# Capture the click, then move before world-update resolution. The operation
# must use its captured pixels, not the old preview or the later mouse position.
interface.hover=Plot(100,43);interface.left=True;editor.update(0)
interface.hover=Plot(101,43);overlay.onGameUpdate(None)
assert layer.hasCity(0,(100,43)) and not layer.hasCity(0,(101,43))
assert (layer.DOT_LAYER,100,43) in engine.dots
interface.left=False;tick()
# Invalid wrappers and palette interactions must not edit the previous plot.
interface.hover=Plot(-1,-1,valid=False);tick();assert editor.currentPoint is None
count=len(messages);interface.left=True;tick();assert len(messages)==count
interface.left=False;tick()
class Input:
 szFunctionName='DotMapColorWidget';iItemID=1
value=Input();value.eNotifyCode=2;editor.handleInput(value)
interface.hover=Plot(98,43);interface.left=True;tick();assert len(messages)==count
value.eNotifyCode=1;editor.handleInput(value);assert editor.currentColor==2
interface.left=False;tick();value.eNotifyCode=3;editor.handleInput(value)
interface.left=True;tick();assert layer.getCity(0,(98,43)).color==2
interface.left=False;tick()
# A view change cancels a queued click instead of applying it to a new scene.
interface.hover=Plot(102,43);interface.left=True;editor.update(0)
m.ox=1;overlay.onGameUpdate(None);assert not layer.hasCity(0,(102,43))
m.ox=0;interface.left=False;tick()
layer.write();reloaded=overlay.DotMapLayer();reloaded.read()
assert sorted(reloaded.getCities(0).keys())==sorted(layer.getCities(0).keys())
assert reloaded.getCity(0,(95,43)).point==(95,43)
# Loading again into the same visible layer must invalidate its redraw cache.
layer.redrawCities();layer.read();assert layer.visible
old=engine.clears;layer.updateViewport();assert engine.clears>old
assert (layer.DOT_LAYER,95,43) in engine.dots
editor.hideScreen();assert not ev.eventManager.handlers and interface.mode==0
print 'PASS actual Python 2.4 dotmap: canonical saved coordinates, center icon, 21-tile cross, clipping, rolling shifts, idle caching, world wrap/full map, refreshed hover, add/remove, palette safety, persistence and editor lifecycle'
