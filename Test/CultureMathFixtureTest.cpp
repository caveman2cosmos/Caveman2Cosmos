// Filled with current production functions by CultureMathTest.py.
#include <vadefs.h>
#undef __crt_va_start
#define __crt_va_start(ap, param) __builtin_va_start(ap, param)
#undef __crt_va_arg
#define __crt_va_arg(ap, type) __builtin_va_arg(ap, type)
#undef __crt_va_end
#define __crt_va_end(ap) __builtin_va_end(ap)
#include <algorithm>
#include <cstdint>
#include <climits>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <vector>
#define CHECK(x) do {if(!(x)){std::puts("FAIL: " #x);std::exit(1);}}while(0)
#define PROFILE_FUNC()
#define PROFILE_EXTRA_FUNC()
#define FASSERT_BOUNDS(lo,hi,x) CHECK((x)>=(lo)&&(x)<(hi))
extern "C" void __ubsan_handle_add_overflow(void*,uintptr_t,uintptr_t) {std::puts("FAIL: signed addition overflow");std::exit(2);}
extern "C" void __ubsan_handle_sub_overflow(void*,uintptr_t,uintptr_t) {std::puts("FAIL: signed subtraction overflow");std::exit(2);}
extern "C" void __ubsan_handle_mul_overflow(void*,uintptr_t,uintptr_t) {std::puts("FAIL: signed multiplication overflow");std::exit(2);}
extern "C" void __ubsan_handle_divrem_overflow(void*,uintptr_t,uintptr_t) {std::puts("FAIL: invalid signed division");std::exit(2);}
// @HELPER@
typedef int PlayerTypes;
typedef int TeamTypes;
typedef int CultureLevelTypes;
enum {MAX_PLAYERS=@PLAYERS@,MAX_TEAMS=@PLAYERS@,TEST_TEAMS=4,MAX_INT=INT_MAX};
struct CvPlayer {
 bool alive;int team;long long national;
 bool isAlive()const{return alive;}
 bool isAliveAndTeam(int other,bool same=true)const{return alive && ((team==other)==same);}
 int getTeam()const{return team;}
 void changeCulture(int change){national+=change;}
};
struct CvPlot;
struct CvTeam {
 int id,warMask,vassalMask,borderMask,rebel;
 int m_aiWarWearinessTimes100[MAX_TEAMS];
 int getID()const{return id;}
 bool isVassal(int team)const{return (vassalMask&(1<<team))!=0;}
 bool isOpenBorders(int team)const{return (borderMask&(1<<team))!=0;}
 bool isRebelAgainst(int)const{return rebel==1;}
 bool isRebel()const{return rebel!=0;}
 int getWarWearinessTimes100(int other)const{return m_aiWarWearinessTimes100[other];}
 void setWarWearinessTimes100(TeamTypes,int);
 void changeWarWearinessTimes100(TeamTypes,int);
 void changeWarWearinessTimes100(TeamTypes,const CvPlot&,int);
};
CvPlayer players[MAX_PLAYERS];CvTeam teams[TEST_TEAMS];
#define GET_PLAYER(id) players[id]
#define GET_TEAM(id) teams[id]
bool atWar(int a,int b){return (teams[a].warMask&(1<<b))!=0;}
struct CvPlot {
 int values[MAX_PLAYERS],calls,flags,owner;bool fort;
 int getCulture(PlayerTypes p)const{return values[p];}
 int getOwner()const{return owner;}
 bool isActsAsCity()const{return fort;}
 void setCulture(int p,int value,bool update,bool groups){values[p]=value;++calls;flags=(update?1:0)|(groups?2:0);}
 int countTotalCulture()const;
 int64_t countTotalCultureWide()const;
 int64_t countFriendlyCulture(TeamTypes)const;
 int calculateCulturePercent(PlayerTypes,int extra=0)const;
 int calculateTeamCulturePercent(TeamTypes)const;
 void changeCulture(PlayerTypes,int,bool);
};
CvPlot plot;
struct CvCity {
 int m_aiCulture[MAX_PLAYERS],calls,flags,original;
 int getCultureTimes100(PlayerTypes)const;
 int countTotalCultureTimes100()const;
 int64_t countTotalCultureTimes100Wide()const;
 int calculateCulturePercent(PlayerTypes)const;
 int calculateTeamCulturePercent(TeamTypes)const;
 int getCulturePercentAnger()const;
 int getOwner()const{return 0;}
 int getTeam()const{return players[0].team;}
 int getOriginalOwner()const{return original;}
 CvPlot* plot()const{return &::plot;}
 void setCultureTimes100(int p,int value,bool plots,bool groups,bool national){m_aiCulture[p]=value;++calls;flags=(plots?1:0)|(groups?2:0)|(national?4:0);}
 void setCulture(PlayerTypes,int,bool,bool,bool);
 void changeCulture(PlayerTypes,int,bool,bool);
 void changeCultureTimes100(PlayerTypes,int,bool,bool);
 int64_t liberationScore(int iI,bool bConquest,int iCapitalDistance,int64_t iTotalCultureTimes100)const;
};
CvCity city;
struct Game {int threshold;int getGameSpeedType()const{return 0;}int getCultureThreshold(int)const{return threshold;}};
struct Speed {int getSpeedPercent()const{return 100;}};
struct Globals {
 int warModifier,anger,workTurns,pillageFactor;Game game;
 int getAT_WAR_CULTURE_ANGER_MODIFIER()const{return warModifier;}
 int getCULTURE_PERCENT_ANGER()const{return anger;}
 int getDefineINT(const char*)const{return workTurns;}
 int getIDW_BASE_PILLAGE_INFLUENCE()const{return pillageFactor;}
 int getNumCultureLevelInfos()const{return 3;}
 const Game& getGame()const{return game;}
 Speed getGameSpeedInfo(int)const{return Speed();}
} GC;
struct Mission {
 int amount,cost;
 int getCityInsertCultureAmountFactor()const{return amount;}
 int getCityInsertCultureCostFactor()const{return cost;}
};
struct CvUnit {
 int work;
 int getGreatWorkCulture()const{return work;}
 int getOwner()const{return 0;}
 void greatWorkPart(CvCity* pCity);
};
struct CityAI {
 int getID()const{return 0;}
 int claimPart(CvPlot* pLoopPlot,bool bEasyCulture)const;
};
// @FUNCTIONS@
void CvUnit::greatWorkPart(CvCity* pCity) {
// @WORK@
}
int CityAI::claimPart(CvPlot* pLoopPlot,bool bEasyCulture)const {
 int iCultureMultiplier;
// @CLAIM_THRESHOLD@
 const int iOtherCulture=std::max(1,pLoopPlot->getCulture(pLoopPlot->getOwner()));
// @CLAIM@
 return iCultureMultiplier;
}
int64_t CvCity::liberationScore(int iI,bool bConquest,int iCapitalDistance,int64_t iTotalCultureTimes100)const {
 const CvPlayer& playerX=players[iI];
// @LIBERATION@
 return iValue;
}
void reset() {
 std::memset(&plot,0,sizeof(plot));std::memset(&city,0,sizeof(city));
 for(int i=0;i<MAX_PLAYERS;++i){players[i].alive=true;players[i].team=i%TEST_TEAMS;players[i].national=0;}
 for(int i=0;i<TEST_TEAMS;++i){std::memset(&teams[i],0,sizeof(teams[i]));teams[i].id=i;}
 GC.warModifier=50;GC.anger=400;GC.workTurns=0;GC.pillageFactor=0;GC.game.threshold=0;
}
void fill(int* values,long long total) {
 CHECK(total>=0 && total<=1LL*MAX_PLAYERS*INT_MAX);
 for(int i=0;i<MAX_PLAYERS;++i){values[i]=int(std::min<long long>(INT_MAX,total));total-=values[i];}
 CHECK(total==0);
}
#pragma pack(push,1)
struct MathCase {int op;long long a,b,c,d,e1,e2,e3;};
#pragma pack(pop)
void mathCase(const MathCase& r) {
 reset();long long a=0,b=0,c=0;
 switch(r.op) {
 case 0:a=CultureMath::clampToInt(r.a);break;
 case 1:a=CultureMath::scaledAmount(r.a,int(r.b),int(r.c));break;
 case 2:a=CultureMath::percent(r.a,r.b,int(r.c));break;
 case 3:
  plot.values[0]=int(r.a);plot.changeCulture(0,int(r.b),r.c!=0);
  a=plot.values[0];b=plot.calls;c=plot.flags;break;
 case 4:
  city.setCulture(0,int(r.a),(r.b&1)!=0,(r.b&2)!=0,(r.b&4)!=0);
  a=city.m_aiCulture[0];b=city.calls;c=city.flags;break;
 case 5:
  city.m_aiCulture[0]=int(r.a);city.changeCulture(0,int(r.b),(r.c&1)!=0,(r.c&2)!=0);
  a=city.m_aiCulture[0];b=city.calls;c=players[0].national;break;
 case 6:
  teams[0].m_aiWarWearinessTimes100[1]=int(r.a);
  teams[0].changeWarWearinessTimes100(1,int(r.b));a=teams[0].getWarWearinessTimes100(1);break;
 case 7: {
  fill(city.m_aiCulture,r.a);fill(plot.values,r.b);
  CvCity* pCity=&city;Mission kMission{int(r.c),int(r.d)};
  int iBaseMissionCost=17;int64_t iMissionCost=0;
  {
// @SPY_COST@
   c=iMissionCost;
  }
  {
// @SPY_EXECUTION@
   a=iCultureAmount;b=iPlotCultureAmount;
  }
  CHECK(a==(@SPY_UI@));
  break;
 }
 case 8: {
  CvUnit unit;unit.work=int(r.a);GC.workTurns=int(r.b);unit.greatWorkPart(&city);
  a=city.m_aiCulture[0];b=city.calls;c=players[0].national;break;
 }
 case 9: {
  int iMult=int(r.a),iDistanceMultiplier=int(r.b),iTargetCulture=int(r.c);
  plot.fort=r.d!=0;CvPlot* pLoopPlot=&plot;
// @INFLUENCE@
  a=iCultureTransfer;break;
 }
 case 10: {
  int iTargetCulture=int(r.a);GC.pillageFactor=int(r.b);
// @PILLAGE@
  a=iCultureTransfer;break;
 }
 case 11: {
  plot.values[0]=int(r.a);plot.values[1]=int(r.b);plot.owner=1;
  GC.game.threshold=int(r.c);CityAI ai;a=ai.claimPart(&plot,r.d!=0);break;
 }
 case 12:
  city.m_aiCulture[1]=int(r.a);city.original=1;
  players[1].team=(r.d&2)?players[0].team:1;
  a=city.liberationScore(1,(r.d&1)!=0,int(r.c),r.b);break;
 case 13: {
  plot.values[0]=int(r.a);plot.changeCulture(0,int(r.c),true);
  int iNewValue=plot.values[0];PlayerTypes eIndex=0;
  std::vector<std::pair<PlayerTypes,int> > m_aiCulture;
  m_aiCulture.push_back(std::make_pair(0,int(r.a)));
  m_aiCulture.push_back(std::make_pair(1,int(r.b)));
  std::vector<std::pair<PlayerTypes,int> >::iterator itr;
  if(plot.calls && iNewValue!=r.a) {
// @RESCALE@
  }
  a=iNewValue;b=m_aiCulture[1].second;break;
 }
 default:CHECK(false);
 }
 if(a!=r.e1 || b!=r.e2 || c!=r.e3) {
  std::fprintf(stderr,"FAIL: operation %d: got (%lld,%lld,%lld), expected (%lld,%lld,%lld)\n",r.op,a,b,c,r.e1,r.e2,r.e3);
  std::exit(1);
 }
}
struct WorldInput {
 int plots[MAX_PLAYERS],cities[MAX_PLAYERS],alive[MAX_PLAYERS],team[MAX_PLAYERS];
 int wars[TEST_TEAMS],vassals[TEST_TEAMS],borders[TEST_TEAMS];
 int digits,owner,warModifier,anger,factor,oldWeariness,rebel;
};
void worldCase(const WorldInput& r,const long long* results) {
 reset();
 for(int i=0;i<MAX_PLAYERS;++i){plot.values[i]=r.plots[i];city.m_aiCulture[i]=r.cities[i];players[i].alive=r.alive[i]!=0;players[i].team=r.team[i];}
 for(int i=0;i<TEST_TEAMS;++i){teams[i].warMask=r.wars[i];teams[i].vassalMask=r.vassals[i];teams[i].borderMask=r.borders[i];}
 CHECK(players[0].team==r.owner);
 GC.warModifier=r.warModifier;GC.anger=r.anger;
 const int enemy=(r.owner+1)%TEST_TEAMS;
 teams[r.owner].rebel=r.rebel;teams[r.owner].m_aiWarWearinessTimes100[enemy]=r.oldWeariness;
 unsigned at=0;
 auto check=[&](long long actual){CHECK(actual==results[at++]);};
 check(plot.countTotalCultureWide());check(plot.countTotalCulture());
 check(city.countTotalCultureTimes100Wide());check(city.countTotalCultureTimes100());
 check(city.getCulturePercentAnger());
 teams[r.owner].changeWarWearinessTimes100(enemy,plot,r.factor);
 check(teams[r.owner].getWarWearinessTimes100(enemy));
 for(int t=0;t<TEST_TEAMS;++t)check(plot.countFriendlyCulture(t));
 for(int i=0;i<MAX_PLAYERS;++i)check(plot.calculateCulturePercent(i,r.digits));
 for(int i=0;i<MAX_PLAYERS;++i)check(city.calculateCulturePercent(i));
 for(int t=0;t<TEST_TEAMS;++t)check(plot.calculateTeamCulturePercent(t));
 for(int t=0;t<TEST_TEAMS;++t)check(city.calculateTeamCulturePercent(t));
 CHECK(at==@WORLD_RESULTS@);
}
int wmain(int argc,wchar_t** argv) {
 static_assert(sizeof(void*)==4,"x86 tests required");
 static_assert(sizeof(MathCase)==60,"Math case packing");
 static_assert(sizeof(WorldInput)==@WORLD_BYTES@,"World case packing");
 CHECK(argc==3);
 FILE* file=_wfopen(argv[1],L"rb");CHECK(file!=NULL);MathCase math;unsigned count=0;
 while(std::fread(&math,sizeof(math),1,file)==1){mathCase(math);++count;}
 CHECK(!std::ferror(file) && count==@MATH_COUNT@);std::fclose(file);
 file=_wfopen(argv[2],L"rb");CHECK(file!=NULL);WorldInput world;long long results[@WORLD_RESULTS@];count=0;
 while(std::fread(&world,sizeof(world),1,file)==1){CHECK(std::fread(results,sizeof(results),1,file)==1);worldCase(world,results);++count;}
 CHECK(!std::ferror(file) && count==@WORLD_COUNT@);std::fclose(file);
 std::puts("PASS current x86 culture helper, city/plot/team functions and gameplay expressions against exact integer oracles");
}
