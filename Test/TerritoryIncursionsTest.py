"""Actual native access, territorial defense, AI and saved-episode policy, no game."""
from pathlib import Path
import xml.etree.ElementTree as ET
from NativeFixtureTest import ROOT, function, compile_and_run

adapter=(ROOT/'Sources/TerritoryIncursions.inl').read_text()
unit=(ROOT/'Sources/CvUnit.cpp').read_text(encoding='latin1')
utils=(ROOT/'Sources/CvGameCoreUtils.cpp').read_text(encoding='latin1')
fixture=r'''
#include <vector>
#include <cstdio>
#include <cstdlib>
#include <algorithm>
typedef int TeamTypes; typedef int PlayerTypes;
struct CvArea {};
enum{NO_TEAM=-1,NO_PLAYER=-1,MAX_PLAYERS=4,DOMAIN_LAND,DOMAIN_SEA,DOMAIN_AIR,
 GAMEOPTION_CULTURE_FIXED_BORDERS,MISSION_MOVE_TO,MOVE_DIRECT_ATTACK,PUF_canDefend,NO_WARPLAN};
#include "TerritoryIncursions.h"
#define CHECK(x) if(!(x)){printf("FAIL line %d: %s\n",__LINE__,#x);exit(1);}
#define FASSERT_NOT_NEGATIVE(x)
#define foreach_(decl,seq) for(size_t ix=0;ix<(seq).size();++ix) for(bool once=true;once;once=false) for(decl=(seq)[ix];once;once=false)
namespace MoveCheck{enum{Attack=1};}
struct CvTeamAI{int declarations;bool sneak;bool alive,war[4],opened[4],limited[4],friendly[4];
 CvTeamAI():declarations(0),sneak(true),alive(true){for(int i=0;i<4;++i)war[i]=opened[i]=limited[i]=friendly[i]=false;}
 bool AI_isSneakAttackReady(int)const{return sneak;}bool canDeclareWar(int)const{return true;}
 void declareWar(int t,bool,int){++declarations;war[t]=true;}
 bool isAlive()const{return alive;}bool isFriendlyTerritory(int t)const{return friendly[t];}
 bool isAtWar(int t)const{return war[t];}bool isOpenBorders(int t)const{return opened[t];}
 bool isLimitedBorders(int t)const{return limited[t];}} teams[4];
#define GET_TEAM(x) teams[x]
struct Game{bool on,ready;Game():on(true),ready(true){}bool isOption(int)const{return on;}
 bool isFinalInitialized()const{return ready;}int getGameSpeedType()const{return 0;}};
struct Speed{int percent;Speed():percent(100){}int getHammerCostPercent()const{return percent;}};
struct Globals{Game game;Speed speed;Game&getGame(){return game;}Speed&getGameSpeedInfo(int){return speed;}}GC;
struct CvPlayerAI{
 int team;bool alive,fixed,npc;int invalidations;
 TerritoryIncursions::State m_territoryIncursions[4];std::vector<const CvUnit*>army;
 CvPlayerAI():team(0),alive(true),fixed(false),npc(false),invalidations(0){}
 int getTeam()const{return team;}int getID()const;bool isAlive()const{return alive;}
 bool hasFixedBorders()const{return fixed;}bool isNPC()const{return npc;}
 const std::vector<const CvUnit*>&units()const{return army;}
 void AI_invalidateAttitudeCache(int){++invalidations;}
 int AI_getTrespassAttitude(int)const;void AI_updateTerritoryIncursions(bool);
} players[4];
int CvPlayerAI::getID()const{return int(this-players);}
#define GET_PLAYER(x) players[x]
struct CvPlot{
 int owner;bool city,cityImprovement,visible,revealed;int defenders;std::vector<const CvUnit*>stack;std::vector<CvPlot*>neighbors;
 CvPlot(int o=-1):owner(o),city(false),cityImprovement(false),visible(true),revealed(true),defenders(2){}
 const CvArea*area()const{return NULL;}
 int getOwner()const{return owner;}bool isOwned()const{return owner>=0;}int getTeam()const{return owner<0?-1:players[owner].team;}
 bool isCity(bool improvements=false)const{return city||(improvements&&cityImprovement);}bool isVisible(int,bool)const{return visible;}
 int plotCount(int,int,int,void*,int)const{return defenders;}
 const std::vector<const CvUnit*>&units()const{return stack;}
 const std::vector<CvPlot*>&adjacent()const{return neighbors;}
 int getX()const{return owner+1;}int getY()const{return 0;}
};
struct CvSelectionGroup{
 CvUnit*head;int size,missions;bool reachable;CvPlot*end;
 bool AI_isDeclareWar(const CvPlot*)const{return true;}
 CvUnit*getHeadUnit()const{return head;}
 int getTeam()const;bool canEnterArea(int,const CvArea*,bool)const;
 bool groupDeclareWar(const CvPlot*,bool=false);
 CvSelectionGroup():size(1),missions(0),reachable(true),end(NULL){}
 int getNumUnits()const{return size;}
 bool generatePath(const CvPlot*,CvPlot*p,int,bool,int*t,int){*t=1;end=p;return reachable;}
 CvPlot*getPathEndTurnPlot()const{return end;}
 void pushMission(int,int,int,int){++missions;}
};
struct CvUnit{
 int owner,domain;bool dead,cargo,rival,invisible,hidden,defensive,fight,passage,human,movable,attacking;
 CvPlot*where;CvSelectionGroup*group;
 CvUnit(int o=0):owner(o),domain(DOMAIN_LAND),dead(false),cargo(false),rival(false),invisible(false),hidden(false),
 defensive(false),fight(true),passage(false),human(false),movable(true),attacking(true),where(NULL),group(NULL){}
 int getOwner()const{return owner;}int getTeam()const{return players[owner].team;}
 int getDomainType()const{return domain;}bool isDead()const{return dead;}bool isCargo()const{return cargo;}
 bool isNPC()const{return players[owner].npc;}bool isRivalTerritory()const{return rival;}
 bool alwaysInvisible()const{return invisible;}bool isHiddenNationality()const{return hidden;}
 bool isOnlyDefensive()const{return defensive;}bool canFight()const{return fight;}bool isPassage()const{return passage;}
 bool isEnemy(int t,const CvPlot* =NULL,const CvUnit* =NULL)const{return t>=0&&teams[getTeam()].war[t];}
 bool isInvisible(int,bool)const{return invisible;}bool isBlendIntoCity()const{return false;}
 bool isHuman()const{return human;}bool canMove()const{return movable;}bool canAttack()const{return attacking;}
 bool isAssassin()const{return false;}CvPlot*plot()const{return where;}CvSelectionGroup*getGroup()const{return group;}
 bool canEnterPlot(CvPlot*p,int)const{return !TerritoryIncursions::requiresWar(*this,*p);}
 bool canCoexistWithTeam(int t)const{return invisible||t==getTeam();}
 bool canCoexistWithAttacker(const CvUnit&,bool=false,bool=false)const;
 bool canUnitCoexistWithArrivingUnit(const CvUnit&)const{return false;}
 int getCombatOwner(int,const CvPlot*)const{return owner;}
 bool canEnterTerritory(int,bool=false)const;
};
bool alwaysHostile(const CvUnit&a,const CvUnit&b){return a.hidden||b.hidden;}
bool atWar(int a,int b){return teams[a].war[b];}
bool isPotentialEnemy(int a,int b){return atWar(a,b);}
struct CvUnitAI: CvUnit{int odds;CvUnitAI(int o=0):CvUnit(o),odds(75){}
 int AI_attackOdds(CvPlot*,bool){return odds;}};
'''
fixture+='namespace PeaceEnforcement { bool mayEnter(const CvUnit&,int){return false;} bool hostile(const CvUnit&,const CvUnit&,const CvPlot&){return false;} }\n'
names=('enabled','fixedTeam','legalPassage','relaxedEntry','intruderAt','targetFor',
       'canDefendAgainst','requiresWar','localTarget','mayLeaveGarrison','localDefense')
