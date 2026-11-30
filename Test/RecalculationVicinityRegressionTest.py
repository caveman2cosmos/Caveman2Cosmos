"""Production vicinity transition handler must consume each gain/loss once."""
from NativeRegressionTest import ROOT, function, compile_and_run

method=function((ROOT/'Sources/CvCity.cpp').read_text('latin1'),'void CvCity::doVicinityBonus()')
fixture=r'''
#include <cassert>
#include <cstdio>
#define PROFILE_FUNC()
typedef int BonusTypes;
typedef int BuildingTypes;
typedef int YieldTypes;
const int NO_BONUS=-1,NO_YIELD=-1,NUM_YIELD_TYPES=3;
struct CvBuildingInfo {
 int getVicinityBonusYieldChanges(int b,int y)const{return b<0||y<0?1:(b==0&&y==0?2:0);}
};
struct Globals {int getNumBonusInfos()const{return 2;}int getNumBuildingInfos()const{return 1;}CvBuildingInfo info;const CvBuildingInfo& getBuildingInfo(int)const{return info;}} GC;
struct CvCity {
 bool m_pabHadVicinityBonus[2],present[2],active;
 int yields[3],updates;
 CvCity():m_pabHadVicinityBonus{},present{},active(true),yields{},updates(0){}
 bool hadVicinityBonus(int b)const{return m_pabHadVicinityBonus[b];}
 bool hasVicinityBonus(int b)const{return present[b];}
 bool isActiveBuilding(int)const{return active;}
 int getBuildingYieldChange(int,int y)const{return yields[y];}
 void updateYieldRate(int,int y,int amount){yields[y]=amount;++updates;}
 void doVicinityBonus();
};
'''
checks=r'''
int main(){
 CvCity city;
 city.present[0]=true;city.doVicinityBonus();assert(city.yields[0]==2&&city.updates==1);
 for(int i=0;i<64;++i)city.doVicinityBonus();assert(city.yields[0]==2&&city.updates==1);
 city.present[0]=false;city.doVicinityBonus();assert(city.yields[0]==0&&city.updates==2);
 for(int i=0;i<64;++i)city.doVicinityBonus();assert(city.yields[0]==0&&city.updates==2);
 city.active=false;city.present[0]=true;city.doVicinityBonus();
 assert(city.yields[0]==0&&city.m_pabHadVicinityBonus[0]);
 // A building becoming active restores its current vicinity contribution.
 city.active=true;city.yields[0]=2;city.doVicinityBonus();assert(city.yields[0]==2&&city.updates==2);
 puts("PASS vicinity gain/loss consumed exactly once across 64 dependency sweeps, including inactive buildings");
}
'''
compile_and_run(fixture+method+checks,'RecalculationVicinityRegressionTest')
