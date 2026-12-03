"""Execute production civic-transition, expulsion, popup and network decision code."""
from NativeFixtureTest import ROOT, function, compile_and_run
import xml.etree.ElementTree as ET

adapter = (ROOT/'Sources/TerritoryIncursions.inl').read_text()
popup = (ROOT/'Sources/CvDLLButtonPopup.cpp').read_text()
player = (ROOT/'Sources/CvPlayer.cpp').read_text()
ai = (ROOT/'Sources/CvPlayerAI.cpp').read_text()
plot = (ROOT/'Sources/CvPlot.cpp').read_text()
network = (ROOT/'Sources/CvMessageData.cpp').read_text()
header = (ROOT/'Sources/CvPlayerAI.h').read_text()
marker = 'if (info.getText()==L"FIXED_BORDER_DECISION")'

code = r'''
#include <string>
#include <vector>
#include <cstdio>
#include <cstdlib>
typedef int TeamTypes; typedef int PlayerTypes; typedef int WarPlanTypes; typedef std::wstring CvWString;
enum {NO_TEAM=-1,NO_PLAYER=-1,MAX_PLAYERS=6,MAX_TEAMS=6,DOMAIN_LAND,DOMAIN_AIR,
 GAMEOPTION_CULTURE_FIXED_BORDERS,BUTTONPOPUP_DECLAREWARMOVE,POPUPSTATE_IMMEDIATE,
 NO_WARPLAN,WARPLAN_ATTACKED_RECENT,WARPLAN_ATTACKED,WARPLAN_PREPARING_LIMITED,WARPLAN_PREPARING_TOTAL,
 WARPLAN_LIMITED,WARPLAN_TOTAL,WARPLAN_DOGPILE};
#define CHECK(x) if(!(x)){printf("FAIL %d: %s\n",__LINE__,#x);exit(1);}
#define PROFILE_FUNC()
#define foreach_(decl,seq) for(size_t ix=0;ix<(seq).size();++ix) for(bool once=true;once;once=false) for(decl=(seq)[ix];once;once=false)
#include "TerritoryIncursions.h"
struct CvArea {};
struct CvPopup {};
struct PopupReturn {int button; int getButtonClicked()const{return button;}};
struct CvPopupInfo {
 CvWString text; int data[2];
 CvPopupInfo(int){data[0]=data[1]=-1;}
 void setText(const wchar_t*s){text=s;} const CvWString&getText()const{return text;}
 void setData1(int n){data[0]=n;} void setData2(int n){data[1]=n;}
 int getData1()const{return data[0];} int getData2()const{return data[1];}
};
struct CvPlayerAI {
 int team; bool alive,npc,human,fixed; bool m_abBorderDecisionPending[MAX_TEAMS];
 std::vector<CvUnit*>army; std::vector<CvPopupInfo*>popups;
 CvPlayerAI():team(0),alive(true),npc(false),human(false),fixed(false){for(int i=0;i<MAX_TEAMS;++i)m_abBorderDecisionPending[i]=false;}
 int getTeam()const{return team;} bool isAlive()const{return alive;} bool isNPC()const{return npc;}
 bool isHumanPlayer()const{return human;} bool hasFixedBorders()const{return fixed;}
 const wchar_t*getCivilizationShortDescription()const{return L"Persia";}
 const std::vector<CvUnit*>&units()const{return army;}
 const std::vector<CvPopupInfo*>&getPopups()const{return popups;}
'''
code += function(header, 'bool AI_isBorderDecisionPending(') + '\n'
code += function(header, 'void AI_setBorderDecisionPending(') + '\n'
code += r'''
} players[MAX_PLAYERS];
#define GET_PLAYER(x) players[x]
struct CvTeamAI {
 int id,plan,declarations; bool allowed,alive,war[MAX_TEAMS],opened[MAX_TEAMS],limited[MAX_TEAMS],friendly[MAX_TEAMS];
 CvTeamAI():id(0),plan(NO_WARPLAN),declarations(0),allowed(true),alive(true){for(int i=0;i<MAX_TEAMS;++i)war[i]=opened[i]=limited[i]=friendly[i]=false;}
 bool isAlive()const{return alive;} bool isAtWar(int t)const{return war[t];}
 bool isFriendlyTerritory(int t)const{return friendly[t];} bool isOpenBorders(int t)const{return opened[t];}
 bool isLimitedBorders(int t)const{return limited[t];} bool canDeclareWar(int)const{return allowed;}
 int AI_getWarPlan(int)const{return plan;} bool AI_isChosenWar(int)const;
 int getSecretaryID()const{for(int i=0;i<MAX_PLAYERS;++i)if(players[i].alive&&players[i].team==id&&players[i].human)return i;
  for(int i=0;i<MAX_PLAYERS;++i)if(players[i].alive&&players[i].team==id)return i;return NO_PLAYER;}
 void declareWar(int t,bool,int);
} teams[MAX_TEAMS];
#define GET_TEAM(x) teams[x]
struct Game {bool enabled,ready;int active;
 Game():enabled(true),ready(true),active(0){} bool isOption(int)const{return enabled;}
 bool isFinalInitialized()const{return ready;}int getActivePlayer()const{return active;}
 void logNetMsgData(const char*,...){}
};
struct Globals {Game game;Game&getGame(){return game;}}GC;
struct CvSelectionGroup {bool isMidMove()const{return false;}const CvUnit*getHeadUnit()const{return NULL;}};
struct CvPlot {
 int team;bool valid;std::vector<CvUnit*>stack;CvPlot(int t):team(t),valid(true){}
 int getTeam()const{return team;}const CvArea*area()const{return NULL;}
 std::vector<CvUnit*>::iterator beginUnits(){return stack.begin();}std::vector<CvUnit*>::iterator endUnits(){return stack.end();}
 bool isValidDomainForLocation(const CvUnit&)const{return valid;}void verifyUnitValidPlot();
};
struct CvUnit {
 int owner,domain,jumps;bool dead,cargo,special,defensive,fight,passage;CvPlot*where;
 CvUnit(int o,CvPlot*p):owner(o),domain(DOMAIN_LAND),jumps(0),dead(false),cargo(false),special(false),defensive(false),fight(true),passage(false),where(p){players[o].army.push_back(this);p->stack.push_back(this);}
 int getTeam()const{return players[owner].team;}int getDomainType()const{return domain;}
 bool isDead()const{return dead;}bool isCargo()const{return cargo;}bool isNPC()const{return players[owner].npc;}
 bool isRivalTerritory()const{return special;}bool alwaysInvisible()const{return false;}bool isHiddenNationality()const{return false;}
 bool isOnlyDefensive()const{return defensive;}bool canFight()const{return fight;}bool isPassage()const{return passage;}
 CvPlot*plot()const{return where;}bool atPlot(const CvPlot*p)const{return where==p;}
 bool isCombat()const{return false;}bool canEnterArea(int t,const CvArea*)const{return TerritoryIncursions::legalPassage(*this,t);}
 CvSelectionGroup*getGroup()const{return NULL;}void joinGroup(void*){}
 bool jumpToNearestValidPlot(bool=true){++jumps;where=NULL;return true;}
};
void CvTeamAI::declareWar(int t,bool,int chosen){CHECK(chosen!=WARPLAN_PREPARING_LIMITED&&chosen!=WARPLAN_PREPARING_TOTAL);
 if(plan==WARPLAN_PREPARING_LIMITED)CHECK(chosen==WARPLAN_LIMITED);
 if(plan==WARPLAN_PREPARING_TOTAL)CHECK(chosen==WARPLAN_TOTAL);
 ++declarations;war[t]=true;teams[t].war[id]=true;
 // The real declaration also validates unit plots after setting war status.
 for(int i=0;i<MAX_PLAYERS;++i)for(size_t j=0;j<players[i].army.size();++j)
  if(players[i].army[j]->where)players[i].army[j]->where->verifyUnitValidPlot();}
struct Interface {
 int queued,recipient;std::vector<int>buttons;CvWString title,body;
 Interface():queued(0),recipient(-1){}
 void addPopup(CvPopupInfo*p,int player){++queued;recipient=player;players[player].popups.push_back(p);}
 void popupSetHeaderString(CvPopup*,const wchar_t*s){title=s;}void popupSetBodyString(CvPopup*,const wchar_t*s){body=s;}
 void popupAddGenericButton(CvPopup*,const wchar_t*,void* = NULL,int id=0){buttons.push_back(id);}
 void popupLaunch(CvPopup*,bool,int){}
}ui;
struct DLL {Interface*getInterfaceIFace(){return &ui;}
 CvWString getText(const char*s,const wchar_t*name=L""){std::string key(s);return CvWString(key.begin(),key.end())+L" "+name;}
}dll,*gDLL=&dll;
struct CvMessageControl {
 int data[5],sent;CvMessageControl():sent(0){}static CvMessageControl&getInstance();
 void sendModNetMessage(int a,int b,int c,int d,int e){++sent;data[0]=a;data[1]=b;data[2]=c;data[3]=d;data[4]=e;}
}messages;
CvMessageControl&CvMessageControl::getInstance(){return messages;}
struct CvEventReporter {static CvEventReporter&getInstance(){static CvEventReporter e;return e;}
 void reportModNetMessage(int,int,int,int,int){CHECK(false);}};
struct CvNetModNetMessage {int m_iData1,m_iData2,m_iData3,m_iData4,m_iData5;
 CvNetModNetMessage(){m_iData1=messages.data[0];m_iData2=messages.data[1];m_iData3=messages.data[2];m_iData4=messages.data[3];m_iData5=messages.data[4];}void Execute();};
'''
code += 'namespace PeaceEnforcement { enum {DecisionMessage=0x50454143}; bool mayEnter(const CvUnit&,int){return false;} void resolve(int,int,bool){CHECK(false);} }\n'
code += function((ROOT/'Sources/CvTeamAI.cpp').read_text(), 'bool CvTeamAI::AI_isChosenWar(') + '\n'
code += 'namespace TerritoryIncursions {\n'
for name in ('enabled', 'fixedTeam', 'legalPassage', 'pendingBorderDecision', 'unauthorizedAt',
             'resolveBorderDecision', 'queueBorderDecision', 'restoreBorderDecisions', 'bordersChanged'):
    code += function(adapter, ('bool ' if name in ('enabled', 'fixedTeam', 'legalPassage', 'pendingBorderDecision', 'unauthorizedAt') else 'void ') + name + '(') + '\n'