fixture+='\nnamespace TerritoryIncursions {\n'+'\n'.join(function(adapter,'bool '+n+'(') for n in names)+'\n}\n'
fixture+=function(unit,'bool CvUnit::canEnterTerritory(')+'\n'
fixture+='int CvSelectionGroup::getTeam()const{return head->getTeam();}\n'
fixture+='bool CvSelectionGroup::canEnterArea(int t,const CvArea*,bool ignore)const{return head->canEnterTerritory(t,ignore);}\n'
fixture+=function((ROOT/'Sources/CvSelectionGroup.cpp').read_text(encoding='latin1'),'bool CvSelectionGroup::groupDeclareWar(')+'\n'
fixture+=function(unit,'bool CvUnit::canCoexistWithAttacker(')+'\n'
fixture+=function(utils,'bool PUF_isEnemy(')+'\n'
fixture+=function(utils,'bool PUF_isPotentialEnemy(')+'\n'
fixture+=function(adapter,'int CvPlayerAI::AI_getTrespassAttitude(')+'\n'
fixture+=function(adapter,'void CvPlayerAI::AI_updateTerritoryIncursions(')+'\n'
fixture+=r'''
int main(){
 for(int i=0;i<4;++i)players[i].team=i;
 CvPlot home(0),foreign(1),outside,third(2);CvSelectionGroup group;CvUnitAI visitor(0),host(1);
 visitor.where=&home;visitor.group=&group;host.where=&foreign;host.group=&group;
 foreign.stack.push_back(&visitor);players[0].army.push_back(&visitor);
 // Game option off and fixed civics preserve classic access.
 GC.game.on=false;CHECK(!visitor.canEnterTerritory(1));CHECK(!TerritoryIncursions::intruderAt(visitor,foreign));
 GC.game.on=true;players[1].fixed=true;CHECK(!visitor.canEnterTerritory(1));
 players[1].fixed=false;CHECK(visitor.canEnterTerritory(1));CHECK(!visitor.canEnterTerritory(1,true));
 CHECK(TerritoryIncursions::intruderAt(visitor,foreign));CHECK(!TerritoryIncursions::intruderAt(visitor,home));
 // Open/limited/friendly access and special legal passage never become trespassing.
 teams[0].opened[1]=true;CHECK(!TerritoryIncursions::intruderAt(visitor,foreign));teams[0].opened[1]=false;
 teams[0].limited[1]=true;visitor.fight=false;CHECK(!TerritoryIncursions::intruderAt(visitor,foreign));
 visitor.fight=true;CHECK(TerritoryIncursions::intruderAt(visitor,foreign));teams[0].limited[1]=false;
 visitor.rival=true;CHECK(!TerritoryIncursions::intruderAt(visitor,foreign));visitor.rival=false;
 visitor.hidden=true;CHECK(!TerritoryIncursions::intruderAt(visitor,foreign));visitor.hidden=false;
 visitor.invisible=true;CHECK(!TerritoryIncursions::intruderAt(visitor,foreign));visitor.invisible=false;
 visitor.cargo=true;CHECK(!TerritoryIncursions::intruderAt(visitor,foreign));visitor.cargo=false;
 visitor.domain=DOMAIN_AIR;CHECK(!TerritoryIncursions::intruderAt(visitor,foreign));visitor.domain=DOMAIN_LAND;
 // Owner attacks, intruder defends; no reciprocal right or third-party license.
 visitor.where=&foreign;
 CHECK(TerritoryIncursions::canDefendAgainst(host,visitor));CHECK(!TerritoryIncursions::canDefendAgainst(visitor,host));
 CHECK(!visitor.canCoexistWithAttacker(host));CHECK(host.canCoexistWithAttacker(visitor));
 CHECK(PUF_isEnemy(&visitor,1,0,&host));CHECK(!PUF_isEnemy(&host,0,0,&visitor));
 CHECK(PUF_isPotentialEnemy(&visitor,1,0,&host));CHECK(!PUF_isPotentialEnemy(&host,0,0,&visitor));
 CHECK(!visitor.isEnemy(1)&&!host.isEnemy(0)); // Global war status is untouched.
 CvUnitAI thirdUnit(2);CHECK(!TerritoryIncursions::canDefendAgainst(thirdUnit,visitor));
 visitor.where=&outside;CHECK(!TerritoryIncursions::canDefendAgainst(host,visitor));visitor.where=&foreign;
 // Civilians share the same target/capture eligibility; host civilians stay protected.
 visitor.fight=false;CHECK(TerritoryIncursions::canDefendAgainst(host,visitor));visitor.fight=true;
 foreign.stack.push_back(&host);CHECK(TerritoryIncursions::requiresWar(visitor,foreign));foreign.stack.pop_back();
 foreign.city=true;CHECK(TerritoryIncursions::requiresWar(visitor,foreign));foreign.city=false;
 CHECK(!TerritoryIncursions::requiresWar(visitor,foreign));
 // Cities/forts remain protected under either civic, even when unseen.
 for(int fixed=0;fixed<2;++fixed){
  players[1].fixed=fixed!=0;
  for(int realCity=0;realCity<2;++realCity){
   foreign.city=realCity!=0;foreign.cityImprovement=!realCity;foreign.visible=false;
   CHECK(TerritoryIncursions::requiresWar(visitor,foreign));
   CHECK(!visitor.canEnterPlot(&foreign,0));
   teams[0].opened[1]=true;CHECK(!TerritoryIncursions::requiresWar(visitor,foreign));teams[0].opened[1]=false;
   teams[0].friendly[1]=true;CHECK(!TerritoryIncursions::requiresWar(visitor,foreign));teams[0].friendly[1]=false;
   teams[0].war[1]=true;CHECK(!TerritoryIncursions::requiresWar(visitor,foreign));teams[0].war[1]=false;
   teams[0].limited[1]=true;CHECK(TerritoryIncursions::requiresWar(visitor,foreign));
   visitor.fight=false;CHECK(!TerritoryIncursions::requiresWar(visitor,foreign));visitor.fight=true;teams[0].limited[1]=false;
   visitor.invisible=true;CHECK(!TerritoryIncursions::requiresWar(visitor,foreign));visitor.invisible=false;
   CHECK(!TerritoryIncursions::requiresWar(host,foreign));
   foreign.city=false;foreign.cityImprovement=false;
  }
 }
 GC.game.on=true;players[1].fixed=false;foreign.visible=true;
 CHECK(!TerritoryIncursions::requiresWar(visitor,outside));
 CHECK(!TerritoryIncursions::requiresWar(visitor,foreign));
 // AI may enter a human host's empty land/sea territory, but never its city/units.
 CvUnitAI aiVisitor(2);CvPlot humanLand(0);CvUnit humanHost(0);humanHost.human=true;
 CHECK(!aiVisitor.isHuman());CHECK(aiVisitor.canEnterTerritory(0));
 // Even a war-ready group uses peaceful passage on an empty human tile.
 group.head=&aiVisitor;CHECK(!group.groupDeclareWar(&humanLand));CHECK(teams[2].declarations==0);
 CHECK(TerritoryIncursions::intruderAt(aiVisitor,humanLand));
 CHECK(!TerritoryIncursions::requiresWar(aiVisitor,humanLand));
 humanLand.stack.push_back(&humanHost);CHECK(TerritoryIncursions::requiresWar(aiVisitor,humanLand));humanLand.stack.clear();
 humanLand.city=true;CHECK(TerritoryIncursions::requiresWar(aiVisitor,humanLand));
 teams[2].sneak=false;group.groupDeclareWar(&humanLand);CHECK(teams[2].declarations==0);
 teams[2].sneak=true;group.groupDeclareWar(&humanLand);CHECK(teams[2].declarations==1);
 teams[2].war[0]=false;teams[2].declarations=0;humanLand.city=false;
 players[0].fixed=true;CHECK(!aiVisitor.canEnterTerritory(0));
 // Classic declaration remains available when a fixed border blocks a war-ready AI.
 group.groupDeclareWar(&humanLand);CHECK(teams[2].declarations==1);teams[2].war[0]=false;players[0].fixed=false;
 aiVisitor.domain=DOMAIN_SEA;CHECK(aiVisitor.canEnterTerritory(0));aiVisitor.domain=DOMAIN_LAND;
 aiVisitor.where=&humanLand;CHECK(TerritoryIncursions::canDefendAgainst(humanHost,aiVisitor));
 aiVisitor.where=&outside;CHECK(!TerritoryIncursions::canDefendAgainst(humanHost,aiVisitor));
 GC.game.on=false;CHECK(!aiVisitor.canEnterTerritory(0));GC.game.on=true;
 // Local AI: visible adjacent targets, favorable odds, same-turn reach and spare defenders.
 CvPlot base(1);base.neighbors.push_back(&foreign);host.where=&base;
 CHECK(TerritoryIncursions::localDefense(host));CHECK(group.missions==1);
 host.odds=64;CHECK(!TerritoryIncursions::localDefense(host));host.odds=75;
 group.reachable=false;CHECK(!TerritoryIncursions::localDefense(host));group.reachable=true;
 foreign.visible=false;CHECK(!TerritoryIncursions::localDefense(host));foreign.visible=true;
 base.city=true;base.defenders=1;CHECK(!TerritoryIncursions::localDefense(host));
 base.defenders=2;CHECK(TerritoryIncursions::localDefense(host));base.city=false;
 host.human=true;CHECK(!TerritoryIncursions::localDefense(host));host.human=false;
 // Actual player integration: one episode for an entire stack, immediate attitude.
 players[0].AI_updateTerritoryIncursions(false);CHECK(players[1].AI_getTrespassAttitude(0)==-1);
 CvUnit extra(0);extra.where=&foreign;players[0].army.push_back(&extra);
 players[0].AI_updateTerritoryIncursions(false);CHECK(players[1].AI_getTrespassAttitude(0)==-1);
 for(int i=0;i<5;++i)players[0].AI_updateTerritoryIncursions(true);
 CHECK(players[1].AI_getTrespassAttitude(0)==-2);
 visitor.where=&outside;players[0].AI_updateTerritoryIncursions(false);CHECK(players[1].AI_getTrespassAttitude(0)==-2);
 extra.where=&outside;players[0].AI_updateTerritoryIncursions(false);
 visitor.where=&foreign;players[0].AI_updateTerritoryIncursions(false);CHECK(players[1].AI_getTrespassAttitude(0)==-3);
 // Saved state survives reload without a duplicate entry; legacy absent field defaults zero.
 int saved[4];players[0].m_territoryIncursions[1].store(saved);
 TerritoryIncursions::State restored;restored.load(saved);restored.observe(true,false,5,20);CHECK(restored.penalty==3);
 int legacy[4]={0};restored.load(legacy);CHECK(restored.penalty==0&&!restored.active);
 // State-machine properties, including large/slow game speeds and exact decay boundaries.
 int checks=0;
 for(int speed=25;speed<=2000;speed+=25){
  int stay=(5*speed+99)/100,decay=(20*speed+99)/100;
  TerritoryIncursions::State state;state.observe(true,false,stay,decay);CHECK(state.penalty==1);
  for(int t=1;t<stay;++t){state.observe(true,true,stay,decay);CHECK(state.penalty==1);++checks;}
  state.observe(true,true,stay,decay);CHECK(state.penalty==2);
  for(int t=0;t<stay*8;++t)state.observe(true,true,stay,decay);CHECK(state.penalty==4);
  state.observe(false,false,stay,decay);
  for(int t=1;t<decay;++t){state.observe(false,true,stay,decay);CHECK(state.penalty==4);++checks;}
  state.observe(false,true,stay,decay);CHECK(state.penalty==3);
  for(int t=0;t<decay*3;++t)state.observe(false,true,stay,decay);CHECK(state.penalty==0);
 }
 printf("PASS actual access/defender/civilian/AI/history functions; %d timed state checks; saved/legacy defaults\n",checks);
}
'''
compile_and_run(fixture,'TerritoryIncursions')

