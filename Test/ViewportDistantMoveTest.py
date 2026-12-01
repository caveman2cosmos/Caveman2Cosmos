"""Execute the real movement-order dispatch with an offscreen selected source."""
from NativeFixtureTest import ROOT, function, compile_and_run

source = (ROOT/'Sources/CvGameInterface.cpp').read_text(encoding='latin1')
body = function(source, 'void CvGame::selectionListMove(')
fixture = r'''
#include <cassert>
#include <cstdio>
#include <vector>
#define PROFILE_EXTRA_FUNC()
#define foreach_(item, range) for (item : range)
typedef int TeamTypes;
const int NO_TEAM=-1, BUTTONPOPUP_DECLAREWARMOVE=1;
const int GAMEMESSAGE_PUSH_MISSION=2, MISSION_MOVE_TO=3;
struct CvPlot {int x,y,team;int getX()const{return x;}int getY()const{return y;}
 int getTeam()const{return team;}};
struct BridgeTarget {bool click(CvPlot*){return false;}} riverBridgeTarget;
struct CvUnit {int owner,x,y,rival;int getOwner()const{return owner;}
 TeamTypes getDeclareWarMove(CvPlot*)const{return rival;}} unit={0,8,8,NO_TEAM};
struct CvPopupInfo {int team,x,y;bool shift;
 CvPopupInfo(int){}void setData1(int v){team=v;}void setData2(int v){x=v;}
 void setData3(int v){y=v;}void setOption1(bool v){shift=v;}void setOption2(bool){}};
struct UI {CvUnit* head=&unit;std::vector<const CvUnit*> list{&unit};int groups=0,popups=0;
 CvUnit* getHeadSelectedUnit(){return head;}UI* getSelectionList(){return this;}
 const std::vector<const CvUnit*>& units(){return list;}
 void selectGroup(CvUnit*,bool,bool,bool){++groups;}
 void addPopup(CvPopupInfo* p){assert(p->x==118&&p->y==67);++popups;delete p;}} ui;
struct DLL {UI* getInterfaceIFace(){return &ui;}} dll,*gDLL=&dll;
struct Viewport {bool browsing=true;int stops=0;
 void stopMinimapBrowsing(){browsing=false;++stops;}} view;
struct Globals {Viewport* getCurrentViewport(){return &view;}} GC;
bool getBugOptionBOOL(const char*,bool value,const char*){return value;}
struct Mission {int count=0,x=0,y=0;bool shift=false,inViewport=true;} mission;
struct CvGame {int getActivePlayer()const{return 0;}
 void selectionListMove(CvPlot*,bool,bool,bool)const;
 void selectionListGameNetMessageInternal(int message,int type,int x,int y,int flags,
   bool alt,bool shift,bool viewport)const {
  assert(message==GAMEMESSAGE_PUSH_MISSION&&type==MISSION_MOVE_TO&&!flags&&!alt);
  ++mission.count;mission.x=x;mission.y=y;mission.shift=shift;mission.inViewport=viewport;
 }} game;
BODY
int main(){
 // Source remains selected far outside the destination viewport. Target is
 // canonical (118,67), not a recycled renderer slot such as (17,9).
 CvPlot target={118,67,NO_TEAM};
 game.selectionListMove(&target,false,false,false);
 assert(mission.count==1&&mission.x==118&&mission.y==67&&!mission.inViewport&&!mission.shift);
 assert(!view.browsing&&view.stops==1&&ui.head==&unit&&unit.x==8&&unit.y==8&&ui.groups==0);
 view.browsing=true;game.selectionListMove(&target,false,true,false);
 assert(mission.count==2&&mission.shift&&!mission.inViewport&&ui.head==&unit);
 // The viewport case must still respect the normal war confirmation.
 view.browsing=true;unit.rival=2;target.team=2;
 game.selectionListMove(&target,false,false,false);
 assert(ui.popups==1&&mission.count==2&&view.browsing);
 unit.rival=NO_TEAM;ui.head=NULL;game.selectionListMove(&target,false,false,false);
 ui.head=&unit;unit.owner=1;game.selectionListMove(&target,false,false,false);
 assert(mission.count==2&&view.browsing);
 puts("PASS production distant movement dispatch: canonical destination, same offscreen source, Shift queue, browsing ends on order only, war/selection/ownership guards");
}
'''
compile_and_run(fixture.replace('BODY', body), 'viewport_distant_move')