code += '}\n' + function(plot, 'void CvPlot::verifyUnitValidPlot(') + '\n'
code += function(network, 'void CvNetModNetMessage::Execute(') + '\n'
code += 'void accept(CvPopupInfo&info,PopupReturn*pPopupReturn){switch(1){case 1:\n' + function(popup, marker) + '\nbreak;}}\n'
code += 'bool show(CvPopup*pPopup,CvPopupInfo&info){\n' + function(popup[popup.index('bool CvDLLButtonPopup::launchDeclareWarMovePopup('):], marker) + '\nreturn false;}\n'
code += r'''
void reset(){for(int i=0;i<MAX_PLAYERS;++i){players[i]=CvPlayerAI();players[i].team=i;teams[i]=CvTeamAI();teams[i].id=i;}GC.game=Game();ui=Interface();messages=CvMessageControl();}
void close(){players[1].fixed=true;TerritoryIncursions::bordersChanged(1);}
int main(){
 // The same team may have multiple players: one human decision covers both armies.
 reset();players[2].team=0;players[0].human=true;CvPlot land(1);CvUnit unit(0,&land),ally(2,&land);
 close();CHECK(ui.queued==1&&ui.recipient==0&&players[0].AI_isBorderDecisionPending(1));
 land.verifyUnitValidPlot();CHECK(!unit.jumps&&!ally.jumps);
 TerritoryIncursions::bordersChanged(1);CHECK(ui.queued==1);
 CvPopupInfo info=*players[0].popups[0];CvPopup popup;CHECK(show(&popup,info));CHECK(ui.buttons.size()==2&&ui.buttons[0]==0&&ui.buttons[1]==1);
 CHECK(ui.title.find(L"Persia")!=CvWString::npos&&ui.body.find(L"Persia")!=CvWString::npos);
 PopupReturn choice;choice.button=0;accept(info,&choice);CHECK(messages.sent==1&&!unit.jumps&&!teams[0].declarations);
 CvNetModNetMessage withdraw;withdraw.Execute();CHECK(unit.jumps==1&&ally.jumps==1&&!teams[0].declarations);
 withdraw.Execute();CHECK(unit.jumps==1);CHECK(!show(&popup,info));
 // War is synchronized, and the declaration's own validation must retain the troops.
 reset();players[0].human=true;CvPlot warLand(1);CvUnit warrior(0,&warLand);close();info=*players[0].popups[0];
 choice.button=1;accept(info,&choice);CHECK(!teams[0].declarations&&!warrior.jumps);
 CvNetModNetMessage war;war.Execute();CHECK(teams[0].declarations==1&&!warrior.jumps&&warrior.where==&warLand);
 war.Execute();CHECK(teams[0].declarations==1);
 // Preparing and ready offensive plans declare; reactive/no plans withdraw.
 int plans[]={NO_WARPLAN,WARPLAN_ATTACKED,WARPLAN_PREPARING_LIMITED,WARPLAN_PREPARING_TOTAL,WARPLAN_LIMITED,WARPLAN_TOTAL,WARPLAN_DOGPILE};
 for(int p=0;p<7;++p){reset();CvPlot aiLand(1);CvUnit aiUnit(0,&aiLand);teams[0].plan=plans[p];close();
  CHECK(!ui.queued);CHECK(teams[0].declarations==(p>=2));CHECK(aiUnit.jumps==(p<2));}
 // Forced peace hides the war button and rechecks permission when the answer arrives.
 reset();players[0].human=true;CvPlot peaceLand(1);CvUnit peaceful(0,&peaceLand);close();info=*players[0].popups[0];teams[0].allowed=false;
 CHECK(show(&popup,info));CHECK(ui.buttons.size()==1);choice.button=1;accept(info,&choice);CvNetModNetMessage peace;peace.Execute();CHECK(peaceful.jumps==1&&!teams[0].declarations);
 reset();CvPlot aiPeace(1);CvUnit blocked(0,&aiPeace);teams[0].plan=WARPLAN_PREPARING_TOTAL;teams[0].allowed=false;close();CHECK(blocked.jumps==1&&!teams[0].declarations);
 // No decision for legal passage, cargo, aircraft, NPCs or units outside host land.
 for(int kind=0;kind<8;++kind){reset();players[0].human=true;CvPlot legalLand(kind==7?2:1);CvUnit legal(0,&legalLand);
  if(kind==0)teams[0].opened[1]=true;if(kind==1){teams[0].limited[1]=true;legal.defensive=true;}
  if(kind==2)teams[0].friendly[1]=true;if(kind==3)legal.special=true;if(kind==4)legal.cargo=true;
  if(kind==5)legal.domain=DOMAIN_AIR;if(kind==6)players[0].npc=true;close();CHECK(!ui.queued&&!legal.jumps&&!teams[0].declarations);}
 // A new treaty or departure while queued cancels the need for either action.
 reset();players[0].human=true;CvPlot treatyLand(1);CvUnit treaty(0,&treatyLand);close();teams[0].opened[1]=true;
 TerritoryIncursions::resolveBorderDecision(0,1,true);CHECK(!treaty.jumps&&!teams[0].declarations);
 reset();players[0].human=true;CvPlot goneLand(1);CvUnit gone(0,&goneLand);close();gone.where=NULL;
 TerritoryIncursions::resolveBorderDecision(0,1,true);CHECK(!teams[0].declarations);
 // Load recovery recreates an omitted displayed MP popup without duplicating saved queued ones.
 reset();players[0].human=true;CvPlot savedLand(1);CvUnit saved(0,&savedLand);close();
 players[0].popups.clear();TerritoryIncursions::restoreBorderDecisions();CHECK(ui.queued==2);
 TerritoryIncursions::restoreBorderDecisions();CHECK(ui.queued==2);savedLand.verifyUnitValidPlot();CHECK(!saved.jumps);
 // A loaded position assigned to AI follows the same war plan policy.
 players[0].human=false;teams[0].plan=WARPLAN_PREPARING_TOTAL;TerritoryIncursions::restoreBorderDecisions();CHECK(teams[0].declarations==1&&!saved.jumps);
 // Losing fixed borders cancels the pending decision, including stale popup answers.
 reset();players[0].human=true;CvPlot revertedLand(1);CvUnit reverted(0,&revertedLand);close();
 players[1].fixed=false;TerritoryIncursions::bordersChanged(1);TerritoryIncursions::resolveBorderDecision(0,1,true);CHECK(!teams[0].declarations&&!reverted.jumps);
 // Closing/dismissing the popup defaults to withdrawal, never an orphaned pending flag.
 reset();players[0].human=true;CvPlot cancelLand(1);CvUnit canceled(0,&cancelLand);close();info=*players[0].popups[0];choice.button=-1;accept(info,&choice);
 CvNetModNetMessage cancel;cancel.Execute();CHECK(canceled.jumps==1&&!players[0].AI_isBorderDecisionPending(1));
 // Option-off and startup must not invent border-change incidents.
 reset();CvPlot startupLand(1);CvUnit initial(0,&startupLand);GC.game.ready=false;close();CHECK(!initial.jumps&&!ui.queued);
 GC.game.ready=true;GC.game.enabled=false;TerritoryIncursions::bordersChanged(1);CHECK(!initial.jumps&&!ui.queued);
 puts("PASS production border-change decisions: human withdrawal/war, team armies, AI plans, forced peace, rights, pending validation, stale/replayed answers and load recovery");
}
'''
compile_and_run(code, 'FixedBorderDecisionTest')

