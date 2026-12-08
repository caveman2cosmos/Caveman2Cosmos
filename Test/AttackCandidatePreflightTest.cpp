// The runner extracts the actual production preflight and AI_anyAttack prelude.
// These lightweight objects supply query answers; no selector is reimplemented.
#include <cassert>
#include <cstdio>
#include <vector>
#include <boost155/foreach.hpp>
#define foreach_ BOOST_155_FOREACH
#define PROFILE_FUNC() ((void)0)
#define FAssert assert
enum { DOMAIN_LAND, DOMAIN_SEA, DOMAIN_AIR, DOMAIN_IMMOBILE, NO_PLAYER=-1, NO_IMPROVEMENT=-1 };
typedef int ImprovementTypes;
namespace MoveCheck { enum { Attack=1, DeclareWar=2, IgnoreLocation=4 }; }
struct CvPlot;
struct CvUnit {
    bool movable,attacker,entry;
    CvUnit():movable(true),attacker(true),entry(true){}
    bool canMove()const{return movable;}
    bool canAttack()const{return attacker;}
    bool canEnterPlot(const CvPlot*,int flags)const{
        assert(flags==(MoveCheck::Attack|MoveCheck::DeclareWar|MoveCheck::IgnoreLocation));return entry;
    }
};
struct CvPlot {
    bool city,enemy,groupEntry,claimable,war;
    int team,owner,improvement,region,targets;
    mutable int rectCalls,lastRange;
    std::vector<CvPlot*> tiles;
    CvPlot():city(false),enemy(false),groupEntry(true),claimable(false),war(false),
        team(0),owner(0),improvement(NO_IMPROVEMENT),region(0),targets(1),rectCalls(0),lastRange(-1){}
    bool isCity(bool)const{return city;}
    bool isVisibleEnemyUnit(const CvUnit*)const{return enemy;}
    int getTeam()const{return team;}
    int getOwner()const{return owner;}
    int getNumVisibleEnemyTargetUnits(const CvUnit*)const{return targets;}
    int area()const{return region;}
    int getImprovementType()const{return improvement;}
    const std::vector<CvPlot*>& rect(int x,int y)const{
        assert(x==y);++rectCalls;lastRange=x;return tiles;
    }
};
struct Group {
    std::vector<CvUnit*> members;
    const std::vector<CvUnit*>& units()const{return members;}
    bool canEnterOrAttackPlot(const CvPlot* p,bool declareWar)const{assert(declareWar);return p->groupEntry;}
};
struct Improvement {int culture;int getCulture()const{return culture;}};
struct Globals {
    Improvement values[2];
    Globals(){values[0].culture=0;values[1].culture=1;}
    const Improvement& getImprovementInfo(int i)const{assert(i>=0&&i<2);return values[i];}
} GC;
struct CvUnitAI: CvUnit {
    int domain;
    bool claimAbility,ambush,ranged;
    int ambushCalls,rangedCalls,searchStarts;
    Group group;CvPlot origin;
    CvUnitAI():domain(DOMAIN_LAND),claimAbility(false),ambush(false),ranged(false),
        ambushCalls(0),rangedCalls(0),searchStarts(0){group.members.push_back(this);}
    int getDomainType()const{return domain;}
    const Group* getGroup()const{return &group;}
    const CvPlot* plot()const{return &origin;}
    int area()const{return origin.area();}
    bool canClaimTerritory(const CvPlot* p)const{return claimAbility&&(!p||p->claimable);}
    bool potentialWarAction(const CvPlot* p)const{return p->war;}
    bool AI_potentialEnemy(int team)const{return team==1;}
    bool AI_ambush(int){++ambushCalls;return ambush;}
    bool AI_rangeAttack(int){++rangedCalls;return ranged;}
    int AI_searchRange(int range)const{return range;}
    bool AI_hasLocalAttackCandidate(int,int,bool);
    bool AI_anyAttackTestPrelude(int,int,int,bool,bool);
    bool AI_anyAttackWithoutPreflightTestPrelude(int,int,int,bool,bool);
};

#include "AttackCandidatePreflightActual.inc"

