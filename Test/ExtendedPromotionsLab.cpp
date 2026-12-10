#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <vector>
#include <map>
#include <string>
#include <sstream>
#include <algorithm>
#include <cassert>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include "StackPromotionMath.h"
#define PROFILE(x)
#define FAssertMsg(x,m) assert(x)
typedef int PromotionTypes; typedef int UnitCombatTypes; typedef int UnitTypes;
typedef int TechTypes; typedef int FeatureTypes; typedef int TeamTypes; typedef int DomainTypes;
typedef std::string CvString;
const int DOMAIN_LAND=0,DOMAIN_SEA=1,DOMAIN_AIR=2,NO_PROMOTION=-1,NO_TECH=-1,MAX_TEAMS=51;
const int GAMEOPTION_COMBAT_STACK_PROMOTIONS=0;
enum Stat {COMBAT,ATTACK,DEFENSE,CITY_ATTACK,CITY_DEFENSE,FIRST_STRIKE_CHANCES,WITHDRAWAL,INTERCEPTION,HEAL,NUM_STATS};
struct Effects {int stats[NUM_STATS],promotions[32],count;Effects():count(0){std::fill(stats,stats+NUM_STATS,0);}};
unsigned long long classLookups=0,classScans=0;
struct UnitCombatKeyedInfo {bool m_bHasUnitCombat;UnitCombatKeyedInfo():m_bHasUnitCombat(false){}};
struct CvUnit;
struct CvPlot {
 int id;unsigned revision;std::vector<const CvUnit*> occupants;
 CvPlot():id(0),revision(1){}
 int getX()const{return id;}int getY()const{return 0;}
 unsigned getStackSupportRevision()const{return revision;}
 const std::vector<const CvUnit*>&units()const{return occupants;}
 bool isCity()const{return false;}bool isCity(bool,int)const{return false;}
};
struct UnitInfo {
 int domain,strength,intercept,cargoDomain;bool defensive;
 std::map<int,UnitCombatKeyedInfo> classes;
 std::vector<int> baseClasses;
 UnitInfo():domain(0),strength(0),intercept(0),cargoDomain(-1),defensive(false){}
 int getInterceptionProbability()const{return intercept;}
 int getDomainType()const{return domain;}int getDomainCargo()const{return cargoDomain;}
 int getUnitCombatType()const{return -1;}const std::vector<int>&getSubCombatTypes()const{return baseClasses;}
 bool hasUnitCombat(int c)const{std::map<int,UnitCombatKeyedInfo>::const_iterator i=classes.find(c);return i!=classes.end()&&i->second.m_bHasUnitCombat;}
};
typedef UnitInfo CvUnitInfo;
struct CvUnit {
 int id,owner,team,type,strength,domain,cargoDomain;bool cargo,dead,delayed,defensive,attacker,npcAnimal;
 std::map<int,UnitCombatKeyedInfo> classes;CvPlot*at;
 CvUnit():id(0),owner(0),team(0),type(0),strength(0),domain(0),cargoDomain(-1),cargo(false),dead(false),delayed(false),defensive(false),attacker(true),npcAnimal(false),at(NULL){}
 int getID()const{return id;}int getOwner()const{return owner;}int getTeam()const{return team;}
 int getUnitType()const{return type;}int getDomainType()const{return domain;}
 int getDomainCargo()const{return cargoDomain;}bool hasCargo()const{return false;}
 bool isAnimal()const{return npcAnimal;}bool isCargo()const{return cargo;}bool isDead()const{return dead;}bool isDelayedDeath()const{return delayed;}
 bool isOnlyDefensive()const{return defensive;}bool canAttack()const{return attacker;}
 const CvPlot*plot()const{return at;}int baseCombatStr()const{return strength;}
 const CvUnit*getTransportUnit()const{return NULL;}int airBaseCombatStr()const{return strength;}
 bool isSuicide()const{return false;}int getExtraIntercept(bool,bool,bool)const{return 0;}
 const UnitInfo&getUnitInfo()const;
 bool isHasUnitCombat(int c)const{
#ifdef LAB_OBSERVE
 ++classLookups;
#endif
 std::map<int,UnitCombatKeyedInfo>::const_iterator i=classes.find(c);
 return i!=classes.end()&&i->second.m_bHasUnitCombat;}
 const std::map<int,UnitCombatKeyedInfo>&getUnitCombatKeyedInfo()const{
#ifdef LAB_OBSERVE
 ++classScans;
#endif
 return classes;}
};
struct Cursor {
 const std::vector<const CvUnit*>&v;size_t index;bool once;
 Cursor(const std::vector<const CvUnit*>&a):v(a),index(0),once(true){}
 bool valid()const{return index<v.size();}void next(){++index;once=true;}
 const CvUnit*current()const{return v[index];}
};
#define foreach_(declaration,collection) for(Cursor cursor(collection);cursor.valid();cursor.next()) for(declaration=cursor.current();cursor.once;cursor.once=false)
struct CvPromotionInfo {
 int profile,family,tech,tier,kind,weight,domain;bool attackers,carrier,defensive,intercept,recipientIntercept;
 int stats[NUM_STATS];std::vector<int> providers,all,deny,recipients,recipientAll,recipientDeny,mods;
 CvString providerUnits;
 CvPromotionInfo():profile(0),family(0),tech(-1),tier(0),kind(0),weight(0),domain(0),attackers(false),carrier(false),defensive(false),intercept(false),recipientIntercept(false){std::fill(stats,stats+NUM_STATS,0);}
 int getStackSupportProfile()const{return profile;}int getStackSupportFamily()const{return family;}
 int getStackSupportTier()const{return tier;}int getStackSupportKind()const{return kind;}
 int getTechPrereq()const{return tech;}int getStackSupportWeight()const{return weight;}
 int getStackSupportDomain()const{return domain;}
 const std::vector<int>&getStackSupportProviders()const{return providers;}
 const std::vector<int>&getStackSupportProviderAll()const{return all;}
 const std::vector<int>&getStackSupportProviderNot()const{return deny;}
 const std::vector<int>&getStackSupportRecipients()const{return recipients;}
 const std::vector<int>&getStackSupportRecipientAll()const{return recipientAll;}
 const std::vector<int>&getStackSupportRecipientNot()const{return recipientDeny;}
 const CvString&getStackSupportProviderUnits()const{return providerUnits;}
 bool isStackSupportAttackersOnly()const{return attackers;}bool isStackSupportCarrier()const{return carrier;}
 bool isStackSupportProviderDefensive()const{return defensive;}bool isStackSupportProviderIntercept()const{return intercept;}
 bool isStackSupportRecipientIntercept()const{return recipientIntercept;}
 int getUnitCombatModifierPercent(int c)const{return mods[c];}int getFeatureAttackPercent(int)const{return 0;}
 /* STAT_GETTERS */
};
struct TechInfo {int change;TechInfo():change(0){}int getStackSupportLimitChange()const{return change;}};
struct Map {int plotNum(int x,int)const{return x;}};
struct Game {bool option;Game():option(true){}bool isOption(int)const{return option;}};
struct Globals {
 std::vector<CvPromotionInfo>promos;std::vector<UnitInfo>units;std::vector<TechInfo>techs;
 std::map<std::string,int>names;Map map;Game game;int classCount;
 int getInfoTypeForString(const char*n,bool)const{std::map<std::string,int>::const_iterator i=names.find(n);return i==names.end()?-1:i->second;}
 int getNumPromotionInfos()const{return (int)promos.size();}int getNumUnitInfos()const{return (int)units.size();}
 int getNumUnitCombatInfos()const{return classCount;}int getNumFeatureInfos()const{return 0;}
 int getNumTechInfos()const{return (int)techs.size();}
 const CvPromotionInfo&getPromotionInfo(int i)const{return promos[i];}
 const CvUnitInfo&getUnitInfo(int i)const{return units[i];}
 const TechInfo&getTechInfo(int i)const{return techs[i];}
 const Map&getMap()const{return map;}const Game&getGame()const{return game;}
} GC;
const UnitInfo&CvUnit::getUnitInfo()const{return GC.units[type];}
struct Team {bool techs[3000];bool isHasTech(int t)const{return techs[t];}}teams[MAX_TEAMS];
#define GET_TEAM(t) teams[t]
volatile LONG generation=1,teamGeneration[MAX_TEAMS]={0};
/* PRODUCTION */
/* XML_SETUP */

