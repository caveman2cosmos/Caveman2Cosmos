"""Execute production capture/restore against scene teardown and exact UI lists."""
from NativeFixtureTest import ROOT,function,compile_and_run
source=(ROOT/'Sources/CvViewport.cpp').read_text()
state='struct BrowsingSelection'+source.split('struct BrowsingSelection',1)[1].split('} browsingSelection;',1)[0]+'} browsingSelection;'
code=r'''
#include <vector>
#include <algorithm>
#include <cassert>
#include <cstdio>
typedef int PlayerTypes;const int NO_PLAYER=-1;
enum{VIEWPORT_ACTION_STATE_NONE=0,ColoredPlots_DIRTY_BIT,HighlightPlot_DIRTY_BIT};
struct IDInfo {int eOwner,iID;IDInfo(int p=-1,int i=-1):eOwner(p),iID(i){}bool operator==(const IDInfo&b)const{return eOwner==b.eOwner&&iID==b.iID;}};
template<class T>struct CLLNode {T m_data;};
struct CvPlot {int x,y;};
struct Map {CvPlot p[4096];Map(){for(int i=0;i<4096;++i)p[i]={i%64,i/64};}CvPlot* plot(int x,int y){return &p[y*64+x];}} map;
struct CvUnit {
 IDInfo id;CvPlot* location;bool dead=false,entity=true,model=false,visible=true;int reloads=0,group=7;
 CvUnit(int i,int x,int y):id(0,i),location(map.plot(x,y)){}
 int getOwner()const{return id.eOwner;}bool isDead()const{return dead;}CvPlot* plot()const{return location;}
 int getX()const{return location->x;}int getY()const{return location->y;}IDInfo getIDInfo()const{return id;}
 bool getEntity()const{return entity;}static bool isRealEntity(bool e){return e;}
 void reloadEntity(bool force,bool keep){assert(force&&keep);++reloads;entity=true;}
 void setVisible(bool value){visible=value;}
};
CvUnit a(10,40,40),b(11,40,40),c(12,40,40),other(13,5,5);
CvUnit* getUnit(const IDInfo&id){for(CvUnit*u:{&a,&b,&c,&other})if(u->id==id)return u;return 0;}
struct CvGame {int player=0,turn=123,autoplay=0;int getActivePlayer()const{return player;}int getGameTurn()const{return turn;}int getAIAutoPlay(int)const{return autoplay;}};
struct Player {bool human=true,active=true;bool isHumanPlayer()const{return human;}bool isTurnActive()const{return active;}} player;
#define GET_PLAYER(x) ::player
struct CvViewport {
 Map* m_pMap=&map;bool m_rollingXInProgress=false,m_inhibitSelection=false,m_minimapBrowsing=false;int m_state=0;
 bool isInViewport(int x,int y)const{return x<10&&y<10;}
 void captureBrowsingSelection();void restoreBrowsingSelection();void clearBrowsingSelection();
}view,second;
struct Globals {CvGame game;CvViewport* view=&::view;CvGame& getGame(){return game;}CvViewport* getCurrentViewport(){return view;}}GC;
struct UI {
 std::vector<CvUnit*> list;CLLNode<IDInfo> nodes[8];bool city=false;int pre=0,post=0,dirty=0;
 CvUnit* getHeadSelectedUnit(){return list.empty()?0:list.front();}bool getHeadSelectedCity(){return city;}
 CLLNode<IDInfo>* headSelectionListNode(){for(unsigned i=0;i<list.size();++i)nodes[i].m_data=list[i]->id;return list.empty()?0:&nodes[0];}
 CLLNode<IDInfo>* nextSelectionListNode(CLLNode<IDInfo>*n){unsigned i=(unsigned)(n-nodes)+1;return i<list.size()?&nodes[i]:0;}
 void selectionListPreChange(){++pre;}void selectionListPostChange(){++post;}
 void insertIntoSelectionList(CvUnit*u,bool clear,bool toggle,bool group,bool sound,bool minimal){assert(!clear&&!toggle&&!group&&!sound&&minimal);list.push_back(u);}
 void makeSelectionListDirty(){++dirty;}void setDirty(int,bool){}
}ui;
typedef UI CvDLLInterfaceIFaceBase;
struct DLL {UI* getInterfaceIFace(){return &ui;}}dll,*gDLL=&dll;
'''+state+'\n'
for name in ['clearBrowsingSelection','captureBrowsingSelection','restoreBrowsingSelection']:
    code+='\n'+function(source,'void CvViewport::'+name+'(')
