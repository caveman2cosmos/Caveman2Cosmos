"""Execute production layer-control snippets against the native exclusivity policy."""
from NativeFixtureTest import ROOT, function, compile_and_run
mapping=(ROOT/'Sources/CvMap.cpp').read_text()
before=function(mapping,'void CvMap::beforeSwitch()')
before=before[before.index('\t// The native call'):before.index('\n\tfor (int i = 0; i < MAX_PLAYERS;')]
after=function(mapping,'void CvMap::afterSwitch()')
after=after[after.rindex('\tif (GC.getResourceLayer())'):after.index('\n\tgetCurrentViewport()->setActionState')]
control=function((ROOT/'Sources/CvGameInterface.cpp').read_text(),'void CvGame::doControl(').split('case CONTROL_UNIT_ICONS:',1)[1]
control=control[control.index('{')+1:control.index('break;')]
code=r'''
#include <cassert>
#include <cstdio>
enum {GlobeLayer_DIRTY_BIT};
struct Engine {
 bool resources,units; int calls;
 Engine():resources(false),units(false),calls(0){}
 void setResourceLayer(bool value){resources=value;units=false;++calls;}
 void toggleUnitLayer(){units=!units;resources=false;}
} engine;
struct UI {int dirty;UI():dirty(0){} void setDirty(int,bool){++dirty;}} ui;
struct DLL {Engine*getEngineIFace(){return &engine;}UI*getInterfaceIFace(){return &ui;}} dll,*gDLL=&dll;
struct Globals {
 bool resources;Globals():resources(false){}
 bool getResourceLayer(){return resources;}
 void setResourceLayer(bool value){resources=value;engine.setResourceLayer(value);}
} GC;
void before(){BEFORE}
void after(){AFTER}
void toggleUnits(){CONTROL}
int main(){
 // Resource mode survives the native scene teardown/rebuild.
 GC.setResourceLayer(true);before();assert(GC.resources&&!engine.resources);
 after();assert(GC.resources&&engine.resources&&!engine.units);
 // Turning units on must clear the flag used by later rebuilds.
 toggleUnits();assert(!GC.resources&&!engine.resources&&engine.units);
 int calls=engine.calls;
 for(int i=0;i<4;++i){before();after();assert(engine.units&&!engine.resources&&!GC.resources);}
 assert(engine.calls==calls);
 toggleUnits();assert(!engine.units&&!engine.resources&&!GC.resources);
 before();after();assert(!engine.units&&!engine.resources);
 GC.setResourceLayer(true);assert(engine.resources&&!engine.units);
 assert(ui.dirty==6);
 puts("PASS production layer controls: resource/unit/off modes, repeated scene switches, exclusive state and indicator refresh");
}
'''
compile_and_run(code.replace('BEFORE',before).replace('AFTER',after).replace('CONTROL',control),'StaticViewportLayerState')
