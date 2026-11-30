"""Actual manual cycle integration plus presentation-only round policy."""
from NativeFixtureTest import ROOT,function,compile_and_run
source=(ROOT/'Sources/CvGameInterface.cpp').read_text()
code=r'''
#include <algorithm>
#include <cassert>
#include <cstdio>
#include "ViewportUnitCycle.h"
template<class T> struct CLLNode {T m_data;};
struct CvSelectionGroup;
struct CvUnit {int owner=0,moves=2;CvSelectionGroup* group=NULL;int getOwner(){return owner;}int getGroupID();CvSelectionGroup* getGroup(){return group;}};
struct CvSelectionGroup {int id,x,y=10;bool ready=true;CvUnit unit;CvSelectionGroup(){unit.group=this;}int getID(){return id;}int getX(){return x;}int getY(){return y;}bool readyToSelect(){return ready;}CvUnit* getHeadUnit(){return &unit;}};
int CvUnit::getGroupID(){return group->id;}
struct Iface {CvUnit* selected=NULL;int pans=0;CvUnit* getHeadSelectedUnit(){return selected;}void selectUnit(CvUnit*u,bool){selected=u;}void lookAtSelectionPlot(){++pans;}} iface;
struct DLL {Iface* getInterfaceIFace(){return &iface;}} dll,*gDLL=&dll;
struct CvViewport {int x=0,requests=0;bool pending=false,inhibit=false,busy=false;CvUnit* requested=NULL;bool hasPendingAction(){return pending;}bool isSelectionInhibitted(){return inhibit;}bool isRollingGraphicsBusy(){return busy;}bool isInViewport(int a,int){return a>=x&&a<x+40;}
 void bringIntoViewForEvent(int,int,CvUnit*u){++requests;requested=u;pending=true;}
 void complete(int origin){x=origin;pending=false;iface.selected=requested;requested=NULL;}
};
struct Map {int type=0;int getType(){return type;}};
struct Globals {bool enabled=true;CvViewport view;Map map;struct Clock{int getGameTurn(){return 1;}}clock;Clock& getGame(){return clock;}bool viewportsEnabled(){return enabled;}CvViewport* getCurrentViewport(){return &view;}Map& getMap(){return map;}} GC;
struct CvPlayer {CvSelectionGroup groups[4];CLLNode<int> nodes[4];bool idle=false,forced=false,autoUnit=false;
 CvPlayer(){for(int i=0;i<4;++i){groups[i].id=i+1;groups[i].x=i<2?10+i*5:70+(i-2)*5;nodes[i].m_data=i+1;}}
 bool hasIdleCity(){return idle;}bool isForcedCityCycle(){return forced;}bool hasAutoUnit(){return autoUnit;}
 CLLNode<int>* headGroupCycleNode(){return nodes;}CLLNode<int>* nextGroupCycleNode(CLLNode<int>*n){int i=int(n-nodes)+1;return i<4?nodes+i:NULL;}
 CvSelectionGroup* getSelectionGroup(int id){return id>0&&id<=4?groups+id-1:NULL;}
} player;
#define GET_PLAYER(id) ::player
struct CvMessageControl {int autos=0;static CvMessageControl& getInstance(){static CvMessageControl value;return value;}void sendAutoMoves(){++autos;}};
struct CvGame {int turn=1,owner=0;mutable int ordinary=0;int getActivePlayer()const{return owner;}int getGameTurn()const{return turn;}void cycleSelectionGroups()const{++ordinary;}void cycleViewportSelectionGroups()const;};
namespace ViewportUnitCycle {Round& state(){static Round value;return value;}}
'''
code+='\n'+function(source,'void CvGame::cycleViewportSelectionGroups() const')
code+=r'''
void reset(){ViewportUnitCycle::state().reset();GC.enabled=true;GC.view=CvViewport();iface.selected=&player.groups[0].unit;iface.pans=0;player.idle=player.forced=player.autoUnit=false;for(int i=0;i<4;++i){player.groups[i].ready=true;player.groups[i].unit.moves=2;}CvMessageControl::getInstance().autos=0;}
int main(){
 reset();{CvGame game;GC.view.busy=true;game.cycleViewportSelectionGroups();
  assert(!GC.view.requests&&iface.selected==&player.groups[0].unit);
  GC.view.busy=false;game.cycleViewportSelectionGroups();assert(iface.selected==&player.groups[1].unit);
 }
 reset();{CvGame game;player.autoUnit=true;
  game.cycleViewportSelectionGroups();assert(iface.selected==&player.groups[1].unit&&!GC.view.requests);
  game.cycleViewportSelectionGroups();assert(GC.view.requested==&player.groups[2].unit&&GC.view.requests==1);
  game.cycleViewportSelectionGroups();assert(GC.view.requests==1); // Pending switch cannot consume another candidate.
  GC.view.complete(60);game.cycleViewportSelectionGroups();assert(iface.selected==&player.groups[3].unit&&GC.view.requests==1);
  game.cycleViewportSelectionGroups();assert(iface.selected==&player.groups[2].unit&&CvMessageControl::getInstance().autos==1);
  game.cycleViewportSelectionGroups();assert(GC.view.requested==&player.groups[0].unit);GC.view.complete(0);
  game.cycleViewportSelectionGroups();assert(iface.selected==&player.groups[1].unit);
  for(int i=0;i<4;++i)assert(player.groups[i].ready&&player.groups[i].unit.moves==2);
 }
 reset();{CvGame game;player.groups[1].ready=false;game.cycleViewportSelectionGroups();assert(GC.view.requested==&player.groups[2].unit);}
 reset();{CvGame game;GC.enabled=false;game.cycleViewportSelectionGroups();assert(game.ordinary==1);}
 reset();{CvGame game;player.idle=player.forced=true;game.cycleViewportSelectionGroups();assert(!GC.view.requests&&iface.selected==&player.groups[0].unit);}
 reset();{CvGame game;GC.view.inhibit=true;game.cycleViewportSelectionGroups();assert(!GC.view.requests&&iface.selected==&player.groups[0].unit);}
 reset();{CvGame game;iface.selected=NULL;game.cycleViewportSelectionGroups();assert(iface.selected==&player.groups[0].unit);}
 reset();{CvGame game;for(int i=1;i<4;++i)player.groups[i].ready=false;game.cycleViewportSelectionGroups();assert(iface.selected==&player.groups[0].unit&&!GC.view.requests);}
 reset();{CvGame game;for(int i=0;i<4;++i)player.groups[i].ready=false;game.cycleViewportSelectionGroups();assert(game.ordinary==1);}
 {ViewportUnitCycle::Round round;std::vector<ViewportUnitCycle::Candidate> c;c.push_back(ViewportUnitCycle::Candidate(2,true));c.push_back(ViewportUnitCycle::Candidate(3,false));bool wrap;
  assert(round.choose(0,1,0,1,c,wrap)==2&&!wrap);
  assert(round.choose(0,1,0,2,c,wrap)==3&&!wrap);
  assert(round.choose(0,2,0,1,c,wrap)==2&&!wrap); // New turn resets the round.
  assert(round.choose(1,2,0,1,c,wrap)==2&&!wrap); // New player resets the round.
  assert(round.choose(1,2,1,1,c,wrap)==2&&!wrap); // Parallel map resets it.
  round.reset();assert(round.choose(1,2,1,1,c,wrap)==2&&!wrap); // Load/reset starts cleanly.
  c.insert(c.begin(),ViewportUnitCycle::Candidate(99,true));assert(round.choose(1,2,1,2,c,wrap)==99&&!wrap); // Newly ready groups stay eligible.
 }
 puts("PASS: actual W integration: local groups first, next viewport, no repeated pending switch, complete rounds, readiness and movement unchanged, automatic fallback, player/turn/map/load reset");
}
'''
compile_and_run(code,'ViewportUnitCycle')
