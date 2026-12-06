#define WIN32_LEAN_AND_MEAN

#include <cassert>
#include <cstdio>
#include <cstdlib>
#include <cstddef>
#include <algorithm>
#include <map>
#include <vector>
typedef int PlayerTypes;typedef int TeamTypes;typedef int BonusTypes;typedef int ImprovementTypes;
enum {NO_PLAYER=-1,NO_BONUS=-1,NO_IMPROVEMENT=-1,MAX_PLAYERS=51};
#define AI_PERF_SCOPE(name) ((void)0)
#define PROFILE_FUNC() ((void)0)
#include "OwnedPlotIndex.h"
struct CvArea {int id;};static CvArea areas[3];
struct CvPlot {
 char prefix[211];char owner;short type,terrain,feature,bonus,improvement,additional;
 int index,areaID;bool connected,valid,success,secondaryTrade;char suffix[336];
 int getOwner()const{return owner;}
 int getImprovementType()const{return improvement;}
 const CvArea* area()const{return &areas[areaID];}
 int getNonObsoleteBonusType(int team)const;
 bool hasAnyMapResource(int team,bool obsolete)const;
 bool isMapResourceImproved(int candidate,int team,bool obsolete)const;
 bool isConnectedToCapital()const{return connected;}
};
struct CvImprovementInfo {std::vector<unsigned char> trades;bool isImprovementBonusTrade(int b)const{return trades[b]!=0;}};
struct CvMap {
 std::vector<CvPlot> plots;OwnedPlotIndex owned;
 int numPlots()const{return (int)plots.size();}
 CvPlot* plotByIndex(int i)const{return const_cast<CvPlot*>(&plots[i]);}
 const std::vector<int>&getOwnedPlotIndices(int p)const{return owned.owned(p);}
};
struct CvPlayer {int id;const std::vector<int>& getOwnedPlotIndices()const;};
struct Globals {
 CvMap world;CvPlayer players[MAX_PLAYERS];std::vector<CvImprovementInfo> info;
 std::vector<std::vector<unsigned char> > obsolete;std::vector<int> playerTeams;
 CvMap& getMap(){return world;}
 const CvImprovementInfo& getImprovementInfo(int i)const{return info[i];}
} GC;
#define GET_PLAYER(x) GC.players[x]
const std::vector<int>& CvPlayer::getOwnedPlotIndices()const{return GC.world.owned.owned(id);}
int CvPlot::getNonObsoleteBonusType(int team)const{return bonus==NO_BONUS||GC.obsolete[team][bonus]?NO_BONUS:bonus;}
bool CvPlot::hasAnyMapResource(int team,bool)const{return getNonObsoleteBonusType(team)!=NO_BONUS||(additional!=NO_BONUS&&!GC.obsolete[team][additional]);}
bool CvPlot::isMapResourceImproved(int candidate,int team,bool)const{
 int b=getNonObsoleteBonusType(team);
 if(b!=NO_BONUS&&(secondaryTrade||(candidate!=NO_IMPROVEMENT&&GC.info[candidate].isImprovementBonusTrade(b))))return true;
 b=additional;
 return b!=NO_BONUS&&!GC.obsolete[team][b]&&(secondaryTrade||(candidate!=NO_IMPROVEMENT&&GC.info[candidate].isImprovementBonusTrade(b)));
}
static bool recording=true;
static std::vector<int> checked,attempted;
static unsigned long calls=0;
struct CvUnitAI {
 int owner,team,areaID;bool changeConnectionOnFailure;
 int getOwner()const{return owner;}
 int getTeam()const{return team;}
 const CvArea* area()const{return &areas[areaID];}
 bool AI_plotValid(CvPlot* plot){if(recording)checked.push_back(plot->index);return plot->valid;}
 bool AI_connectPlot(CvPlot* plot){if(recording)attempted.push_back(plot->index);++calls;
  if(changeConnectionOnFailure&&!plot->success&&plot->index>0)GC.world.plots[plot->index-1].connected=true;
  return plot->success;
 }
 bool AI_connectBonus(bool);
 bool oldConnectBonus(bool);
};
// EXTRACTED_CONNECTION_FUNCTIONS
static unsigned seed=3857;static int rnd(int n){seed=seed*1664525U+1013904223U;return (seed>>8)%n;}
static long comparisons=0;
static void rebuild(){GC.world.owned.begin(0,MAX_PLAYERS);for(int i=0;i<GC.world.numPlots();++i)GC.world.owned.append(i,GC.world.plots[i].owner);GC.world.owned.complete();}
static void compare(CvUnitAI& worker,bool trade){
 std::vector<unsigned char> original;for(int i=0;i<GC.world.numPlots();++i)original.push_back(GC.world.plots[i].connected);
 checked.clear();attempted.clear();bool oldResult=worker.oldConnectBonus(trade);std::vector<int> oldChecked=checked,oldAttempted=attempted;
 std::vector<unsigned char> oldConnections;for(int i=0;i<GC.world.numPlots();++i){oldConnections.push_back(GC.world.plots[i].connected);GC.world.plots[i].connected=original[i]!=0;}
 checked.clear();attempted.clear();bool newResult=worker.AI_connectBonus(trade);
 assert(oldResult==newResult&&oldChecked==checked&&oldAttempted==attempted);
 for(int i=0;i<GC.world.numPlots();++i)assert(GC.world.plots[i].connected==(oldConnections[i]!=0));
 ++comparisons;
}
static void regression(){
 assert(sizeof(CvPlot)==572&&offsetof(CvPlot,owner)==211&&offsetof(CvPlot,bonus)==218);
 for(int p=0;p<MAX_PLAYERS;++p)GC.players[p].id=p;
 GC.obsolete.assign(MAX_PLAYERS,std::vector<unsigned char>(12,0));GC.info.resize(4);
 for(int i=0;i<4;++i){GC.info[i].trades.resize(12);for(int b=0;b<12;++b)GC.info[i].trades[b]=(i+b)%3==0;}
 GC.world.plots.resize(257);
 for(int i=0;i<257;++i){CvPlot& p=GC.world.plots[i];p.index=i;p.owner=(char)(rnd(MAX_PLAYERS+1)-1);p.bonus=(short)(rnd(13)-1);p.additional=(short)(rnd(13)-1);p.improvement=(short)(rnd(5)-1);p.areaID=rnd(3);p.valid=rnd(4)!=0;p.connected=rnd(2)!=0;p.success=rnd(6)==0;p.secondaryTrade=rnd(3)==0;}
 rebuild();CvUnitAI worker;worker.changeConnectionOnFailure=false;
 for(int trial=0;trial<12000;++trial){
  CvPlot& p=GC.world.plots[rnd(257)];int oldOwner=p.owner;p.owner=(char)(rnd(MAX_PLAYERS+1)-1);GC.world.owned.updateOwner(p.index,oldOwner,p.owner);
  p.bonus=(short)(rnd(13)-1);p.additional=(short)(rnd(13)-1);p.improvement=(short)(rnd(5)-1);p.areaID=rnd(3);p.valid=rnd(3)!=0;p.connected=rnd(2)!=0;p.success=rnd(5)==0;p.secondaryTrade=rnd(3)==0;
  worker.owner=rnd(MAX_PLAYERS);worker.team=rnd(MAX_PLAYERS);worker.areaID=rnd(3);GC.obsolete[worker.team][rnd(12)]=(unsigned char)rnd(2);
  compare(worker,false);compare(worker,true);
 }
 // Includes index zero, descending first success, rejected attempts and live connection changes.
 GC.world.plots.resize(5);worker.owner=0;worker.team=0;worker.areaID=0;worker.changeConnectionOnFailure=true;
 GC.obsolete[0].assign(12,0);GC.info[0].trades.assign(12,1);
 for(int i=0;i<5;++i){CvPlot& p=GC.world.plots[i];p.index=i;p.owner=0;p.bonus=0;p.additional=NO_BONUS;p.improvement=0;p.areaID=0;p.valid=true;p.connected=false;p.success=i==0;p.secondaryTrade=false;}
 rebuild();compare(worker,true);assert(attempted.back()==0&&std::find(attempted.begin(),attempted.end(),3)==attempted.end());
 worker.changeConnectionOnFailure=false;
 for(int i=0;i<5;++i)GC.world.plots[i].owner=1;rebuild();compare(worker,false);assert(checked.empty()&&attempted.empty());
 // Secondary-resource-only and secondary-improvement-only eligibility is retained on routeRev.
 GC.world.plots[0].owner=0;GC.world.plots[0].bonus=NO_BONUS;GC.world.plots[0].additional=1;GC.world.plots[0].secondaryTrade=true;GC.world.plots[0].improvement=NO_IMPROVEMENT;GC.world.plots[0].connected=false;
 rebuild();compare(worker,true);
 printf("PASS %ld exact result, candidate-check order, task-attempt order and side-effect comparisons\n",comparisons);
 printf("PASS 12000 ownership/resource/tech/connection mutations; both trade modes; descending first success/index zero; empty owner; live connection checks; live single-resource predicates retained\n");
}
int main(){regression();return 0;}
