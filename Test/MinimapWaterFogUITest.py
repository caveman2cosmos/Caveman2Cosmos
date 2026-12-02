# Run with the actual Python 2.4 host; ROOT may point at a packaged Assets overlay.
import sys,types,struct
ROOT=globals().get('C2C_MINIMAP_TEST_ROOT')
if not ROOT:ROOT=__file__.replace('\\','/').rsplit('/Test/',1)[0]
ext=types.ModuleType('CvPythonExtensions');sys.modules['CvPythonExtensions']=ext
class Win32:
 isRenderWindowReady=staticmethod(lambda:True)
 getRenderWindowEpoch=staticmethod(lambda:0)
ext.Win32=Win32
ext.CyEngine=ext.CyInterface=lambda:None
names=['COLOR_BLACK','COLOR_WHITE','COLOR_LIGHT_GREY','COLOR_TECH_BLACK','COLOR_STEELBLUE_4','COLOR_CITY_BLUE','OWNER']
class GC:
 def getInfoTypeForString(self,name):return names.index(name)
ext.CyGlobalContext=GC
ext.CyArtFileMgr=lambda:None
class Enums:
 WIDGET_GENERAL=0
 HITTEST_NOHIT=0
ext.HitTestTypes=ext.WidgetTypes=Enums
module=types.ModuleType('ViewportMinimap');execfile(ROOT+'/Assets/Python/Screens/ViewportMinimap.py',module.__dict__)
class Screen:
 def __init__(self):self.lines={};self.shades={};self.calls=0
 def addLineGFC(self,parent,name,x0,y0,x1,y1,color):
  assert 0<=color<len(names),'Encoded color passed to engine'
  self.lines[name]=(x0,y0,x1,y1,color);self.calls+=1
 def removeLineGFC(self,parent,name):del self.lines[name]
 def addDDSGFCAt(self,name,parent,path,x,y,w,h,*args):
  assert parent==module.MAP and h==1 and w>0
  assert path.endswith('WaterFogCoast.dds') or path.endswith('WaterFogOcean.dds')
  self.shades[name]=(x,y,w,h,path);self.calls+=1
 def setHitTest(self,*args):pass
 def deleteWidget(self,name):del self.shades[name]
screen=Screen();view=module.ViewportMinimap();view.rect=(0,0,5,4)
fog=module.WATER_FOG_FLAG
row=[4|fog,5|fog,4,5,6];pixels=struct.pack('<20H',*(row*4))
view.drawRaster(screen,5,4,pixels)
assert len(screen.lines)==20 and len(screen.shades)==8
for y in xrange(4):
 lines=[screen.lines['ViewportMinimapRow%dRun%d'%(y,i)] for i in xrange(5)]
 assert [line[4] for line in lines]==[4,5,4,5,6],lines
 for x,kind in [(0,'Coast'),(1,'Ocean')]:
  shade=screen.shades['ViewportMinimapRow%dRunShade%d'%(y,x)]
  assert shade[:4]==(x,y,1,1) and shade[4].endswith('WaterFog'+kind+'.dds')
calls=screen.calls;view.drawRaster(screen,5,4,pixels);assert screen.calls==calls,'Idle redraw'
view.drawRaster(screen,5,4,struct.pack('<20H',*([4,5,4,5,6]*4)))
assert len(screen.lines)==20 and not screen.shades,'Stale fog overlay'
# City colors stay opaque and the existing tiny-map marker priority is retained.
view.drawRaster(screen,5,4,struct.pack('<20H',*([0,1,2,0,6]*4)))
assert not [v for v in screen.lines.values() if v[4] in (0,3)]
assert len(screen.lines)==12
print 'PASS actual Python 2.4 minimap raster: same-hue fog blend on every row, valid engine IDs, no bands, idle caching, fog cleanup and city/owner preservation'