civics = function(player, 'void CvPlayer::setCivics(')
assert civics.index('const bool hadFixedBorders') < civics.index('processCivics(')
assert civics.index('if (hadFixedBorders != TerritoryIncursions::fixedTeam(getTeam()))') > civics.index('processCivics(')
assert 'TerritoryIncursions::bordersChanged(getID());' in civics
assert 'm_abBorderDecisionPending[iTeam] = false' in function(ai, 'void CvPlayerAI::AI_reset(')
assert 'WRAPPER_READ_ARRAY_ALLOW_TRUNCATE(wrapper, "CvPlayerAI", MAX_TEAMS, m_abBorderDecisionPending)' in function(ai, 'void CvPlayerAI::read(')
assert 'WRAPPER_WRITE_ARRAY(wrapper, "CvPlayerAI", MAX_TEAMS, m_abBorderDecisionPending)' in function(ai, 'void CvPlayerAI::write(')
assert 'TerritoryIncursions::restoreBorderDecisions();' in function((ROOT/'Sources/CvGame.cpp').read_text(), 'void CvGame::onFinalInitialized(')
texts = ET.parse(ROOT/'Assets/XML/GameText/TerritoryIncursions_CIV4GameText.xml').getroot()
for element in texts.iter(): element.tag = element.tag.split('}')[-1]
english = {text.findtext('Tag'): text.findtext('English') for text in texts.iter('TEXT')}
assert english['TXT_KEY_FIXED_BORDER_TITLE'] == '%s1 Territory'
assert english['TXT_KEY_FIXED_BORDER_WITHDRAW'] == 'Respect their territory and withdraw'
assert english['TXT_KEY_FIXED_BORDER_WAR'] == 'That’s our territory, declare war'
print('PASS civic transition hook, optional/defaulted saved state, load hook and approved popup text')
