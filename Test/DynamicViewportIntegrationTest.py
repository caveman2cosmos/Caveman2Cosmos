"""Master startup contract and production map-filter controls across scene switches."""
import re
import xml.etree.ElementTree as ET
from NativeFixtureTest import ROOT, function, compile_and_run

xml = ET.parse(ROOT/'Assets/XML/ParallelMaps_GlobalDefines.xml').getroot()
defs = {e.findtext('DefineName'): int(e.findtext('iDefineIntVal')) for e in xml}
assert (defs['ENABLE_VIEWPORTS'], defs['VIEWPORT_SIZE_X'], defs['VIEWPORT_SIZE_Y']) == (1, 40, 26)
options = ET.parse(ROOT/'Assets/Config/BUG Main Interface.xml').getroot()
ids = {e.get('id') for e in options.iter('option')}
assert 'EnableGraphicalPaging' in ids
assert not any(name in ids for name in ('EnableViewports','ViewportX','ViewportY','ViewportAutoSwitchBorder','ViewportAutoCenterBorder'))
globals_source = (ROOT/'Sources/CvGlobals.cpp').read_text()
assert 'MainInterface__EnableViewports' not in function(globals_source, 'void cvInternalGlobals::setIsBug(')
external = (ROOT/'Sources/CvMapExternal.cpp').read_text()
load = function(external, 'void CvMapExternal::read(')
assert load.index('map->read(pStream)') < load.index('setActionState(VIEWPORT_ACTION_STATE_LOADING)')
viewport = (ROOT/'Sources/CvViewport.cpp').read_text()
resize = function(viewport, 'void CvViewport::resizeForMap(')
controls = function((ROOT/'Sources/CvGameInterface.cpp').read_text(), 'void CvGame::doControl(')
cases = '\n'.join(function(controls, 'case '+name+':') for name in ('CONTROL_GRID','CONTROL_YIELDS','CONTROL_RESOURCE_ALL','CONTROL_UNIT_ICONS'))
map_source = (ROOT/'Sources/CvMap.cpp').read_text()
layer_calls = []
for signature, value in [('void CvMap::beforeSwitch(', 'false'), ('void CvMap::afterSwitch(', 'true')]:
    body = function(map_source, signature)
    match = re.search(r'if \(GC.getResourceLayer\(\)\) gDLL->getEngineIFace\(\)->setResourceLayer\('+value+r'\);', body)
    assert match, signature
    layer_calls.append(match.group())
assert 'setDirty(GlobeLayer_DIRTY_BIT, true)' in function(viewport, 'bool CvViewport::rollAxis(')
cpp = r'''
#include <cassert>
#include <cstdio>
#include "RollingViewport.h"
enum {CONTROL_GRID,CONTROL_YIELDS,CONTROL_RESOURCE_ALL,CONTROL_UNIT_ICONS};
struct Engine {bool resources,units,grid;Engine():resources(false),units(false),grid(false){}
 void setResourceLayer(bool on){resources=on;units=false;}
 void toggleUnitLayer(){units=!units;resources=false;}
 bool GetGridMode(){return grid;}void SetGridMode(bool value){grid=value;}}engine;
struct UI {bool yields;UI():yields(false){}void toggleYieldVisibleMode(){yields=!yields;}}ui;
struct DLL {Engine*getEngineIFace(){return &engine;}UI*getInterfaceIFace(){return &ui;}}dll,*gDLL=&dll;
struct cvInternalGlobals {bool m_bResourceLayerOn,enabled,bug;int x,y;
 cvInternalGlobals():m_bResourceLayerOn(false),enabled(true),bug(false),x(40),y(26){}
 void setResourceLayer(bool);bool getResourceLayer()const;
 bool getENABLE_VIEWPORTS(){return enabled;}int getVIEWPORT_SIZE_X(){return x;}int getVIEWPORT_SIZE_Y(){return y;}
 bool bugInitCalled(){return bug;}}GC;
namespace Cy {int calls=0;void call(const char*,const char*){++calls;GC.bug=true;}}
bool rollingIndicatorGuardReady(){return true;}
bool installRollingIndicatorReturn(){return true;}
namespace OffscreenInterfacePath {bool install(){return true;}}
struct World {int x,y;int getGridWidth(){return x;}int getGridHeight(){return y;}}world;
struct CvViewport {World*m_pMap;int m_iXSize,m_iYSize;RollingViewport m_rollingX,m_rollingY;
 CvViewport():m_iXSize(0),m_iYSize(0){}static void configureStartupOptions(){}void clearRollingWork(){}void resizeForMap();};
'''
cpp += function(globals_source, 'void cvInternalGlobals::setResourceLayer(')+'\n'
cpp += function(globals_source, 'bool cvInternalGlobals::getResourceLayer(')+'\n'+resize+'\n'
cpp += 'void control(int eControl){switch(eControl){'+cases+'}}\n'
cpp += 'void leaveScene(){'+layer_calls[0]+'}\nvoid enterScene(){'+layer_calls[1]+'}\n'
cpp += r'''
int main(){
 world.x=300;world.y=200;CvViewport view;view.m_pMap=&world;view.resizeForMap();
 assert(view.m_iXSize==RollingViewport::Width&&view.m_iYSize==RollingViewport::Size&&Cy::calls==1);
 view.resizeForMap();assert(Cy::calls==1);world.x=7;world.y=9;view.resizeForMap();assert(view.m_iXSize==7&&view.m_iYSize==9);
 GC.enabled=false;world.x=300;world.y=200;view.resizeForMap();assert(view.m_iXSize==300&&view.m_iYSize==200);
 control(CONTROL_GRID);control(CONTROL_YIELDS);assert(engine.grid&&ui.yields);
 control(CONTROL_RESOURCE_ALL);assert(GC.getResourceLayer()&&engine.resources&&!engine.units);
 leaveScene();assert(!engine.resources);enterScene();assert(engine.resources);
 control(CONTROL_UNIT_ICONS);assert(!GC.getResourceLayer()&&!engine.resources&&engine.units);
 for(int i=0;i<20;++i){leaveScene();enterScene();assert(engine.units&&!engine.resources&&engine.grid&&ui.yields);}
 control(CONTROL_UNIT_ICONS);assert(!engine.units);control(CONTROL_RESOURCE_ALL);assert(engine.resources);
 control(CONTROL_RESOURCE_ALL);assert(!engine.resources&&!GC.getResourceLayer());
 puts("PASS master early-load viewport, BUG independence, small/full maps, resource/unit exclusion and filter state across scene switches");
}
'''
compile_and_run(cpp, 'DynamicViewportIntegrationTest')