# Check integration points, translated messages and paired optional save fields.
player=(ROOT/'Sources/CvPlayerAI.cpp').read_text(encoding='latin1')
assert player.count('#include "TerritoryIncursions.inl"')==1
assert 'AI_updateTerritoryIncursions(true);' in function(player,'void CvPlayerAI::AI_doTurnPre(')
assert 'AI_getTrespassAttitude(ePlayer)' in function(player,'int CvPlayerAI::AI_getAttitudeVal(')
assert 'MAX_PLAYERS*4, territoryIncursionState' in function(player,'void CvPlayerAI::read(')
assert 'MAX_PLAYERS*4, territoryIncursionState' in function(player,'void CvPlayerAI::write(')
assert 'TerritoryIncursions::requiresWar' in function(unit,'bool CvUnit::canEnterPlot(')
assert 'TerritoryIncursions::requiresWar' in function(unit,'TeamTypes CvUnit::getDeclareWarMove(')
assert 'AI_updateTerritoryIncursions(false)' in function(unit,'void CvUnit::setXY(')
assert 'TerritoryIncursions' not in function(unit,'bool CvUnit::isEnemy(')
assert 'TerritoryIncursions' not in function(unit,'bool CvUnit::isPotentialEnemy(')
popup=(ROOT/'Sources/CvDLLButtonPopup.cpp').read_text(encoding='latin1')
assert 'TERRITORY_INCURSION\\n' in popup and 'substr(20)' in popup
assert 'MOVE_TRESPASS_CONFIRMED' in adapter and 'CvPath::const_iterator' in adapter
assert 'if (intruderAt(*unit,*next)' in adapter
text=ET.parse(ROOT/'Assets/XML/GameText/TerritoryIncursions_CIV4GameText.xml').getroot()
for e in text.iter():e.tag=e.tag.split('}')[-1]
assert len(list(text.iter('TEXT')))==6
for e in text.iter('TEXT'):assert e.findtext('English') and e.findtext('Polish')
print('PASS source integration, no global war/enemy changes, route warning, optional save field and bilingual text')
