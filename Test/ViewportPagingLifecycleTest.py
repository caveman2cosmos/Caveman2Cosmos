"""Actual plot teardown must not reload entities destroyed by beforeSwitch."""
from pathlib import Path
import sys
from NativeFixtureTest import function, compile_and_run, ROOT

source=(Path(sys.argv[1]) if len(sys.argv)>1 else ROOT/'Sources/CvPlot.cpp').read_text()
fixture=r'''
#include <cassert>
#include <cstdio>
#define PROFILE_FUNC()
namespace ECvPlotGraphics {typedef int type;enum {NONE=0,SYMBOLS=1,FEATURE=2,RIVER=4,ROUTE=8,UNIT=16,CITY=32,ALL=63};}
enum {NO_FEATURE=-1,TILE_ART_TYPE_TREES=1};
struct CvUnit {void* entity;int reloads=0;void reloadEntity(bool){++reloads;assert(entity&&"teardown tried to reload an entity already destroyed by beforeSwitch");}void setInfoBarDirty(bool){}};
struct CvCity {void setLayoutDirty(bool){}};
struct IDInfo{};template<class T>struct CLLNode{T m_data;};CvUnit* getUnit(IDInfo){return NULL;}
struct Art {int getTileArtType(){return 0;}};struct Info{Art art;Art* getArtInfo(){return &art;}};
struct Globals {bool paging,graphics=true;bool IsGraphicsInitialized(){return graphics;}bool isGraphicalPaging(){return paging;}Info info;Info& getFeatureInfo(int){return info;}} GC;
namespace PlotRefresh {enum {LAYOUT};}
struct CvPlotPaging {static bool landmarksOnly(){return false;}static int filterGraphics(const struct CvPlot&,int mask){return mask;}
 static bool deferWorldRefresh(const struct CvPlot&,int){return false;}static void cancelWorldRefresh(const struct CvPlot&,int){}};
struct Iface {int destroyed=0;void destroy(void*&p){++destroyed;p=NULL;}void RebuildTileArt(int,int){}bool GetWorldBuilderMode(){return false;}} iface;
struct DLL {Iface* getFeatureIFace(){return &iface;}Iface* getPlotBuilderIFace(){return &iface;}Iface* getRiverIFace(){return &iface;}Iface* getRouteIFace(){return &iface;}Iface* getFlagEntityIFace(){return &iface;}Iface* getEngineIFace(){return &iface;}bool GetWorldBuilderMode(){return false;}} dll,*gDLL=&dll;
struct CvPlot {
 int m_visibleGraphics=ECvPlotGraphics::ALL,m_eFeatureType=NO_FEATURE;
 bool m_bInhibitCenterUnitCalculation=false;
 bool m_bPlotLayoutDirty=false,m_bLayoutStateWorked=false,m_bFlagDirty=false,m_pagingGraphicsLimited=false,m_pagingFortVisible=false;
 void* m_pFeatureSymbol=NULL;void* m_pPlotBuilder=NULL;void* m_pRiverSymbol=NULL;void* m_pRouteSymbol=NULL;void* m_pFlagSymbol=NULL;void* m_pFlagSymbolOffset=NULL;
 CvUnit* m_pCenterUnit=NULL;CvUnit* preferred=NULL;
 bool isInViewport(){return true;}bool isActiveVisible(bool){return true;}
 CvUnit* getPreferredCenterUnit(){return preferred;}CLLNode<IDInfo>* headUnitNode(){return NULL;}
 void updateMinimapColor(){}void setFlagDirty(bool){}void deleteAllSymbols(){}void pageGraphicsOut(){}
 bool isLayoutDirty()const;bool shouldUsePlotBuilder()const{return true;}bool updatePlotBuilder();void setLayoutDirty(bool);
 bool isGraphicsVisible(ECvPlotGraphics::type)const;void destroyGraphics(bool allowLayoutCreation=true);
 int getViewportX(){return 0;}int getViewportY(){return 0;}int getFeatureType(){return m_eFeatureType;}
 CvCity* getPlotCity(){return NULL;}
 void updateCenterUnit();void hideGraphics(ECvPlotGraphics::type,bool);
};
bool isCameraPagedPlot(CvPlot&){return false;}
'''
# The unused tree-art branch still needs its viewport declaration.
fixture=fixture.replace('bool isGraphicalPaging(){return paging;}','bool isGraphicalPaging(){return paging;} bool viewportsEnabled(){return true;} struct View{bool deferred=false;bool isPreloadingRebase(){return false;}bool isRollingTerrainDeferred(const struct CvPlot&){return deferred;}}view;View* getCurrentViewport(){return &view;}')
fixture=fixture.replace('void RebuildTileArt(int,int){}','int created=0;void* create(){++created;return this;}void init(void*,void*){}void RebuildTileArt(int,int){}')
fixture=fixture.replace('bool isInViewport(){return true;}','bool isInViewport()const{return true;}')
fixture+='\n'+function(source,'void CvPlot::updateCenterUnit()')
fixture+='\n'+function(source,'void CvPlot::hideGraphics(')
for signature in ['bool CvPlot::isLayoutDirty(', 'bool CvPlot::isGraphicsVisible(', 'void CvPlot::setLayoutDirty(', 'bool CvPlot::updatePlotBuilder()', 'void CvPlot::destroyGraphics(']:
 fixture+='\n'+function(source,signature)
