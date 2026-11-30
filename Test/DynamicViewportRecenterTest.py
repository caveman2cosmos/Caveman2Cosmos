"""Execute production selection dispatch: resident centering keeps the scene."""
from NativeFixtureTest import ROOT,function,compile_and_run
source=(ROOT/'Sources/CvViewport.cpp').read_text()
code=r'''
#include <cassert>
#include <cstdio>
enum {NO_PLAYER=-1,VIEWPORT_MODE_UNINITIALIZED,VIEWPORT_MODE_INITIALIZED,
 VIEWPORT_TRANSFORM_TYPE_WINDOW,VIEWPORT_TRANSFORM_TYPE_SCALE,
 VIEWPORT_ACTION_STATE_NONE,VIEWPORT_ACTION_STATE_BRING_INTO_VIEW,VIEWPORT_ACTION_STATE_SET_LOOKAT};
struct IDInfo {int id;IDInfo():id(-1){}void reset(){id=-1;}};
struct CvPlot {} cell;
struct CvUnit {bool dead;bool isDead()const{return dead;}IDInfo getIDInfo()const{IDInfo id;id.id=7;return id;}};
struct World {CvPlot*plot(int x,int y){return x>=0&&x<144&&y>=0&&y<96?&cell:NULL;}} world;
struct UI {int clears;UI():clears(0){}void clearSelectionList(){++clears;}void clearSelectedCities(){++clears;}} ui;
struct DLL {UI*getInterfaceIFace(){return &ui;}} dll,*gDLL=&dll;
struct Globals {int getVIEWPORT_FOCUS_BORDER(){return 2;}}GC;
struct CvViewport;
const CvViewport*pendingLoadedViewport=NULL;
struct CvViewport {
 World*m_pMap;int m_autoplayCameraPlayer,m_mode,m_transformType,state;
 bool m_boundaryRebase,m_rebasePreload,m_minimapNavigation,m_inhibitSelection,browsing;
 bool m_bDisplayCityScreen,m_bSelectCity,m_bAddSelectedCity;
 IDInfo m_minimapSelectedCity,m_preservedHeadSelectedUnitId;CvPlot*m_pLookatPlot;
 CvViewport():m_pMap(&world),m_autoplayCameraPlayer(0),m_mode(VIEWPORT_MODE_INITIALIZED),
  m_transformType(VIEWPORT_TRANSFORM_TYPE_WINDOW),state(VIEWPORT_ACTION_STATE_NONE),
  m_boundaryRebase(false),m_rebasePreload(false),m_minimapNavigation(false),m_inhibitSelection(false),browsing(true),
  m_bDisplayCityScreen(false),m_bSelectCity(false),m_bAddSelectedCity(false),m_pLookatPlot(NULL){}
 bool isInViewport(int x,int y,int border=0){return x>=75+border&&x<115-border&&y>=30+border&&y<56-border;}
 void stopMinimapBrowsing(){browsing=false;}
 void setActionState(int value){state=value;}
 void bringIntoView(int,int,const CvUnit*,bool,bool,bool,bool);
};
'''+function(source,'void CvViewport::bringIntoView(')+r'''
void check(CvViewport&v,int x,int y,bool force,bool city,bool select,int expected){
 int before=ui.clears;CvUnit unit;unit.dead=false;
 v.bringIntoView(x,y,&unit,force,city,select,false);
 assert(v.state==expected&&v.m_pLookatPlot==&cell&&v.m_preservedHeadSelectedUnitId.id==7);
 assert(!v.browsing&&!v.m_minimapNavigation&&!v.m_boundaryRebase);
 assert(ui.clears-before==(expected==VIEWPORT_ACTION_STATE_BRING_INTO_VIEW?2:0));
}
int main(){
 CvViewport v;
 check(v,95,43,true,false,false,VIEWPORT_ACTION_STATE_SET_LOOKAT);
 // Even the last resident row/column is handled by dynamic scrolling.
 check(v,75,30,true,false,false,VIEWPORT_ACTION_STATE_SET_LOOKAT);
 check(v,114,55,false,false,false,VIEWPORT_ACTION_STATE_SET_LOOKAT);
 check(v,130,70,true,false,false,VIEWPORT_ACTION_STATE_BRING_INTO_VIEW);
 v.m_mode=VIEWPORT_MODE_UNINITIALIZED;
 check(v,95,43,false,false,false,VIEWPORT_ACTION_STATE_BRING_INTO_VIEW);
 v.m_mode=VIEWPORT_MODE_INITIALIZED;pendingLoadedViewport=&v;
 check(v,95,43,false,false,false,VIEWPORT_ACTION_STATE_BRING_INTO_VIEW);
 pendingLoadedViewport=NULL;v.m_transformType=VIEWPORT_TRANSFORM_TYPE_SCALE;
 check(v,95,43,true,false,false,VIEWPORT_ACTION_STATE_BRING_INTO_VIEW);
 v.m_transformType=VIEWPORT_TRANSFORM_TYPE_WINDOW;
 check(v,75,30,true,true,false,VIEWPORT_ACTION_STATE_BRING_INTO_VIEW);
 check(v,114,55,true,false,true,VIEWPORT_ACTION_STATE_BRING_INTO_VIEW);
 check(v,95,43,true,true,false,VIEWPORT_ACTION_STATE_SET_LOOKAT);
 v.state=VIEWPORT_ACTION_STATE_NONE;v.bringIntoView(-1,-1,NULL,true,false,false,false);
 assert(v.state==VIEWPORT_ACTION_STATE_NONE);
 puts("PASS production resident/edge selection retains scene; offscreen, loading, initial scene, advisor and locked city-area transitions rebuild when required");
}
'''
compile_and_run(code,'DynamicViewportRecenterTest')
