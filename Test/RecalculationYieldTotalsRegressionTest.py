"""Actual final yield reconstruction, independent of transient delta history."""
from NativeRegressionTest import ROOT, function, compile_and_run

method=function((ROOT/'Sources/CvCity.cpp').read_text('latin1'),'void CvCity::recalculateYieldTotals()')
fixture=r'''
#include <vector>
#include <cassert>
#include <cstdio>
#define PROFILE_EXTRA_FUNC()
#define foreach_(var,items) for(var:items)
typedef int EventTypes;typedef int BuildingTypes;typedef int YieldTypes;typedef int VoteSourceTypes;typedef int ReligionTypes;typedef int BonusTypes;typedef int SpecialistTypes;typedef int CorporationTypes;
const int NUM_YIELD_TYPES=3,NO_EVENT=-1,NO_RELIGION=-1;
struct BuildingYieldChange {int eBuilding,eYield,iChange;};
struct CvEventInfo {
 bool local;int values[4][3];
 bool isCityEffect()const{return local;}bool isOtherPlayerCityEffect()const{return false;}
 int getNumBuildingYieldChanges()const{return 1;}
 int getBuildingYieldChange(int b,int y)const{return values[b][y];}
};
struct CvBuildingInfo {
 int yields[3],pop[3],bonus[3],vicinity[3],religion;
 int getReligionType()const{return religion;}
 int getYieldChange(int y)const{return yields[y];}int getYieldPerPopChange(int y)const{return pop[y];}
 int getBonusYieldChanges(int b,int y)const{return b==0?bonus[y]:0;}
 int getVicinityBonusYieldChanges(int b,int y)const{return b==0?vicinity[y]:0;}
};
struct Vote {int getReligionYield(int y)const{return y==2?1:0;}};
struct Specialist {int getYieldChange(int y)const{return y==1?0:1;}};
struct Game {int getVoteSourceReligion(int)const{return 0;}bool isDiploVote(int)const{return true;}};
struct CvPlayer {
 bool loyal;int percent[3];
 const void* getEventOccured(int)const{return this;}
 bool isLoyalMember(int)const{return loyal;}
 int getSpecialistYieldPercentChanges(int,int y)const{return percent[y];}
} player;
#define GET_PLAYER(i) player
struct Team {bool tech;int getBuildingYieldTechChange(int y,int b)const{return tech&&b==0?25*(y+1):0;}} team;
#define GET_TEAM(i) team
struct Globals {
 CvEventInfo events[2];CvBuildingInfo buildings[4];Game game;Vote vote;Specialist specialist;
 int getNumBuildingInfos()const{return 4;}int getNumEventInfos()const{return 2;}
 int getNumVoteSourceInfos()const{return 1;}int getNumBonusInfos()const{return 2;}
 int getNumSpecialistInfos()const{return 1;}int getNumCorporationInfos()const{return 1;}
 const CvEventInfo& getEventInfo(int i)const{return events[i];}
 const CvBuildingInfo& getBuildingInfo(int i)const{return buildings[i];}
 const Vote& getVoteSourceInfo(int)const{return vote;}
 const Specialist& getSpecialistInfo(int)const{return specialist;}
 const Game& getGame()const{return game;}
} GC;
struct CvCity {
 std::vector<int> m_aEventsOccured;
 std::vector<BuildingYieldChange> m_aBuildingYieldChange;
 int m_buildingExtraYield100[3],m_aiBaseYieldPerPopRate[3],m_aiExtraSpecialistYield[3],m_aiCorporationYield[3],m_aiExtraYield[3];
 bool active[4],available,nearby,m_pabHadVicinityBonus[2],m_pabHadRawVicinityBonus[2];int invalidations;
 CvCity():active{true,false,false,false},available(true),nearby(true),m_pabHadVicinityBonus{},m_pabHadRawVicinityBonus{},invalidations(0){m_aEventsOccured.push_back(0);}
 int getOwner()const{return 0;}int getTeam()const{return 0;}bool isHasReligion(int)const{return true;}
 std::vector<int> getHasBuildings()const{return {0,1,2};}
 bool hasFullyActiveBuilding(int b)const{return active[b];}
 bool hasBonus(int b)const{return b==0&&available;}
 bool hasVicinityBonus(int b)const{return b==0&&nearby;}
 bool hasRawVicinityBonus(int b)const{return b==0&&nearby;}
 int specialistCount(int)const{return 3;}
 int getExtraSpecialistYield(int y,int)const{return y==0?3:y==2?6:0;}
 int getCorporationYieldByCorporation(int y,int)const{return 2+y;}
 void onYieldChange(){++invalidations;}
 int modifier(int b,int y)const{for(auto v:m_aBuildingYieldChange)if(v.eBuilding==b&&v.eYield==y)return v.iChange;return 0;}
 void recalculateYieldTotals();
};
'''
checks=r'''
int main(){
 GC.events[0].local=true;GC.events[0].values[0][0]=1;GC.events[0].values[1][0]=2;
 GC.events[1].local=false;GC.events[1].values[0][1]=2;GC.events[1].values[3][2]=4;
 GC.buildings[0]={{2,3,4},{1,0,2},{2,0,1},{3,0,0},0};
 GC.buildings[1]={{100,100,100},{10,10,10},{0,0,0},{0,0,0},-1};
 GC.buildings[2]={{50,50,50},{0,0,0},{0,0,0},{0,0,0},-1};
 GC.buildings[3].religion=-1;
 player.loyal=true;player.percent[0]=150;player.percent[1]=-50;team.tech=true;
 CvCity city;city.m_aBuildingYieldChange.push_back({0,0,-900});
 city.recalculateYieldTotals();
 assert(city.m_pabHadVicinityBonus[0]&&city.m_pabHadRawVicinityBonus[0]);
 assert(!city.m_pabHadVicinityBonus[1]&&!city.m_pabHadRawVicinityBonus[1]);
 assert(city.modifier(0,0)==6&&city.modifier(0,1)==2&&city.modifier(0,2)==2);
 assert(city.modifier(1,0)==2&&city.modifier(3,2)==4);
 assert(city.m_buildingExtraYield100[0]==825&&city.m_buildingExtraYield100[1]==550&&city.m_buildingExtraYield100[2]==675);
 assert(city.m_aiBaseYieldPerPopRate[0]==1&&city.m_aiBaseYieldPerPopRate[2]==2);
 assert(city.m_aiExtraYield[0]==11&&city.m_aiExtraYield[1]==3&&city.m_aiExtraYield[2]==13);
 city.recalculateYieldTotals();assert(city.m_buildingExtraYield100[0]==825&&city.modifier(0,0)==6);
 city.available=false;city.recalculateYieldTotals();assert(city.modifier(0,0)==1&&city.modifier(0,2)==1);
 assert(city.m_buildingExtraYield100[0]==325&&city.m_buildingExtraYield100[2]==575);
 team.tech=false;player.loyal=false;city.recalculateYieldTotals();assert(city.m_buildingExtraYield100[0]==300&&city.m_buildingExtraYield100[2]==400);
 city.active[0]=false;city.nearby=false;city.recalculateYieldTotals();assert(city.m_buildingExtraYield100[0]==0&&city.m_aiBaseYieldPerPopRate[0]==0);
 assert(city.modifier(0,0)==1&&city.modifier(0,1)==2&&city.modifier(0,2)==0);
 assert(city.invalidations==5&&!city.m_pabHadVicinityBonus[0]&&!city.m_pabHadRawVicinityBonus[0]);
 puts("PASS final yield reconstruction: city/global events, vote religion, bonuses/vicinity, fractional technology, disabled buildings, specialists, corporations and repeated rebuilds");
}
'''
compile_and_run(fixture+method+checks,'RecalculationYieldTotalsRegressionTest')
