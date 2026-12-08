"""Shared actual-function fixture runner, usable from either Git worktree."""
from pathlib import Path
import os
import subprocess
import re

ROOT = Path(__file__).resolve().parents[1]


def function(text, signature):
    start = text.index(signature)
    end = text.index('{', start) + 1
    depth = 1
    while depth:
        depth += (text[end] == '{') - (text[end] == '}')
        end += 1
    return text[start:end]


def compile_and_run(source, name, architecture='x64'):
    assert architecture in ('x86', 'x64')
    common = Path(subprocess.check_output(['git','rev-parse','--git-common-dir'],cwd=ROOT,text=True).strip())
    if not common.is_absolute(): common=ROOT/common
    out = common.resolve().parent/'Build/AttackSelectionStrengthCacheTest'
    out.mkdir(parents=True, exist_ok=True)
    # Extracted production functions retain these observer macros. Ordinary
    # builds compile them out through the actual header, as these fixtures do.
    (out/(name+'.cpp')).write_text(source, encoding='ascii')
    sdk = ROOT/'Build/deps/Microsoft Visual C++ Toolkit 2003'
    if not sdk.exists():
        common = Path(subprocess.check_output(
            ['git', 'rev-parse', '--git-common-dir'], cwd=ROOT, text=True).strip())
        if not common.is_absolute():
            common = ROOT/common
        sdk = common.resolve().parent/'Build/deps/Microsoft Visual C++ Toolkit 2003'
    # User policy: compile native fixtures with Clang 23, including harnesses
    # originally written for VC71. Fixtures do not cross the game ABI; the real
    # DLL build separately retains its x86 legacy STL/CRT compatibility inputs.
    common = Path(subprocess.check_output(['git', 'rev-parse', '--git-common-dir'], cwd=ROOT, text=True).strip())
    if not common.is_absolute(): common = ROOT/common
    shared = common.resolve().parent
    llvm = Path(os.environ.get('C2C_CLANG23', str(shared/'Build/PerformanceFinalClang23_2026-11-25/llvm/bin/clang-cl.exe')))
    version = subprocess.check_output([str(llvm), '--version'], text=True)
    if not re.search(r'clang version 23\.', version): raise RuntimeError('Clang 23 is required: '+version)
    modern = shared/'Build/OpenCiv4/deps/msvc/VC/Tools/MSVC/14.44.35207'
    windows = shared/'Build/OpenCiv4/deps/msvc/Windows Kits/10'
    windows_version = '10.0.26100.0'
    env = dict(os.environ)
    env['PATH'] = str(llvm.parent)+os.pathsep+env['PATH']
    boost = sdk.parent/'Boost-1.55.0/include'
    if boost.exists():
        env['INCLUDE'] = str(boost)+os.pathsep+env.get('INCLUDE','')
    includes = [modern/'include', windows/'Include'/windows_version/'ucrt',
                windows/'Include'/windows_version/'shared', windows/'Include'/windows_version/'um', ROOT/'Sources']
    msvc_library = modern/'lib'/architecture
    if not msvc_library.exists():
        msvc_library = shared/'Build/CrossCompilerDeterminism/msvc/lib'/architecture
    libraries = [msvc_library, windows/'Lib'/windows_version/'ucrt'/architecture, windows/'Lib'/windows_version/'um'/architecture]
    target = ['--target=i686-pc-windows-msvc'] if architecture == 'x86' else []
    subprocess.run([str(llvm), '/nologo', '/O2', '/MT', '/EHsc', '/std:c++14', '/D_CRT_SECURE_NO_WARNINGS', '/W0',
                    '/clang:-fuse-ld=lld', *target, *['/I'+str(p) for p in includes],
                    '/Fe'+name+'.exe', name+'.cpp', '/link', *['/LIBPATH:'+str(p) for p in libraries]],
                   cwd=out, env=env, check=True)
    subprocess.run([str(out/(name+'.exe'))], cwd=out, env=env, check=True)