std::vector<CvUnit> population;
std::vector<CvPlot> plots;
void makePopulation(int stackSize){
 population.resize(15000);plots.resize((15000+stackSize-1)/stackSize);
 for(size_t i=0;i<plots.size();++i)plots[i].id=(int)i;
 for(int i=0;i<15000;++i){
  int slot=i%20;
  const char*name=slot<8?(slot%2?"UNIT_ARCHER":"UNIT_STONE_AXEMAN"):
   slot<12?"UNIT_HUNTER":slot<14?"UNIT_SCOUT":slot<18?"UNIT_WORKER":slot==18?"UNIT_WATCHER":"UNIT_THIEF";
  CvUnit&u=population[i];u.id=i;u.type=GC.getInfoTypeForString(name,true);assert(u.type>=0);
  const UnitInfo&info=GC.units[u.type];u.domain=info.domain;u.strength=info.strength;
  u.cargoDomain=info.cargoDomain;u.defensive=info.defensive;u.attacker=u.strength>0&&!u.defensive;
  u.classes=info.classes;u.at=&plots[i/stackSize];u.team=u.owner=(i/stackSize)%4;
  u.at->occupants.push_back(&u);
 }
}
void resetCounters(){Runtime&r=runtime();r.queries=r.hits=r.poolBuilds=r.poolUnits=r.unitBuilds=0;classLookups=classScans=0;}
unsigned long long consume(const Effects&e){return (unsigned)(e.count*7+e.stats[COMBAT]+1000);}
unsigned long long canonical(const Effects&e){
 unsigned long long v=17;
 for(int i=0;i<e.count;++i)if(GC.promos[e.promotions[i]].profile!=31)v=v*131+(unsigned)e.promotions[i]+1;
 for(int i=0;i<NUM_STATS;++i)v=v*131+(unsigned)(e.stats[i]+1000);
 return v;
}
int main(int argc,char**argv){
 assert(argc>=3);const char*scenario=argv[1];bool withHunter=atoi(argv[2])!=0;
 setupData(withHunter);int stackSize=!strcmp(scenario,"cold_1000")?1000:!strcmp(scenario,"cold_100")?100:20;
 makePopulation(stackSize);runtime();
 if(!strcmp(scenario,"verify")){
  unsigned long long hash=0;int hunterEffects=0;
  for(int stage=0;stage<4;++stage){
   for(int t=0;t<MAX_TEAMS;++t){
    teams[t].techs[GC.getInfoTypeForString("TECH_PERSISTENCE_HUNTING",true)]=stage>=1;
    teams[t].techs[GC.getInfoTypeForString("TECH_TRAPPING",true)]=stage>=2;
    teams[t].techs[GC.getInfoTypeForString("TECH_TRACKING",true)]=stage>=3;++teamGeneration[t];
   }
   for(int i=0;i<15000;++i){
    const Effects e=effects(population[i],NULL);hash=hash*131+canonical(e);
    for(int p=0;p<e.count;++p)if(GC.promos[e.promotions[p]].profile==31){
     ++hunterEffects;assert(GC.promos[e.promotions[p]].tier==stage);
     assert(GC.promos[e.promotions[p]].getUnitCombatModifierPercent(GC.getInfoTypeForString("UNITCOMBAT_ANIMAL",true))==10*stage);
    }
   }
  }
  CvUnit&u=population[0];
  const std::map<int,UnitCombatKeyedInfo>original=u.classes;
  u.classes.clear();++u.at->revision;assert(effects(u,NULL).count==0);
  u.classes=original;++u.at->revision;assert(effects(u,NULL).count>0);
  u.classes=original;++u.at->revision;
  const Effects before=effects(u,NULL);
  u.cargo=true;assert(effects(u,NULL).count==0);u.cargo=false;
  u.dead=true;assert(effects(u,NULL).count==0);u.dead=false;
  u.delayed=true;assert(effects(u,NULL).count==0);u.delayed=false;
  assert(canonical(before)==canonical(effects(u,NULL)));
  GC.game.option=false;assert(effects(u,NULL).count==0);
  assert(hunterEffects==(withHunter?31500:0));
  printf("{\"scenario\":\"verify\",\"legacyHash\":\"%I64u\",\"hunterEffects\":%d,\"stateChecks\":true}\n",hash,hunterEffects);return 0;
 }
 bool hot=strncmp(scenario,"hot_",4)==0,cold=strncmp(scenario,"cold_",5)==0;
 int rounds=hot?4000:cold?4:!strcmp(scenario,"scan_once")?8:4;
 if(argc>3){int multiplier=atoi(argv[3]);assert(multiplier>=1&&multiplier<=100);rounds*=multiplier;}
 int reads=hot||cold||!strcmp(scenario,"scan_once")?1:16;
 std::vector<int>hotUnits;bool used[512]={false};
 if(hot){for(int i=0;i<15000&&hotUnits.size()<256;++i){
  CvUnit&u=population[i];if(!strcmp(scenario,"hot_military")&&!military(u,runtime()))continue;
  unsigned slot=(unsigned(u.id)*31u+unsigned(u.owner)*17u+unsigned(u.at->id))&511u;
  if(!used[slot]){used[slot]=true;hotUnits.push_back(i);}
 }assert(hotUnits.size()==256);}
 for(int i=0;i<15000;++i)effects(population[i],NULL);
 if(hot)for(size_t i=0;i<hotUnits.size();++i)effects(population[hotUnits[i]],NULL);
 resetCounters();LARGE_INTEGER hz,start,end;QueryPerformanceFrequency(&hz);
 unsigned long long sum=0,calls=0;QueryPerformanceCounter(&start);
 for(int round=0;round<rounds;++round){
  if(cold)for(size_t p=0;p<plots.size();++p)++plots[p].revision;
  int n=hot?(int)hotUnits.size():15000;
  for(int j=0;j<n;++j){CvUnit&u=population[hot?hotUnits[j]:j];
   for(int k=0;k<reads;++k){sum+=consume(effects(u,NULL));++calls;}
  }
 }
 QueryPerformanceCounter(&end);Runtime&r=runtime();double ms=1000.0*double(end.QuadPart-start.QuadPart)/double(hz.QuadPart);
 printf("{\"scenario\":\"%s\",\"units\":15000,\"plots\":%u,\"profiles\":%u,\"calls\":%I64u,\"ms\":%.6f,\"queries\":%I64u,\"hits\":%I64u,\"poolBuilds\":%I64u,\"poolUnits\":%I64u,\"unitBuilds\":%I64u,\"classLookups\":%I64u,\"classScans\":%I64u,\"checksum\":\"%I64u\"}\n",
  scenario,(unsigned)plots.size(),(unsigned)r.profiles.size(),calls,ms,r.queries,r.hits,r.poolBuilds,r.poolUnits,r.unitBuilds,classLookups,classScans,sum);
 return 0;
}
