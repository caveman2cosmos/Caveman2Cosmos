"""Execute real HUD minimap entry points on Python 2.4."""
import os
ROOT=globals().get('C2C_MINIMAP_TEST_ROOT')
if not ROOT:ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
source=open(ROOT+'/Assets/Python/Screens/CvMainInterface.py').read()
def method(name):
 lines=source[source.index('\tdef '+name+'('):].splitlines(True)
 end=1
 while end<len(lines):
  line=lines[end]
  if line.strip() and (not line.startswith('\t') or line.startswith('\tdef ')):break
  end+=1
 return ''.join(lines[:end])
class Win32:
 isRenderWindowReady=staticmethod(lambda:True)
class World:
 viewport=True
 switching=False
 def isMidSwitch(self):return self.switching
 def viewportsEnabled(self):return self.viewport
world=World()
class Context:
 def getMap(self):return world
class Visibility:
 INTERFACE_SHOW=1
 INTERFACE_MINIMAP_ONLY=2
 INTERFACE_HIDE_ALL=3
class Interface:
 visibility=1
 city=False
 def getShowInterface(self):return self.visibility
 def isCityScreenUp(self):return self.city
ui=Interface()
class Engine:
 globe=False
 def isGlobeviewUp(self):return self.globe
engine=Engine()
class Screens:
 MAIN_INTERFACE=0
class Screen:
 def __init__(self):self.native=[]
 def initMinimap(self,*args):
  assert not world.viewport,'Native minimap initialized behind viewport overlay'
  self.native.append(('init',args))
 def updateMinimapVisibility(self):
  assert not world.viewport,'Native minimap visibility touched in viewport mode'
  self.native.append(('visibility',))
 def __getattr__(self,name):raise AssertionError('Unexpected native widget API: '+name)
screen=Screen()
class Overlay:
 def __init__(self):self.calls=[];self.visible=False
 def update(self,target,show):
  assert target is screen and world.viewport
  self.calls.append(('update',show));self.visible=show
 def hide(self,target):
  assert target is screen
  self.calls.append(('hide',));self.visible=False
scope={'Win32':Win32,'GC':Context(),'CyIF':ui,'ENGINE':engine,'InterfaceVisibility':Visibility,'CvScreenEnums':Screens,'CyGInterfaceScreen':lambda name,index:screen}
exec 'class Host:\n'+method('initMinimap')+method('updateViewportMinimap') in scope
host=scope['Host']();host.viewportMinimap=Overlay()
host.xMinimap=10;host.yMinimap=20;host.xRes=1280;host.yRes=800
host.initMinimap()
assert host.viewportMinimap.calls[-1]==('update',True) and not screen.native
for city,globe,visibility,expected in [(False,False,1,True),(True,False,1,False),(False,True,1,False),(False,False,3,False),(False,False,2,True)]:
 ui.city=city;engine.globe=globe;ui.visibility=visibility
 host.updateViewportMinimap(screen,True)
 assert host.viewportMinimap.calls[-1]==('update',expected) and not screen.native
# Repeated callbacks and scene rebuilds must not initialize a second minimap.
for i in xrange(16):host.initMinimap()
assert not screen.native
world.switching=True
before=len(host.viewportMinimap.calls)
host.initMinimap();host.updateViewportMinimap(screen,True)
assert len(host.viewportMinimap.calls)==before and not screen.native
world.switching=False
# The optional no-viewport configuration still initializes its own native map.
world.viewport=False
host.initMinimap()
assert screen.native==[('init',(10,1277,20,797,-0.1)),('visibility',)]
assert host.viewportMinimap.calls[-1]==('hide',)
before=len(screen.native);host.updateViewportMinimap(screen)
assert len(screen.native)==before
world.viewport=True;ui.city=False;engine.globe=False;ui.visibility=1
host.initMinimap();assert len(screen.native)==before and host.viewportMinimap.visible
assert 'screen.updateMinimapVisibility()' not in method('updateMiscButtons'),'Unconditional native visibility refresh in HUD button update'
assert 'stockMinimapSuppressed' not in source
assert '_FXS_Screen_Bogus_Minimap_Name' not in source,'Native widget manipulation remains in HUD'
print 'PASS actual Python 2.4 HUD: viewport overlay owns minimap; zero native init/visibility/widget calls, city/globe/hidden modes, repeated init and no-viewport compatibility'