import re
import subprocess


def baseline(path):
    return subprocess.check_output(['git', 'show', '1379b638d2d7ab65be016510dcd1d7f146ef51a8:' + path], cwd=ROOT).decode('latin1')


group_source = (ROOT/'Sources/CvSelectionGroupAI.cpp').read_text(encoding='latin1')
unit_source = (ROOT/'Sources/CvUnit.cpp').read_text(encoding='latin1')
# Compare against the master implementation before the cache was introduced.
old_group = baseline('Sources/CvSelectionGroupAI.cpp').replace('    StackPromotions::EvaluationScope aidEvaluation(true);', '')

source = r'''
#include <algorithm>
#include <cassert>
#include <cstdio>
#include <map>
#include <set>
#include <vector>
#include "AttackSelectionStrengthCache.h"
#define PROFILE_FUNC()
#define PROFILE(x)
#define FAssertMsg(x,y) assert(x)
#define AI_PERF_SCOPE(x)
#define AI_PERF_COUNT(x,y)
namespace MoveCheck{typedef int flags;enum{None=0,Attack=1,DeclareWar=2,CheckForBest=4,Assassinate=8,Suprise=16};}
enum{DOMAIN_AIR=1,DOMAIN_LAND=0,COMBAT_COUNT=64};
typedef int UnitCombatTypes;
struct UnitCombatKeyedInfo{int m_iExtraUnitCombatModifier;};
unsigned long modifierReads=0, strengthCalls=0;

struct CvUnitInfo{
 int modifiers[COMBAT_COUNT];
 int getUnitCombatModifier(int i)const{++modifierReads;return modifiers[i];}
};
struct Globals{int getNumUnitCombatInfos()const{return COMBAT_COUNT;}}GC;
struct CvPlot;
struct CvUnit{
 int id,hp,realHP,maxHP,strength,roundAdjustment,first,odds,domain,collateral,targets;
 bool dead,air,attack,blitz,made,attacked,movable,entry,commandFlag,commodoreFlag;
 CvUnit *commander,*commodore;
 std::map<int,UnitCombatKeyedInfo> mods;
 CvUnitInfo info;
 CvUnit():id(0),hp(100),realHP(100),maxHP(100),strength(0),roundAdjustment(0),
  first(0),odds(50),domain(DOMAIN_LAND),collateral(0),targets(0),dead(false),
  air(false),attack(true),blitz(false),made(false),attacked(false),movable(true),
  entry(true),commandFlag(false),commodoreFlag(false),commander(0),commodore(0){
  for(int i=0;i<COMBAT_COUNT;++i)info.modifiers[i]=0;
 }
 int getID()const{return id;}
 bool isDead()const{return dead;}
 int getHP()const{return hp;}
 int getMaxHP()const{return maxHP;}
 int currentStrAdjperRndTotal()const{return roundAdjustment;}
 int maxCombatStr(const CvPlot*,const CvUnit*)const;
 int currCombatStrFromMax(int)const;
 int currEffectiveStrFromMax(int)const;
 int currEffectiveStr(const CvPlot* plot,const CvUnit* attacker)const{
  const int maxStr=maxCombatStr(plot,attacker);
  const int current=maxStr*getHP()/getMaxHP()+(maxStr*getHP()/getMaxHP())*currentStrAdjperRndTotal()/100;
  return current*(getMaxHP()+getHP())/(2*getMaxHP());
 }
 const CvUnitInfo& getUnitInfo()const{return info;}
 int getCombatFirstStrikes()const{return first;}
 bool isCommander()const{return commandFlag;}
 bool isCommodore()const{return commodoreFlag;}
 const CvUnit* getCommander()const{return commander;}
 const CvUnit* getCommodore()const{return commodore;}
 const std::map<int,UnitCombatKeyedInfo>& getUnitCombatKeyedInfo()const{return mods;}
 int getDomainType()const{return domain;}
 bool canAirAttack()const{return air;}
 bool canAttack()const{return attack;}
 bool isBlitz()const{return blitz;}
 bool isMadeAttack()const{return made;}
 bool AI_getHasAttacked()const{return attacked;}
 bool canMove()const{return movable;}
 bool canEnterPlot(const CvPlot*,int,CvUnit**)const;
 int AI_attackOddsAtPlot(const CvPlot*,CvUnit*);
 int AI_attackOdds(const CvPlot*,bool,CvUnit** defender=0,bool=false);
 int collateralDamage()const{return collateral;}
 int collateralDamageMaxUnits()const{return targets;}
};
typedef CvUnit CvUnitAI;
struct CvPlot{
 int defenders,terrain;
 mutable CvUnit enemies[2];
 int getNumVisiblePotentialEnemyDefenders(CvUnit*)const{return defenders;}
 CvUnit* bestDefender()const{
  CvUnit* best=enemies[0].hp>=enemies[1].hp?&enemies[0]:&enemies[1];
  return best->hp>0?best:0;
 }
};
int CvUnit::maxCombatStr(const CvPlot* plot,const CvUnit*)const{
 ++strengthCalls;
 return strength+plot->terrain+(commander?commander->strength/10:0)+(commodore?commodore->strength/10:0);
}
bool CvUnit::canEnterPlot(const CvPlot* plot,int,CvUnit** defender)const{
 *defender=(id%3)?plot->bestDefender():0;
 return entry;
}
int CvUnit::AI_attackOddsAtPlot(const CvPlot*,CvUnit* defender){
 // A trial can clear predicted HP and the simulated attack flag.
 hp=realHP;
 attacked=false;
 return std::min(99,odds+(defender->maxHP-defender->hp)/9);
}
int CvUnit::AI_attackOdds(const CvPlot* plot,bool,CvUnit** result,bool){
 CvUnit* defender=plot->bestDefender();
 if(!result)return defender?AI_attackOddsAtPlot(plot,defender):100;
 *result=defender;
 if(!defender)return 100;
 attacked=true;
 hp=std::max(0,hp-13);
 defender->hp=std::max(0,defender->hp-3-odds/10);
 return odds;
}

struct CvSelectionGroupAI{
 bool human;
 std::vector<CvUnit*> members;
 const std::vector<CvUnit*>& units()const{return members;}
 int getNumUnits()const{return members.size();}
 bool isHuman()const{return human;}
 CvUnit* legacy(const CvPlot*,bool,int&,bool,CvUnit**,bool,bool,bool,const std::set<int>&)const;
 CvUnit* AI_getBestGroupAttacker(const CvPlot*,bool,int&,bool,CvUnit**,bool,bool,bool,const std::set<int>&)const;
 CvUnit* AI_getBestGroupAttackerWithCache(AttackSelectionStrengthCache<CvUnit,CvPlot>&,const CvPlot*,bool,int&,bool,CvUnit**,bool,bool,bool,const std::set<int>&)const;
};
'''

