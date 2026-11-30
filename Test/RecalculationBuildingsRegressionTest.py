"""Actual free-building setters and fixed-point driver, including replay order."""
from NativeRegressionTest import ROOT, function, compile_and_run

city=(ROOT/'Sources/CvCity.cpp').read_text('latin1')
game=(ROOT/'Sources/CvGame.cpp').read_text('latin1')
assert 'm_vFreeBuildings.clear()' not in function(city,'void CvCity::clearModifierTotals()')
deferral=function(game,'class RecalculationFreeBuildingDeferral')+';'
guard=function(game,'bool CvGame::isDeferringFreeBuildingGrants()')
setfree=function(city,'void CvCity::setFreeBuilding(')
checkfree=function(city,'void CvCity::checkFreeBuildings()')
fixture=r'''
#include <vector>
#include <map>
#include <algorithm>
#include <cassert>
#include <cstdio>
#include "RecalculationConvergence.h"
using std::find;
#define PROFILE_EXTRA_FUNC()
#define FASSERT_BOUNDS(a,b,c) assert((c)>=(a)&&(c)<(b))
#define FErrorMsg(s) assert(false && s)
#define foreach_(var,items) for(var:items)
typedef unsigned short uint16_t;
typedef int BuildingTypes;
bool deferRecalculationFreeBuildings=false;
struct CvGame {bool recalc;bool isRecalculatingModifiers()const{return recalc;}bool isDeferringFreeBuildingGrants()const;};
struct Team {bool obsolete[4];bool isObsoleteBuilding(int b)const{return obsolete[b];}} team;
#define GET_TEAM(i) team
struct CvCity;
struct Player {std::map<int,int> free;int getFreeBuildingCount(int b)const{auto it=free.find(b);return it==free.end()?0:it->second;}void checkFreeBuildings(CvCity*); } player;
#define GET_PLAYER(i) player
struct Globals {CvGame game;CvGame& getGame(){return game;}int getNumBuildingInfos()const{return 4;}} GC;
struct CvCity {
 std::vector<short> m_vFreeBuildings;
 std::map<short,uint16_t> m_freeAreaBuildingCount;
 bool owned[4],valid[4];int count,effects;bool cascade;
 CvCity():owned{},valid{true,true,true,true},count(0),effects(0),cascade(false){}
 int getOwner()const{return 0;}int getTeam()const{return 0;}
 bool hasBuilding(int b)const{return owned[b];}
 bool isFreeBuilding(short b)const{return find(m_vFreeBuildings.begin(),m_vFreeBuildings.end(),b)!=m_vFreeBuildings.end();}
 bool isValidBuildingLocation(int b)const{return valid[b];}
 int getFreeAreaBuildingCount(int b)const{auto i=m_freeAreaBuildingCount.find(b);return i==m_freeAreaBuildingCount.end()?0:i->second;}
 void changeHasBuilding(int b,bool v){assert(owned[b]!=v);owned[b]=v;count+=v?1:-1;effects+=v?1:-1;if(cascade&&b==3&&!v&&owned[2])setFreeBuilding(2,false);}
 void setFreeBuilding(BuildingTypes,bool);
 void checkFreeBuildings();
};
void Player::checkFreeBuildings(CvCity* c){for(auto p:free)if(p.second)c->setFreeBuilding(p.first,true);}
'''
checks=r'''
struct Network {
 typedef std::vector<int> State;
 std::vector<int> active;bool source;int passes;bool oscillate;
 Network(int n,bool available):active(n,1),source(available),passes(0),oscillate(false){}
 void capture(State& s)const{s=active;}
 void update(){++passes;if(oscillate){active[0]=!active[0];return;}
  // Consumers are visited before producers, the adverse in-game ordering.
  for(size_t i=0;i<active.size();++i)active[i]=(i+1<active.size()?active[i+1]:source);
 }
};
int main(){
 GC.game.recalc=true;
 CvCity manual,freeCity,oldFree,areaCity;
 manual.changeHasBuilding(0,true);
 oldFree.changeHasBuilding(3,true);oldFree.m_vFreeBuildings.push_back(3);
 {
  RecalculationFreeBuildingDeferral defer;
  player.free[0]=1;player.free[1]=1;
  freeCity.setFreeBuilding(0,true);freeCity.setFreeBuilding(1,true);
  oldFree.setFreeBuilding(3,false);
  assert(freeCity.count==0&&freeCity.effects==0&&oldFree.hasBuilding(3));
  // Technology obsolescence is restored before grants are released.
  team.obsolete[1]=true;
  defer.finish();assert(!GC.game.isDeferringFreeBuildingGrants());
  freeCity.checkFreeBuildings();freeCity.checkFreeBuildings();
  assert(freeCity.hasBuilding(0)&&!freeCity.hasBuilding(1));
  assert(freeCity.count==1&&freeCity.effects==1&&freeCity.isFreeBuilding(0));
  manual.checkFreeBuildings();assert(!manual.isFreeBuilding(0));
  oldFree.checkFreeBuildings();assert(!oldFree.hasBuilding(3)&&oldFree.hasBuilding(0)&&oldFree.count==1);
  areaCity.m_freeAreaBuildingCount[2]=1;areaCity.checkFreeBuildings();
  assert(areaCity.hasBuilding(2)&&areaCity.isFreeBuilding(2));
  player.free.clear();freeCity.checkFreeBuildings();manual.checkFreeBuildings();
  assert(!freeCity.hasBuilding(0)&&manual.hasBuilding(0));
  areaCity.m_freeAreaBuildingCount.clear();areaCity.checkFreeBuildings();assert(!areaCity.hasBuilding(2));
 }
 assert(!GC.game.isDeferringFreeBuildingGrants());
 // An obsolete free building removed from the ledger leaves no stale flag.
 oldFree.m_vFreeBuildings.push_back(1);oldFree.checkFreeBuildings();assert(oldFree.m_vFreeBuildings.empty());
 CvCity callback;callback.cascade=true;callback.changeHasBuilding(3,true);callback.changeHasBuilding(2,true);
 callback.m_vFreeBuildings.push_back(3);callback.m_vFreeBuildings.push_back(2);
 callback.checkFreeBuildings();assert(callback.count==0&&callback.m_vFreeBuildings.empty());
 GC.game.recalc=false;CvCity ordinary;ordinary.setFreeBuilding(0,true);assert(ordinary.count==1);
 for(int n=1;n<=64;++n){
  Network broken(n,false);assert(settleRecalculationBuildings(broken));assert(broken.passes==n+1);
  for(int x:broken.active)assert(x==0);
  Network valid(n,true);assert(settleRecalculationBuildings(valid)&&valid.passes==1);
 }
 Network cyclic(1,true);cyclic.oscillate=true;assert(!settleRecalculationBuildings(cyclic)&&cyclic.passes==2);
 puts("PASS deferred global/area grants, obsolete and manual/free preservation, one-time effects, missing ledger cleanup, 64 reversed dependency chains, stable supply and cycle detection");
}
'''
compile_and_run(fixture+deferral+guard+setfree+checkfree+checks,'RecalculationBuildingsRegressionTest')
