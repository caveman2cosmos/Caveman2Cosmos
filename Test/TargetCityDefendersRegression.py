"""Execute the real stack/plot strength queries against mixed city reinforcements."""
import subprocess
from NativeFixtureTest import ROOT, function, compile_and_run

plot = (ROOT/'Sources/CvPlot.cpp').read_text(encoding='latin1')
group = (ROOT/'Sources/CvSelectionGroupAI.cpp').read_text(encoding='latin1')
# Pin the pre-fix baseline so merging this change into master does not replace
# the legacy implementation used to reproduce the regression.
BASE_REVISION = 'dab4823fe466f3140df55de2ed2991d01dd9d7dc'
old_plot = subprocess.check_output(['git', 'show', BASE_REVISION + ':Sources/CvPlot.cpp'], cwd=ROOT).decode('latin1')
old_group = subprocess.check_output(['git', 'show', BASE_REVISION + ':Sources/CvSelectionGroupAI.cpp'], cwd=ROOT).decode('latin1')

def without_observer(source):
    observer = function(source, 'LOG_UNIT_BLOCK(4,')
    return source.replace(observer + ');', '')

fixture = r'''
#include <algorithm>
#include <vector>
#include <cassert>
#include <cstdio>
#include <climits>
#include <cstdlib>
#define MAX_INT INT_MAX
typedef int PlayerTypes; typedef int TeamTypes; typedef int DomainTypes;
enum {NO_PLAYER=-1,NO_TEAM=-1,NO_DOMAIN=-1,DOMAIN_LAND=0,DOMAIN_SEA=1,DOMAIN_AIR=2};
#define PROFILE_FUNC()
#define PROFILE_EXTRA_FUNC()
#define FAssert(x) assert(x)
#define FAssertMsg(x,msg) assert(x)
#define foreach_(decl,seq) for(decl:seq)
#define DECLARE_FLAGS(T) inline T& operator|=(T&a,T b){a=static_cast<T>(int(a)|int(b));return a;}
STRENGTH_FLAGS;
DECLARE_FLAGS(StrengthFlags::flags)
STACK_FLAGS;
DECLARE_FLAGS(StackCompare::flags)
struct Player {int team;int getTeam()const{return team;}} players[8];
#define GET_PLAYER(x) players[x]
bool wars[8][8];
bool atWar(int a,int b){return a>=0&&b>=0&&wars[a][b];}
struct Globals {int getDefineINT(const char*)const{return 10;}}GC;
struct CvCity {};
struct CvPlot;
struct CvUnit {
 int owner=1,domain=DOMAIN_LAND,strength=100,collateral=0;bool npc=false,dead=false,delayed=false,defend=true,invisible=false,hostileToCity=false;
 int getOwner()const{return owner;}int getTeam()const{return players[owner].team;}
 bool isNPC()const{return npc;}bool isDead()const{return dead;}bool isDelayedDeath()const{return delayed;}
 bool canDefend(const CvPlot*)const{return defend;}
 bool isInvisible(int,bool)const{return invisible;}
 bool isEnemy(int team,const CvPlot*)const{return hostileToCity||atWar(getTeam(),team);}
 bool isPotentialEnemy(int team,const CvPlot*)const{return atWar(getTeam(),team);}
 int getDomainType()const{return domain;}
 int currEffectiveStr(const CvPlot*,const CvUnit*)const{return strength;}
 int collateralDamage()const{return collateral;}int collateralDamageMaxUnits()const{return 2;}int baseCombatStr()const{return 100;}
};
std::vector<const CvPlot*> board;
struct CvPlot {
 int x=0,y=0,team=1;bool city=true,water=false;std::vector<const CvUnit*> roster;
 int getTeam()const{return team;}CvCity*getPlotCity()const{return city?(CvCity*)this:NULL;}
 bool isWater()const{return water;}
 const std::vector<const CvUnit*>&units()const{return roster;}
 std::vector<const CvPlot*> rect(int rx,int ry)const{
  std::vector<const CvPlot*>r;for(auto p:board)if(std::abs(p->x-x)<=rx&&std::abs(p->y-y)<=ry)r.push_back(p);return r;}
 int AI_sumStrength(PlayerTypes,PlayerTypes,DomainTypes,StrengthFlags::flags,int)const;
 int AI_sumStrengthLegacy(PlayerTypes,PlayerTypes,DomainTypes,StrengthFlags::flags,int)const;
};
HELPER
PLOT_QUERY
OLD_PLOT_QUERY
struct CvSelectionGroupAI {
 int owner=0,attack=1000,domain=DOMAIN_LAND;
 int getOwner()const{return owner;}int getHeadOwner()const{return 0;}int getDomainType()const{return domain;}
 int AI_sumStrength(const CvPlot*,int,StackCompare::flags)const{return attack;}
 int AI_compareStacks(const CvPlot*,StackCompare::flags,int)const;
 int AI_compareStacksLegacy(const CvPlot*,StackCompare::flags,int)const;
};
STACK_QUERY
OLD_STACK_QUERY
void war(int a,int b,bool v=true){wars[a][b]=wars[b][a]=v;}
int main(){
 for(int i=0;i<8;++i)players[i].team=i;
 players[6].team=0;players[7].team=1; // Same-team players must follow team diplomacy.
 war(0,1);war(0,2);war(0,4);war(1,4);war(0,5);war(1,5);
 CvSelectionGroupAI army;CvPlot city,near,outside;near.x=2;outside.x=3;board={&city,&near,&outside};
 CvUnit egypt,ally,own,barb,neutral,egyptEnemy;
 ally.owner=2;own.owner=0;barb.owner=5;barb.npc=true;neutral.owner=3;egyptEnemy.owner=4;
 own.strength=2000;barb.strength=700;neutral.strength=900;egyptEnemy.strength=800;
 city.roster={&egypt};near.roster={&ally,&own,&barb,&neutral,&egyptEnemy};outside.roster={&egypt};
 auto potential=StackCompare::PotentialEnemy;
 assert(army.AI_compareStacksLegacy(&city,potential,2)==21); // 1000 / 4600: own and unrelated troops inflated defense.
 assert(army.AI_compareStacks(&city,potential,2)==500); // Only Egypt + its eligible co-belligerent.
 assert(army.AI_compareStacks(&city,potential,0)==1000);
 assert(army.AI_compareStacks(&city,static_cast<StackCompare::flags>(potential|StackCompare::Fast),2)==500);
 // Nearby units contribute at full strength: no path or arrival-time discount.
 assert(city.AI_sumStrength(NO_PLAYER,0,DOMAIN_LAND,StrengthFlags::TargetCityDefenders,2)==200);
 // Egypt's own team remains a valid prospective defender before declaration.
 war(0,1,false);assert(army.AI_compareStacks(&city,potential,2)==500);war(0,1);
 // Barbarian cities retain their own defenders; unrelated NPCs do not reinforce Egypt.
 city.team=5;city.roster={&barb};near.roster.clear();
 assert(army.AI_compareStacks(&city,potential,2)==142);
 city.team=1;
 // Exercise real filters through the real callers: owner/team, casualties,
 // civilians/cargo, visibility, domain, preparation/war and fast paths.
 int cases=0;
 for(int owner=0;owner<8;++owner)for(int bits=0;bits<32;++bits)for(int prep=0;prep<2;++prep)for(int fast=0;fast<2;++fast){
  CvUnit unit;unit.owner=owner;unit.npc=owner==5;unit.dead=bits&1;unit.delayed=bits&2;
  unit.defend=!(bits&4);unit.invisible=bits&8;unit.domain=(bits&16)?DOMAIN_SEA:DOMAIN_LAND;
  city.roster={&unit};board={&city};war(0,1,!prep);
  int team=players[owner].team;
  bool eligible=team!=0&&(team==1||(!unit.npc&&atWar(team,0)&&!atWar(team,1)))
   &&!(bits&15)&&unit.domain==DOMAIN_LAND;
  auto flags=static_cast<StackCompare::flags>((prep?StackCompare::PotentialEnemy:0)|(fast?StackCompare::Fast:0));
  assert(army.AI_compareStacks(&city,flags,2)==(eligible?1000:100000));
  // No behavior change to generic plot-strength queries without the new flag.
  for(int f=0;f<16;++f){auto sf=static_cast<StrengthFlags::flags>(f);
   assert(city.AI_sumStrength(NO_PLAYER,0,DOMAIN_LAND,sf,2)==city.AI_sumStrengthLegacy(NO_PLAYER,0,DOMAIN_LAND,sf,2));}
  // Non-city stack comparisons retain all previous flags and behavior.
  city.city=false;
  assert(army.AI_compareStacks(&city,flags,2)==army.AI_compareStacksLegacy(&city,flags,2));city.city=true;
  ++cases;
 }
 war(0,1);CvUnit hidden;hidden.owner=2;hidden.hostileToCity=true;city.roster={&hidden};
 assert(army.AI_compareStacks(&city,potential,2)==100000);
 puts("PASS actual pre-fix mixed-stack inflation reproduced; own/team, NPC, neutral, target enemies, eligible allies, pre-war targets, barbarian cities and full radius-two reinforcement filtering");
 printf("PASS %d eligibility/fast/preparation cases; generic plot queries and non-city comparisons unchanged\n",cases);
}
'''
fixture = fixture.replace('STRENGTH_FLAGS', function((ROOT/'Sources/CvPlot.h').read_text(), 'struct StrengthFlags'))
fixture = fixture.replace('STACK_FLAGS', function((ROOT/'Sources/CvSelectionGroup.h').read_text(), 'struct StackCompare'))
fixture = fixture.replace('HELPER', function(plot, 'static bool isTargetCityDefender('))
fixture = fixture.replace('OLD_PLOT_QUERY', function(old_plot, 'int CvPlot::AI_sumStrength(').replace('CvPlot::AI_sumStrength(', 'CvPlot::AI_sumStrengthLegacy('))
fixture = fixture.replace('PLOT_QUERY', function(plot, 'int CvPlot::AI_sumStrength('))
fixture = fixture.replace('OLD_STACK_QUERY', without_observer(function(old_group, 'int CvSelectionGroupAI::AI_compareStacks(')).replace('CvSelectionGroupAI::AI_compareStacks(', 'CvSelectionGroupAI::AI_compareStacksLegacy(').replace('pPlot->AI_sumStrength(', 'pPlot->AI_sumStrengthLegacy('))
fixture = fixture.replace('STACK_QUERY', without_observer(function(group, 'int CvSelectionGroupAI::AI_compareStacks(')))
compile_and_run(fixture, 'TargetCityDefenders')

# This correction changes who is counted, not the difficulty safety margin or
# the radius/bombard estimate used by the tactical attack decision.
attack = function((ROOT/'Sources/CvUnitAI.cpp').read_text(encoding='latin1'), 'void CvUnitAI::AI_attackCityMove(')
old_attack = function(subprocess.check_output(['git','show',BASE_REVISION + ':Sources/CvUnitAI.cpp'],cwd=ROOT).decode('latin1'), 'void CvUnitAI::AI_attackCityMove(')
start='int iAttackRatio = std::max(100, GC.getBBAI_ATTACK_CITY_STACK_RATIO());'
end='LOG_UNIT_BLOCK(3, {'
assert attack[attack.index(start):attack.index(end,attack.index(start))] == old_attack[old_attack.index(start):old_attack.index(end,old_attack.index(start))]
print('PASS attack threshold, radius and bombard assessment unchanged from master')