def extract(text, signature, **replacements):
    result = function(text, signature)
    for before, after in replacements.items():
        result = result.replace(before, after)
    return result + '\n'


source += extract(unit_source, 'int CvUnit::currCombatStrFromMax(')
source += extract(unit_source, 'int CvUnit::currEffectiveStrFromMax(')
source += extract(old_group, 'static bool isClearlySuperior(',
                  isClearlySuperior='legacySuperior')
source += extract(old_group, 'CvUnit* CvSelectionGroupAI::AI_getBestGroupAttacker(',
                  AI_getBestGroupAttacker='legacy', isClearlySuperior='legacySuperior')
source += extract(group_source, 'static int attackComparisonModifiers(')
source += extract(group_source, 'static bool isClearlySuperior(')
source += extract(group_source, 'CvUnit* CvSelectionGroupAI::AI_getBestGroupAttacker(')
source += extract(group_source, 'CvUnit* CvSelectionGroupAI::AI_getBestGroupAttackerWithCache(')

source += r'''
unsigned seed=951473;
unsigned rnd(unsigned n){seed=1664525*seed+1013904223;return (seed>>8)%n;}
int unitID(const CvUnit* unit){return unit?unit->id:-1;}

void verifyTieAndFilter(){
 CvPlot plot; plot.terrain=plot.defenders=0;
 CvUnit first,second; first.strength=100; second.strength=200; second.id=1;
 CvSelectionGroupAI group;
 group.members.push_back(&first); group.members.push_back(&second);
 const std::set<int> ignored;
 int odds=0;
 group.human=false;
 assert(group.AI_getBestGroupAttacker(&plot,false,odds,false,0,false,false,false,ignored)==&second);
 group.human=true;
 assert(group.AI_getBestGroupAttacker(&plot,false,odds,false,0,false,false,false,ignored)==&first);
 group.human=false;
 second.attacked=true;
 strengthCalls=0;
 assert(group.AI_getBestGroupAttacker(&plot,false,odds,false,0,false,false,false,ignored)==&first);
 assert(strengthCalls==0);
 assert(group.AI_getBestGroupAttacker(&plot,false,odds,false,0,false,true,false,ignored)==&second);
}

void verifyHPScaling(){
 CvPlot p; p.terrain=0;
 CvUnit u=CvUnit();
 u.maxHP=100; u.strength=917; u.roundAdjustment=-13;
 u.info.modifiers[0]=5;
 AttackSelectionStrengthCache<CvUnit,CvPlot> cache(&p,true);
 const int health[]={100,90,90,50,0,100};
 for(size_t i=0;i<sizeof(health)/sizeof(health[0]);++i){
  u.hp=health[i];
  const int expected=u.currEffectiveStr(&p,&u);
  strengthCalls=modifierReads=0;
  assert(cache.get(&u)==expected&&strengthCalls==(i==0?1:0));
  assert(cache.modifiers(&u,attackComparisonModifiers)==5);
  assert(modifierReads==(i==0?COMBAT_COUNT:0));
 }
 assert(cache.hits()==5&&cache.misses()==1);
 u.strength=1200; p.terrain=12; u.info.modifiers[0]=19;
 AttackSelectionStrengthCache<CvUnit,CvPlot> fresh(&p,true);
 assert(fresh.get(&u)==u.currEffectiveStr(&p,&u));
 assert(fresh.modifiers(&u,attackComparisonModifiers)==19);
}

int main(){
 verifyHPScaling();
 verifyTieAndFilter();
 unsigned long oldReads=0,newReads=0,oldCalls=0,newCalls=0;
 int comparisons=0,assaults=0;
 for(int trial=0;trial<30000;++trial){
  const int count=1+rnd(200);
  std::vector<CvUnit> a(count),b;
  CvSelectionGroupAI ga,gb;
  ga.human=gb.human=rnd(2)!=0;
  for(int i=0;i<count;++i){
   CvUnit& u=a[i];
   u.id=i; u.maxHP=35+rnd(220); u.hp=1+rnd(u.maxHP); u.realHP=1+rnd(u.maxHP);
   u.strength=1+rnd(1000); u.roundAdjustment=(int)rnd(101)-50; u.first=rnd(8); u.odds=1+rnd(99);
   u.domain=rnd(2); u.collateral=rnd(100); u.targets=rnd(15); u.dead=rnd(7)==0;
   u.air=rnd(3)!=0; u.attack=rnd(3)!=0; u.blitz=rnd(2)!=0; u.made=rnd(3)==0;
   u.attacked=rnd(4)==0; u.movable=rnd(3)!=0; u.entry=rnd(3)!=0;
   u.commandFlag=rnd(7)==0; u.commodoreFlag=rnd(7)==0;
   u.commander=rnd(3)==0?&a[rnd(count)]:0; u.commodore=rnd(3)==0?&a[rnd(count)]:0;
   for(int j=0;j<3;++j)u.mods[j].m_iExtraUnitCombatModifier=(int)rnd(101)-50;
   for(int j=0;j<COMBAT_COUNT;++j)u.info.modifiers[j]=(int)rnd(101)-50;
  }
  b=a;
  for(int i=0;i<count;++i){
   if(a[i].commander)b[i].commander=&b[a[i].commander->id];
   if(a[i].commodore)b[i].commodore=&b[a[i].commodore->id];
   ga.members.push_back(&a[i]); gb.members.push_back(&b[i]);
  }
  CvPlot plotA=CvPlot();
  plotA.defenders=rnd(25); plotA.terrain=rnd(80);
  for(int i=0;i<2;++i){
   plotA.enemies[i].id=1000+i;
   plotA.enemies[i].maxHP=plotA.enemies[i].hp=100+rnd(50);
  }
  CvPlot plotB=plotA;
  const bool assault=trial>=15000;
  std::set<int> ignore;
  if(!assault)for(int i=0;i<count/7;++i)ignore.insert(rnd(count));
  const bool potential=rnd(2)!=0,force=rnd(2)!=0;
  const bool assassin=!assault&&rnd(2)!=0,surprise=!assault&&rnd(2)!=0,ignoreMade=!assault&&rnd(2)!=0;
  const bool simulate=assault||rnd(2)!=0;
  AttackSelectionStrengthCache<CvUnit,CvPlot> strengths(&plotB,count>=16);
  if(assault)++assaults;
  for(int scan=0;scan<(assault?20:1);++scan){
   int oa=-1,ob=-1; CvUnit *da=0,*db=0;
   strengthCalls=modifierReads=0;
   CvUnit* ua=ga.legacy(&plotA,potential,oa,force,simulate?&da:0,assassin,surprise,ignoreMade,ignore);
   oldCalls+=strengthCalls; oldReads+=modifierReads;
   strengthCalls=modifierReads=0;
   CvUnit* ub=assault
    ?gb.AI_getBestGroupAttackerWithCache(strengths,&plotB,potential,ob,force,&db,assassin,surprise,ignoreMade,ignore)
    :gb.AI_getBestGroupAttacker(&plotB,potential,ob,force,simulate?&db:0,assassin,surprise,ignoreMade,ignore);
   newCalls+=strengthCalls; newReads+=modifierReads;
   assert(unitID(ua)==unitID(ub)&&oa==ob&&unitID(da)==unitID(db));
   for(int i=0;i<count;++i)assert(a[i].hp==b[i].hp&&a[i].attacked==b[i].attacked);
   for(int i=0;i<2;++i)assert(plotA.enemies[i].hp==plotB.enemies[i].hp);
   ++comparisons;
   if(!ua||!da)break;
  }
 }
 assert(newCalls<oldCalls&&newReads<oldReads);
 printf("Unit-combat modifier definition reads: %lu -> %lu.\n",oldReads,newReads);
 printf("PASS %d scans (%d assault scenarios): same attacker, defender, odds, HP and attack flags.\n",comparisons,assaults);
 printf("Max-strength calls: %lu -> %lu. HP scaling reuses max strength at 100, 90, 50, 0 and restored HP.\n",oldCalls,newCalls);
}
'''

serial = [0]


def foreach(match):
    serial[0] += 1
    type_name, name, members = match.groups()
    index = 'fi%d' % serial[0]
    return 'for(size_t %s=0;%s<(%s).size();++%s){%s %s=(%s)[%s];' % (
        index, index, members, index, type_name, name, members, index)


source = re.sub(r'foreach_\((.+?)\s+(\w+), (.+?)\)\s*\{', foreach, source)
assert 'foreach_(' not in source
compile_and_run(source, 'hotspot_attack_selection')