static unsigned checks=0;
static void check(bool condition){assert(condition);++checks;}
static bool candidate(CvUnitAI& unit,int minimum=0,bool cities=true){
    return unit.AI_hasLocalAttackCandidate(3,minimum,cities);
}
int main(){
    CvPlot enemy;enemy.enemy=true;
    {CvUnitAI u;check(!candidate(u));}
    // A defensive leader must not hide a mobile attacker elsewhere in the group.
    {CvUnitAI u;u.attacker=false;u.origin.tiles.push_back(&enemy);
     check(!candidate(u));check(u.origin.rectCalls==0);
     CvUnit other;other.movable=false;u.group.members.push_back(&other);check(!candidate(u));
     other.movable=true;check(candidate(u));other.entry=false;check(!candidate(u));}
    {CvUnitAI u;u.origin.tiles.push_back(&enemy);check(candidate(u));
     check(!candidate(u,2));check(candidate(u,1));check(candidate(u,-1));
     enemy.groupEntry=false;check(!candidate(u));enemy.groupEntry=true;}
    CvPlot city;city.city=true;city.team=1;
    {CvUnitAI u;u.origin.tiles.push_back(&city);check(candidate(u));check(!candidate(u,0,false));
     city.team=0;check(!candidate(u));city.team=1;}
    {CvUnitAI u;u.domain=DOMAIN_SEA;u.origin.tiles.push_back(&enemy);check(candidate(u));
     enemy.groupEntry=false;check(!candidate(u));enemy.groupEntry=true;}
    // Fort claims are independent of attack strength, minimum stack and city policy.
    CvPlot fort;fort.improvement=1;fort.owner=NO_PLAYER;fort.claimable=true;
    {CvUnitAI u;u.attacker=false;u.claimAbility=true;u.origin.tiles.push_back(&fort);
     check(candidate(u,100,false));fort.owner=1;check(!candidate(u));
     fort.war=true;check(candidate(u));fort.region=1;check(!candidate(u));fort.region=0;
     fort.improvement=0;check(!candidate(u));fort.improvement=1;
     fort.claimable=false;check(!candidate(u));fort.claimable=true;fort.war=false;fort.owner=NO_PLAYER;}
    {CvUnitAI u;u.claimAbility=true;check(!candidate(u));}
    // Exercise the actual integration prelude, not a copied ordering assertion.
    {CvUnitAI u;u.attacker=false;u.ambush=true;
     check(u.AI_anyAttackTestPrelude(1,70,0,true,false));
     check(u.ambushCalls==1&&u.rangedCalls==0&&u.searchStarts==0);}
    {CvUnitAI u;u.attacker=false;u.ranged=true;
     check(u.AI_anyAttackTestPrelude(1,70,0,true,false));
     check(u.ambushCalls==1&&u.rangedCalls==1&&u.searchStarts==0);}
    {CvUnitAI u;check(!u.AI_anyAttackTestPrelude(0,70,0,true,false));
     check(u.ambushCalls==1&&u.rangedCalls==0&&u.searchStarts==0);}
    {CvUnitAI u;u.origin.tiles.push_back(&enemy);u.AI_anyAttackTestPrelude(7,70,0,true,true);
     check(u.origin.lastRange==1&&u.searchStarts==1);}
    {CvUnitAI u;u.origin.tiles.push_back(&enemy);u.AI_anyAttackTestPrelude(3,70,0,true,false);
     check(u.origin.lastRange==3&&u.searchStarts==1);}
    {CvUnitAI u;u.attacker=false;u.claimAbility=true;u.origin.tiles.push_back(&fort);
     u.AI_anyAttackTestPrelude(3,70,100,false,false);check(u.searchStarts==1);}
    {CvUnitAI u;u.domain=DOMAIN_AIR;u.AI_anyAttackTestPrelude(3,70,0,true,false);
     check(u.searchStarts==1&&u.origin.rectCalls==0);}
    // Metamorphic check: adding non-targets cannot hide a valid enemy target.
    for(int before=0;before<16;++before)for(int after=0;after<16;++after){
        CvUnitAI u;CvPlot empty;
        u.origin.tiles.assign(before,&empty);u.origin.tiles.push_back(&enemy);
        u.origin.tiles.insert(u.origin.tiles.end(),after,&empty);check(candidate(u));
    }
    // Deterministic avoided-work check at the real reachable-set construction boundary.
    // No synthetic flood cost or wall-time threshold is used.
    const int attempts=1000;
    CvPlot empty;CvUnitAI baseline,filtered;
    baseline.origin.tiles.assign(361,&empty);filtered.origin.tiles.assign(361,&empty);
    for(int i=0;i<attempts;++i){
        baseline.AI_anyAttackWithoutPreflightTestPrelude(9,70,0,true,false);
        filtered.AI_anyAttackTestPrelude(9,70,0,true,false);
    }
    check(baseline.searchStarts==attempts);check(filtered.searchStarts==0);
    CvUnitAI noAttacker;noAttacker.attacker=false;
    for(int i=0;i<attempts;++i)noAttacker.AI_anyAttackTestPrelude(9,70,0,true,false);
    check(noAttacker.searchStarts==0&&noAttacker.origin.rectCalls==0);
    std::printf("PASS %u checks: production preflight, ambush/ranged ordering, mixed groups, targets and fort claims\n",checks);
    std::printf("AVOIDED_WORK empty searches: %d -> %d reachable-set construction entries (%d attempts)\n",baseline.searchStarts,filtered.searchStarts,attempts);
    std::printf("AVOIDED_WORK no mobile attacker: %d reachable-set entries, %d candidate scans\n",noAttacker.searchStarts,noAttacker.origin.rectCalls);
    return 0;
}
