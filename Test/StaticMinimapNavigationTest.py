"""Execute production static navigation and its actual completion-state cases."""
from NativeFixtureTest import ROOT, function, compile_and_run

source=(ROOT/'Sources/CvViewport.cpp').read_text()
header=(ROOT/'Sources/CvViewport.h').read_text()
states=header[header.index('enum ViewportDeferredActionState'):header.index('//\tGraphics have')]
process=function(source,'void CvViewport::processActionState()')
admission=process[process.index('\tif (GC.IsGraphicsInitialized()'):process.index('\tPROFILE_EXTRA_FUNC();')]
idle=process[process.index('\tcase VIEWPORT_ACTION_STATE_NONE:'):process.index('\tcase VIEWPORT_ACTION_STATE_LAUNCH_MILITARY_ADVISOR:')]
completion=process[process.index('\tcase VIEWPORT_ACTION_STATE_BRING_INTO_VIEW:'):process.index('\tcase VIEWPORT_ACTION_STATE_LOADING:')]
actual='\n'.join(function(source,s) for s in ('void CvViewport::bringIntoView(', 'bool CvViewport::navigateFromMinimap(', 'void CvViewport::browseToPlot('))
fixture=r'''
#include <cassert>
#include <cstdio>
#include <algorithm>
STATES
enum {VIEWPORT_MODE_INITIALIZED,VIEWPORT_MODE_UNINITIALIZED,VIEWPORT_TRANSFORM_TYPE_WINDOW,VIEWPORT_TRANSFORM_TYPE_SCALE,CAMERALOOKAT_NORMAL,CAMERALOOKAT_IMMEDIATE};
struct IDInfo {int id;IDInfo(int value=-1):id(value){}void reset(){id=-1;}};
struct Point {int x,y;Point(int a=0,int b=0):x(a),y(b){}};
struct CvCity {IDInfo getIDInfo()const{return IDInfo();}int getOwner(){return 0;}bool isInViewport(){return false;}};
CvCity*getCity(IDInfo){return NULL;}
struct CvPlot {
 int x,y;int getX()const{return x;}int getY()const{return y;}
 bool isInViewport()const;Point getPoint()const{return Point(x,y);}
 CvCity*getPlotCity(){return NULL;}
};
struct CvUnit {
 bool dead=false;CvPlot*location=NULL;int getX()const{return location->x;}int getY()const{return location->y;}
 bool isDead()const{return dead;}IDInfo getIDInfo()const{return IDInfo(1);}CvPlot*plot()const{return location;}
} unit;
CvUnit*getUnit(IDInfo id){return id.id==1?&unit:NULL;}
struct UI {
 CvUnit*selected=NULL;CvCity*city=NULL;bool cityScreen=false;Point camera;int clears=0,selects=0;
 void clearSelectionList(){selected=NULL;++clears;}void clearSelectedCities(){city=NULL;}
 CvUnit*getHeadSelectedUnit(){return selected;}CvCity*getHeadSelectedCity(){return city;}
 bool isCityScreenUp(){return cityScreen;}void lookAt(Point point,int){camera=point;}
 void selectUnit(CvUnit*u,bool,bool){selected=u;++selects;}
 void addSelectedCity(CvCity*,bool=false){}void selectCity(CvCity*,bool){}
} ui;
typedef UI CvDLLInterfaceIFaceBase;
struct Engine{bool globe=false;bool isGlobeviewUp(){return globe;}}engine;
struct DLL{bool wb=false;UI*getInterfaceIFace(){return &ui;}Engine*getEngineIFace(){return &engine;}bool GetWorldBuilderMode(){return wb;}}dll,*gDLL=&dll;
struct Map {
 CvPlot plots[80*64];bool wx=false,wy=false;
 Map(){for(int y=0;y<64;++y)for(int x=0;x<80;++x){plots[x+y*80].x=x;plots[x+y*80].y=y;}}
 bool isPlot(int x,int y){return x>=0&&x<80&&y>=0&&y<64;}
 CvPlot*plot(int x,int y){return isPlot(x,y)?&plots[x+y*80]:NULL;}
 bool isWrapX(){return wx;}bool isWrapY(){return wy;}
 int getGridWidth(){return 80;}int getGridHeight(){return 64;}
 void updateFlagSymbolsInternal(bool){}
} world;
struct Win32{static bool ready;static bool isRenderWindowReady(){return ready;}};bool Win32::ready=true;
struct Game {
 bool isFinalInitialized(){return true;}
 int cycles=0,updates=0;
 int getActivePlayer(){return 0;}
 void cycleSelectionGroups(bool,bool,bool,bool,bool){++cycles;}
 void updateSelectionListInternal(int,bool,bool,bool){++updates;}
} game;
struct Globals {
 bool graphics=true,enabled=true;
 bool IsGraphicsInitialized(){return graphics;}bool viewportsEnabled(){return enabled;}
 int getVIEWPORT_FOCUS_BORDER(){return 2;}Game&getGame(){return game;}
}GC;
int range(int x,int lo,int hi){return std::max(lo,std::min(x,hi));}
struct CvViewport {
 Map*m_pMap=&world;int m_mode=VIEWPORT_MODE_INITIALIZED,m_transformType=VIEWPORT_TRANSFORM_TYPE_WINDOW;
 int m_iXOffset=0,m_iYOffset=0,m_iXSize=32,m_iYSize=24;
 ViewportDeferredActionState m_state=VIEWPORT_ACTION_STATE_NONE;
 CvPlot*m_pLookatPlot=NULL;IDInfo m_preservedHeadSelectedUnitId,m_minimapSelectedCity;
 bool m_minimapNavigation=false,m_minimapBrowsing=false,m_inhibitSelection=false;
 bool m_bDisplayCityScreen=false,m_bSelectCity=false,m_bAddSelectedCity=false;
 int m_pendingMinimapX=-1,m_pendingMinimapY=-1,rebuilds=0;
 bool hasPendingAction(){return m_state!=VIEWPORT_ACTION_STATE_NONE;}
 bool isInViewport(int x,int y,int border=0){return x>=m_iXOffset+border&&x<m_iXOffset+m_iXSize-border&&y>=m_iYOffset+border&&y<m_iYOffset+m_iYSize-border;}
 void stopMinimapBrowsing(){m_minimapBrowsing=false;}
 void captureBrowsingSelection(){}void browseToPlot(int,int);
 void setActionState(ViewportDeferredActionState state){m_state=state;}
 void setMapOffset(int x,int y){m_iXOffset=x;m_iYOffset=y;}
 void beforeSwitch(){ui.clearSelectionList();ui.clearSelectedCities();++rebuilds;}
 void afterSwitch(){}
 void bringIntoView(int,int,const CvUnit*=NULL,bool=false,bool=false,bool=false,bool=false);
 bool navigateFromMinimap(int,int);
 void tick(){ADMISSION switch(m_state){IDLE COMPLETION default:assert(false);}}
 void settle(){for(int i=0;i<30&&(hasPendingAction()||m_pendingMinimapX>=0);++i)tick();assert(!hasPendingAction()&&m_pendingMinimapX<0);}
}view;
bool CvPlot::isInViewport()const{return view.isInViewport(x,y);}
ACTUAL
int main(){
 unit.location=world.plot(5,5);ui.selected=&unit;
 assert(view.navigateFromMinimap(10,10));assert(ui.selected==&unit&&view.rebuilds==0&&ui.camera.x==10&&ui.camera.y==10);
 assert(view.navigateFromMinimap(79,63));assert(view.m_minimapNavigation&&view.m_minimapBrowsing);
 Win32::ready=false;view.tick();assert(view.rebuilds==0&&view.hasPendingAction());Win32::ready=true;
 view.settle();assert(view.isInViewport(79,63)&&ui.camera.x==79&&ui.camera.y==63);
 assert(view.m_iXOffset==48&&view.m_iYOffset==40&&view.rebuilds==1);
 assert(game.cycles==0&&game.updates==0&&ui.selects==0&&!view.m_inhibitSelection);
 // Rapid clicks queue the final destination until the current scene settles.
 assert(view.navigateFromMinimap(0,0));assert(view.navigateFromMinimap(75,60));assert(view.navigateFromMinimap(40,32));
 view.settle();assert(view.isInViewport(40,32)&&ui.camera.x==40&&ui.camera.y==32);
 assert(game.cycles==0&&game.updates==0);
 int rebuilds=view.rebuilds;
 assert(!view.navigateFromMinimap(-1,0)&&!view.navigateFromMinimap(80,0));
 GC.enabled=false;assert(!view.navigateFromMinimap(0,0));GC.enabled=true;
 GC.graphics=false;assert(!view.navigateFromMinimap(0,0));GC.graphics=true;
 ui.cityScreen=true;assert(!view.navigateFromMinimap(0,0));ui.cityScreen=false;
 engine.globe=true;assert(!view.navigateFromMinimap(0,0));engine.globe=false;
 dll.wb=true;assert(!view.navigateFromMinimap(0,0));dll.wb=false;
 view.m_transformType=VIEWPORT_TRANSFORM_TYPE_SCALE;assert(!view.navigateFromMinimap(0,0));view.m_transformType=VIEWPORT_TRANSFORM_TYPE_WINDOW;
 assert(view.rebuilds==rebuilds);
 puts("PASS production static minimap navigation: resident camera-only clicks, full scene jumps, canonical corners, no automatic recenter, last queued click wins and readiness guards");
}
'''
fixture=fixture.replace('const CvUnit*=','const CvUnit* =')
compile_and_run(fixture.replace('STATES',states).replace('ADMISSION',admission).replace('IDLE',idle).replace('COMPLETION',completion).replace('ACTUAL',actual),'StaticMinimapNavigation')