code+=r'''
void reset(){view.clearBrowsingSelection();second.clearBrowsingSelection();GC.game=CvGame();GC.view=&view;player=Player();ui=UI();view=CvViewport();a.dead=false;a.entity=true;a.model=false;a.location=map.plot(40,40);c.dead=false;}
void capture(){ui.list={&a,&c};view.captureBrowsingSelection();ui.list.clear();a.entity=false;}
int main(){
 reset();capture();view.restoreBrowsingSelection();
 assert((ui.list==std::vector<CvUnit*>{&a,&c}));assert(ui.pre==1&&ui.post==1&&ui.dirty==1);
 assert(!a.model&&!a.visible&&a.entity&&a.reloads==1&&a.group==7&&b.group==7);
 assert(!browsingSelection.viewport);ui.list.clear();view.restoreBrowsingSelection();assert(ui.list.empty());
 reset();capture();view.m_rollingXInProgress=true;view.restoreBrowsingSelection();assert(ui.list.empty()&&browsingSelection.viewport==&view);
 view.m_rollingXInProgress=false;view.m_inhibitSelection=true;view.restoreBrowsingSelection();assert(ui.list.empty());
 view.m_inhibitSelection=false;view.m_state=8;view.restoreBrowsingSelection();assert(ui.list.empty());
 view.m_state=0;a.location=map.plot(4,4);view.restoreBrowsingSelection();assert(ui.getHeadSelectedUnit()==&a);
 reset();capture();a.dead=true;view.restoreBrowsingSelection();assert(ui.list.empty()&&!browsingSelection.viewport);
 reset();capture();++GC.game.turn;view.restoreBrowsingSelection();assert(ui.list.empty()&&!browsingSelection.viewport);
 reset();capture();GC.game.player=1;view.restoreBrowsingSelection();assert(ui.list.empty()&&!browsingSelection.viewport);
 reset();capture();player.active=false;view.restoreBrowsingSelection();assert(ui.list.empty()&&!browsingSelection.viewport);
 reset();capture();GC.game.autoplay=1;view.restoreBrowsingSelection();assert(ui.list.empty()&&!browsingSelection.viewport);
 reset();capture();ui.list={&other};view.restoreBrowsingSelection();assert(ui.list.size()==1&&ui.list[0]==&other&&!browsingSelection.viewport);
 reset();capture();ui.city=true;view.restoreBrowsingSelection();assert(ui.list.empty()&&ui.city&&!browsingSelection.viewport);
 reset();capture();GC.view=&second;view.restoreBrowsingSelection();assert(ui.list.empty()&&!browsingSelection.viewport);
 reset();capture();view.captureBrowsingSelection();assert(browsingSelection.units.size()==2);view.clearBrowsingSelection();view.restoreBrowsingSelection();assert(ui.list.empty());
 reset();capture();c.dead=true;view.restoreBrowsingSelection();assert(ui.list.size()==1&&ui.list[0]==&a);
 puts("PASS actual viewport selection retention: exact head/subset, no model load/camera for offscreen source, deferred busy transitions, no group mutation, consume once, dead/player/turn/autoplay/map guards, explicit new unit/city wins");
}
'''
compile_and_run(code,'ViewportSelectionRetention')
