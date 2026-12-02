"""Execute the actual x86 native-click adapter and deferred world-target queue."""
from NativeFixtureTest import ROOT, function, compile_and_run
from pathlib import Path
import os, re

header = (ROOT/'Sources/ViewportUnitIndicatorReturn.h').read_text()
signature = bytes(int(x,16) for x in re.findall(r'0x([0-9A-F]{2})', header.split('bytes[] = {',1)[1].split('};',1)[0]))
exe = os.environ.get('C2C_BTS_EXE')
if exe:
    data = Path(exe).read_bytes()
    assert len(signature)==150 and data.count(signature)==1
    print('PASS actual EXE: unique selected-unit indicator click fingerprint', flush=True)

source = (ROOT/'Sources/CvViewport.cpp').read_text()
compile_and_run(r'''
#include "ViewportUnitIndicatorReturn.h"
#include <cassert>
#include <cstdio>
int main(){
 using namespace ViewportUnitIndicatorReturn;
 unsigned char p[ClickSize];for(unsigned int i=0;i<ClickSize;++i)p[i]=signature()[i];
 assert(matches(p));
 for(unsigned int i=0;i<ClickSize;++i){
  if((i>=1&&i<5)||(i>=91&&i<95))continue;
  p[i]^=1;assert(!matches(p));p[i]^=1;
 }
 p[1]^=0x20;assert(!matches(p));p[91]^=0x20;assert(matches(p));
 puts("PASS native click fingerprint: every instruction byte checked; relocated global references must agree");
}
''', 'UnitReturnFingerprint')

code = r'''
#include "ViewportUnitIndicatorReturn.h"
#include <cassert>
#include <cstdio>
#include <cstring>
// Keep x86 fixture failures independent of the host CRT's varargs reporter.
#undef assert
#define assert(condition) do { if (!(condition)) return __LINE__; } while (0)
typedef unsigned char BYTE;typedef unsigned long DWORD;
enum{MAX_PATH=260,VIEWPORT_MODE_INITIALIZED,VIEWPORT_TRANSFORM_TYPE_WINDOW};
DWORD GetEnvironmentVariableA(const char*,char*,unsigned long){return 0;}
struct CvPlot{} plot,otherPlot;
struct CvUnit{
 int x=220,y=80;bool dead=false;CvPlot* location=&::plot;
 bool isDead()const{return dead;}CvPlot* plot()const{return location;}
 int getX()const{return x;}int getY()const{return y;}int getID()const{return 123;}
}unit,other;
struct Map{CvPlot* destination=&::plot;CvPlot* plot(int x,int y){return x==220&&y==80?destination:0;}} map;
struct Game{bool final=true;bool isFinalInitialized(){return final;}};
struct CvViewport{
 int m_mode=VIEWPORT_MODE_INITIALIZED,m_transformType=VIEWPORT_TRANSFORM_TYPE_WINDOW;
 int m_pendingMinimapX=-1,m_pendingMinimapY=-1,m_iXOffset=100,m_iYOffset=20;
 Map* m_pMap=&map;
 bool queueReturnToSelection(const CvUnit*);
}view;
struct Globals{
 bool graphics=true,enabled=true;Game game;
 bool IsGraphicsInitialized(){return graphics;}bool viewportsEnabled(){return enabled;}
 Game& getGame(){return game;}CvViewport* getCurrentViewport(){return &view;}
}GC;
struct UI{CvUnit* selected=&unit;bool city=false;
 CvUnit* getHeadSelectedUnit(){return selected;}bool isCityScreenUp(){return city;}
}ui;
struct Engine{bool globe=false;bool isGlobeviewUp(){return globe;}}engine;
struct DLL{bool wb=false;bool GetWorldBuilderMode(){return wb;}
 UI* getInterfaceIFace(){return &ui;}Engine* getEngineIFace(){return &engine;}
}dll,*gDLL=&dll;
typedef bool (__thiscall *NativeClick)(void*);
typedef bool (__fastcall *IndicatorClick)(void*);
int nativeCalls=0;void* lastNative=0;
bool __fastcall fallback(void* receiver,void*){lastNative=receiver;++nativeCalls;return false;}
IndicatorClick originalIndicatorClick;
'''
code += function(source,'bool CvViewport::queueReturnToSelection(')+'\n'
code += function(source,'bool __fastcall returnFromViewportIndicator(')+'\n'
code += r'''
struct Indicator{BYTE cachedLocalPointAndWidgets[ViewportUnitIndicatorReturn::UnitOffset];const CvUnit* indicated;};
int main(){
 // The real EXE loads the callback from another module. Keep that address
 // opaque here too: devirtualizing a cast between calling-convention types
 // lets the C++ optimizer treat the ABI interoperability test as unreachable.
 void* volatile fallbackAddress=reinterpret_cast<void*>(&fallback);
 originalIndicatorClick=reinterpret_cast<IndicatorClick>(fallbackAddress);
 Indicator icon={};icon.indicated=&unit;
 NativeClick volatile click=reinterpret_cast<NativeClick>(&returnFromViewportIndicator);
 // Call through the actual native thiscall ABI; deliberately stale local
 // point/widget bytes must never determine the world destination.
 memset(icon.cachedLocalPointAndWidgets,0x55,sizeof(icon.cachedLocalPointAndWidgets));
 assert(click(&icon)&&nativeCalls==0);
 assert(view.m_pendingMinimapX==220&&view.m_pendingMinimapY==80);
 assert(ui.selected==&unit&&unit.x==220&&unit.y==80);
 view.m_iXOffset=200;view.m_iYOffset=70;view.m_pendingMinimapX=11;
 assert(click(&icon)&&view.m_pendingMinimapX==220&&view.m_pendingMinimapY==80);
 icon.indicated=&other;assert(!click(&icon)&&nativeCalls==1);
 icon.indicated=0;assert(!click(&icon)&&nativeCalls==2);
 icon.indicated=&unit;ui.selected=0;assert(!click(&icon)&&nativeCalls==3);ui.selected=&unit;
 unit.dead=true;assert(!click(&icon)&&nativeCalls==4);unit.dead=false;
 unit.location=0;assert(!click(&icon)&&nativeCalls==5);unit.location=&plot;
 map.destination=&otherPlot;assert(!click(&icon)&&nativeCalls==6);map.destination=&plot;
 GC.enabled=false;assert(!click(&icon)&&nativeCalls==7);GC.enabled=true;
 GC.graphics=false;assert(!click(&icon)&&nativeCalls==8);GC.graphics=true;
 GC.game.final=false;assert(!click(&icon)&&nativeCalls==9);GC.game.final=true;
 ui.city=true;assert(!click(&icon)&&nativeCalls==10);ui.city=false;
 engine.globe=true;assert(!click(&icon)&&nativeCalls==11);engine.globe=false;
 dll.wb=true;assert(!click(&icon)&&nativeCalls==12);dll.wb=false;
 assert(click(&icon)&&nativeCalls==12&&lastNative==&icon);
 puts("PASS actual x86 indicator return: thiscall adapter, global unit coordinates across viewport origins, deferred last-click target, unchanged selection/orders, native fallback for other indicators and invalid contexts, exact fingerprint with ASLR");
}
'''
compile_and_run(code,'ViewportUnitReturn',architecture='x86')
