"""Run actual native route warning and popup branches without the game engine."""
from NativeFixtureTest import ROOT,function,compile_and_run

adapter=(ROOT/'Sources/TerritoryIncursions.inl').read_text()
popup=(ROOT/'Sources/CvDLLButtonPopup.cpp').read_text(encoding='latin1')
marker='if (info.getText().find(L"TERRITORY_INCURSION\\n")==0)'
callback=function(popup,marker)
launch=function(popup[popup.index('bool CvDLLButtonPopup::launchDeclareWarMovePopup('):],marker)
ui=(ROOT/'Sources/CvGameInterface.cpp').read_text()
warningBranch=function(ui,'if (iData2==MISSION_MOVE_TO)')
assert 'const CvSelectionGroup* selected=pHeadSelectedUnit->getGroup();' in ui
assert 'const CvSelectionGroup* selected=gDLL->getInterfaceIFace()->getSelectionList();' not in ui
fixture=r'''
#include <string>
#include <vector>
#include <cstdio>
#include <cstdlib>
typedef int TeamTypes;typedef int PlayerTypes;typedef std::wstring CvWString;
enum{MAX_PLAYERS=4,MOVE_TRESPASS_CONFIRMED=0x40000,BUTTONPOPUP_DECLAREWARMOVE=4,
 POPUPSTATE_IMMEDIATE,GAMEMESSAGE_PUSH_MISSION,MISSION_MOVE_TO};
#define CHECK(x) if(!(x)){printf("FAIL %d: %s\n",__LINE__,#x);exit(1);}
#define foreach_(decl,seq) for(size_t ix=0;ix<(seq).size();++ix) for(bool once=true;once;once=false) for(decl=(seq)[ix];once;once=false)
class CvSelectionGroup;
class CvPlot{public:int owner,x;bool revealed;CvPlot(int o,int xx):owner(o),x(xx),revealed(true){}
 bool isRevealed(int team,bool)const{return team>=0&&revealed;}bool isOwned()const{return owner>=0;}
 int getOwner()const{return owner;}int getX()const{return x;}int getY()const{return 8;}};
class CvUnit{public:CvSelectionGroup*group;CvSelectionGroup*getGroup()const{return group;}int id,owner;CvUnit():id(37),owner(0){}int getID()const{return id;}int getOwner()const{return owner;}};
struct CvPath{std::vector<CvPlot*>nodes;struct const_iterator{const CvPath*p;size_t i;
 const_iterator(const CvPath*v,size_t n):p(v),i(n){}const_iterator&operator++(){++i;return *this;}
 bool operator!=(const const_iterator&b)const{return i!=b.i;}CvPlot*plot()const{return p->nodes[i];}};
 const_iterator begin()const{return const_iterator(this,0);}const_iterator end()const{return const_iterator(this,nodes.size());}};
class CvSelectionGroup{public:int team;bool human,reachable;CvUnit*head;CvPlot*origin;CvPath path;std::vector<const CvUnit*>selection;
 CvSelectionGroup():team(0),human(true),reachable(true){}bool isHuman()const{return human;}int getTeam()const{return team;}
 CvPlot*plot()const{return origin;}bool generatePath(const CvPlot*,const CvPlot*,int,bool)const{return reachable;}
 const CvPath&getPath()const{return path;}const std::vector<const CvUnit*>&units()const{return selection;}
 CvUnit*getHeadUnit()const{return head;}};
struct Player{std::wstring name;const wchar_t*getCivilizationShortDescription()const{return name.c_str();}}players[4];
#define GET_PLAYER(x) players[x]
class CvPopupInfo{public:int data[3],flags;bool shift;CvWString text;
 CvPopupInfo(int):flags(0),shift(false){}void setText(const wchar_t*p){text=p;}const CvWString&getText()const{return text;}
 void setData1(int n){data[0]=n;}void setData2(int n){data[1]=n;}void setData3(int n){data[2]=n;}
 int getData1()const{return data[0];}int getData2()const{return data[1];}int getData3()const{return data[2];}
 void setFlags(int n){flags=n;}int getFlags()const{return flags;}void setOption1(bool b){shift=b;}bool getOption1()const{return shift;}};
struct CvPopup{};
struct PopupReturn{int button;int getButtonClicked()const{return button;}};
struct Interface{CvPopupInfo*queued;CvUnit*selected;std::wstring body;int buttons,launches;
 Interface():queued(NULL),selected(NULL),buttons(0),launches(0){}
 void addPopup(CvPopupInfo*p){if(queued)delete queued;queued=p;}
 CvUnit*getHeadSelectedUnit(){return selected;}
 void popupSetBodyString(CvPopup*,const wchar_t*p){body=p;}
 void popupAddGenericButton(CvPopup*,const wchar_t*,void* = NULL,int=0){++buttons;}
 void popupLaunch(CvPopup*,bool,int){++launches;}
}interfaceObject;
struct DLL{CvWString getText(const char*,const wchar_t*name=L""){return CvWString(L"WARNING ")+name;}Interface*getInterfaceIFace(){return &interfaceObject;}}dllObject,*gDLL=&dllObject;
struct Game{int moves,lastFlags;bool shift;Game():moves(0){}int getActivePlayer()const{return 0;}
 void selectionListGameNetMessageInternal(int,int,int,int,int f,bool,bool s,bool){++moves;lastFlags=f;shift=s;}};
struct Map{const CvPlot*destination;CvPlot*plot(int,int){return const_cast<CvPlot*>(destination);}}mapObject;
struct Globals{Map&getMap(){return mapObject;}Game game;Game&getGame(){return game;}}GC;
namespace TerritoryIncursions{bool on=true,legal[4]={false};bool enabled(){return on;}
 bool intruderAt(const CvUnit&,const CvPlot&p){return p.owner>0&&!legal[p.owner];}}
'''
fixture+='namespace TerritoryIncursions {\n'+function(adapter,'bool warnMove(')+'\n}\n'
fixture+='int missionsIssued=0;void issueMove(CvUnit*pHeadSelectedUnit,const CvPlot*destination,int iFlags,bool bShift){mapObject.destination=destination;const int iData2=MISSION_MOVE_TO,iData3=destination->getX(),iData4=destination->getY();'+warningBranch+'++missionsIssued;}\n'
fixture+='void accept(CvPopupInfo&info,PopupReturn*pPopupReturn){switch(1){case 1:\n'+callback+'\nbreak;}}\n'
fixture+='bool show(CvPopup*pPopup,CvPopupInfo&info){\n'+launch+'\nreturn false;}\n'
fixture+=r'''
int main(){
 players[1].name=L"Persia";players[2].name=L"Rome";
 CvPlot origin(0,1),middle(1,2),destination(2,3);CvUnit unit;CvSelectionGroup group;
 unit.group=&group;group.origin=&origin;group.head=&unit;group.selection.push_back(&unit);
 group.path.nodes.push_back(&origin);group.path.nodes.push_back(&middle);group.path.nodes.push_back(&destination);
 // The engine selection-list pseudo group has NO_TEAM. The production
 // movement caller must resolve the real unit group for fog and river paths.
 CvSelectionGroup pseudo=group;pseudo.team=-1;
 CHECK(!TerritoryIncursions::warnMove(pseudo,destination,16,true));
 issueMove(&unit,&destination,16,true);CHECK(missionsIssued==0&&interfaceObject.queued);
 CvPopupInfo&info=*interfaceObject.queued;
 CHECK(info.getText().find(L"Persia, Rome")!=CvWString::npos);
 CHECK(info.getData1()==37&&info.getData2()==3&&info.getData3()==8);
 CHECK((info.getFlags()&MOVE_TRESPASS_CONFIRMED)&&info.getOption1());
 CHECK(GC.game.moves==0); // Drawing the warning never sends a mission or declares war.
 CvPopup popup;CHECK(show(&popup,info));CHECK(interfaceObject.body.find(L"WARNING")==0);
 CHECK(interfaceObject.body.find(L"TERRITORY_INCURSION")==CvWString::npos);
 CHECK(interfaceObject.buttons==2&&interfaceObject.launches==1);
 interfaceObject.selected=&unit;PopupReturn answer;answer.button=1;accept(info,&answer);CHECK(!GC.game.moves);
 answer.button=0;accept(info,&answer);CHECK(GC.game.moves==1&&GC.game.shift);
 CHECK(GC.game.lastFlags==(16|MOVE_TRESPASS_CONFIRMED));
 unit.id=38;accept(info,&answer);CHECK(GC.game.moves==1);unit.id=37;
 unit.owner=1;accept(info,&answer);CHECK(GC.game.moves==1);unit.owner=0;
 CHECK(!TerritoryIncursions::warnMove(group,destination,MOVE_TRESPASS_CONFIRMED,false));
 TerritoryIncursions::on=false;CHECK(!TerritoryIncursions::warnMove(group,destination,0,false));TerritoryIncursions::on=true;
 group.reachable=false;CHECK(!TerritoryIncursions::warnMove(group,destination,0,false));group.reachable=true;
 TerritoryIncursions::legal[1]=TerritoryIncursions::legal[2]=true;CHECK(!TerritoryIncursions::warnMove(group,destination,0,false));
 TerritoryIncursions::legal[1]=TerritoryIncursions::legal[2]=false;
 middle.revealed=destination.revealed=false;CHECK(!TerritoryIncursions::warnMove(group,destination,0,false));
 puts("PASS actual route warning and native popup: intermediate countries, yes/no, no war message, stale selection, flags, shift, option/permission/fog guards");
}
'''
compile_and_run(fixture,'TerritoryIncursionUI')