# Exercise the actual full-switch call, including its teardown policy.
import re
map_source=(ROOT/'Sources/CvMap.cpp').read_text()
calls=re.findall(r'plot->destroyGraphics\([^;]*\);',function(map_source,'void CvMap::beforeSwitch()'))
assert len(calls)==1,calls
fixture+='\nvoid fullViewportTeardown(CvPlot* plot){'+calls[0]+'}\n'
fixture+=r'''
int main(){
 for(int paging=0;paging<2;++paging){
  GC.paging=paging!=0;CvUnit unit;unit.entity=NULL;
  CvPlot plot;plot.preferred=&unit;plot.m_pCenterUnit=NULL;
  plot.hideGraphics(ECvPlotGraphics::ALL,false);
  assert(!plot.m_pCenterUnit&&unit.reloads==0&&plot.m_visibleGraphics==0);
  plot.m_visibleGraphics=ECvPlotGraphics::ALL;plot.m_pCenterUnit=&unit;
  plot.hideGraphics(ECvPlotGraphics::FEATURE,false);
  assert(plot.m_pCenterUnit==&unit&&unit.reloads==0);
  // Legacy teardown recreates the farm/resource builder when paging is OFF.
  CvPlot legacy;legacy.m_pPlotBuilder=&iface;int before=iface.created;
  legacy.destroyGraphics(true);
  if(!GC.paging)assert(legacy.m_pPlotBuilder&&iface.created==before+1);
  else assert(!legacy.m_pPlotBuilder&&iface.created==before);
  // A full switch must release every old model and allocate no replacement.
  CvPlot outgoing;outgoing.m_pPlotBuilder=&iface;before=iface.created;
  fullViewportTeardown(&outgoing);
  assert(!outgoing.m_pPlotBuilder&&iface.created==before);
  assert(!outgoing.m_pFeatureSymbol&&!outgoing.m_pRiverSymbol&&!outgoing.m_pRouteSymbol);
  assert(!outgoing.m_bPlotLayoutDirty&&!outgoing.m_visibleGraphics);
  // Native terrain callbacks can ask for the center unit while its surface is
  // still black. Paging OFF must not allow a reload through that side entrance.
  CvPlot incoming;unit.entity=&iface;incoming.preferred=&unit;
  GC.view.deferred=true;incoming.updateCenterUnit();
  assert(!incoming.m_pCenterUnit&&unit.reloads==0);
  GC.view.deferred=false;incoming.updateCenterUnit();
  assert(incoming.m_pCenterUnit==&unit&&unit.reloads==1);unit.reloads=0;
 }
 puts("PASS: full viewport teardown releases farm/resource builders without recreation; legacy bug reproduced with paging OFF; paging ON/OFF, unit teardown and layer preservation");
}
'''
compile_and_run(fixture,'ViewportPagingLifecycle')
