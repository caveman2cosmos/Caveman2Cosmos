"""Execute the real frame gates before ring admission, with delayed seam work."""
from NativeFixtureTest import ROOT, function, compile_and_run

source = (ROOT/'Sources/CvViewport.cpp').read_text()
body = function(source, 'void CvViewport::updateRollingX(bool fromFrame)')
# Stop at the first camera/residency calculation; all preceding frame gates
# and seam scheduling are production code, not a reimplementation.
prefix = body[:body.index('const CvPlot* const camera = ui->getLookAtPlot();')]
code = r'''
#include <cassert>
#include <cstdio>
#include <algorithm>
typedef unsigned long DWORD;
DWORD tick=1000;DWORD GetTickCount(){return tick;}
struct Win32 {static bool ready;static bool isRenderWindowReady(){return ready;}};
bool Win32::ready=true;
enum RollingViewportMode {ROLLING_OFF,ROLLING_X};
enum {VIEWPORT_MODE_INITIALIZED,VIEWPORT_TRANSFORM_TYPE_WINDOW,NO_PLAYER=-1,INTERFACEMODE_SELECTION};
typedef int PlayerTypes;
RollingViewportMode rollingViewportMode(){return ROLLING_X;}
bool scriptedRollingViewportTest(){return false;}
int rollingTerrainAheadTiles(bool=false){return 2;}
struct CvMap {static bool isSwitchInProgress(){return false;}};
struct CvPlot{};
struct CvPlotPaging {struct TerrainView{};
 template<class... T>static TerrainView measureTerrainView(const T&...){return TerrainView();}
};
struct Player {
 bool isHumanPlayer(){return true;}bool isTurnActive(){return true;}bool isEndTurn(){return false;}
} testPlayer;
#define GET_PLAYER(id) testPlayer
struct CvGame {bool isFinalInitialized()const{return true;}int getActivePlayer()const{return 0;}int getAIAutoPlay(int)const{return 0;}};
struct Globals {
 CvGame game;bool enabled=true;bool viewportsEnabled(){return enabled;}
 bool IsGraphicsInitialized(){return true;}const CvGame& getGame(){return game;}
} GC;
struct CvDLLInterfaceIFaceBase {
 bool focused=false,widget=false,city=false,popup=false;
 bool isCityScreenUp(){return city;}bool isFocused(){return focused;}bool isFocusedWidget(){return widget;}
 bool isDiploOrPopupWaiting(){return popup;}int getInterfaceMode(){return INTERFACEMODE_SELECTION;}
 CvPlot* getLookAtPlot(){return NULL;}
} ui;
struct Engine {bool isGlobeviewUp(){return false;}bool isCameraLocked(){return false;}} engine;
struct DLL {
 bool GetAutorun(){return false;}bool GetWorldBuilderMode(){return false;}
 Engine* getEngineIFace(){return &engine;}CvDLLInterfaceIFaceBase* getInterfaceIFace(){return &ui;}
} dll,*gDLL=&dll;
struct CvViewport {
 bool m_rollingXInProgress=false;int m_mode=VIEWPORT_MODE_INITIALIZED;
 int m_transformType=VIEWPORT_TRANSFORM_TYPE_WINDOW,m_rollingSeamCount=0;
 int m_rollingTerrainLeadX=0,m_rollingTerrainLeadY=0,map=0;int* m_pMap=&map;
 DWORD m_lastRollingFrame=0;int admissions=0,cleanup=0;
 bool usesRollingViewport(){return true;}
 bool pending=false;bool hasPendingAction(){return pending;}
 void finishRollingSeam(const CvPlotPaging::TerrainView&){m_rollingSeamCount=std::max(0,m_rollingSeamCount-12);++cleanup;}
 void updateRollingX(bool fromFrame);
};
'''
code += '\n' + prefix + '\n ++admissions;\n}\n'
code += r'''
int main(){
 CvViewport view;
 Win32::ready=false;view.m_rollingSeamCount=12;view.updateRollingX(true);
 assert(view.cleanup==0&&view.admissions==0&&view.m_rollingSeamCount==12);
 Win32::ready=true;
 view.m_rollingSeamCount=12;view.updateRollingX(true);
 assert(view.cleanup==1&&view.admissions==1); // finish and admit in one frame
 view.m_rollingSeamCount=24;view.updateRollingX(true);
 assert(view.m_rollingSeamCount==12&&view.admissions==2); // background cannot block admission
 view.updateRollingX(true);assert(view.admissions==3);
 ui.widget=true;ui.focused=true;
 view.updateRollingX(true);assert(view.admissions==4); // minimap focus cannot starve residency
 view.updateRollingX(false);assert(view.admissions==4); // preserve fallback focus gate
 ui.widget=ui.focused=false;ui.city=true;
 view.updateRollingX(true);assert(view.admissions==4); // modal/city safety gates remain
 ui.city=false;GC.enabled=false;
 view.updateRollingX(true);assert(view.admissions==4);
 GC.enabled=true;view.pending=true;view.m_rollingSeamCount=24;
 view.updateRollingX(true);assert(view.m_rollingSeamCount==12&&view.admissions==4);
 puts("PASS actual rolling frame gates: visible seams finish before admission, background backlog cannot block admission, minimap/widget focus cannot starve frame updates, fallback/city/disabled gates retained");
}
'''
compile_and_run(code, 'RollingFrameCatchup')
