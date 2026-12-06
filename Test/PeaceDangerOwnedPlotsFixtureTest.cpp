// Controlled worlds for the extracted production counting and owned index.
#include <algorithm>
#include <cassert>
#include <cstdio>
#include <cstdlib>
#include <vector>
#undef assert
#define assert(test) do { if (!(test)) { printf("FAIL line %d: %s\n", __LINE__, #test); std::exit(1); } } while (0)
typedef int PlayerTypes;
typedef int TeamTypes;
enum { MAX_PLAYERS=12, MAX_TEAMS=6, NO_PLAYER=-1, NO_TEAM=-1 };
#define PROFILE_FUNC()
#define FASSERT_NOT_NEGATIVE(x) assert((x)>=0)
#define FASSERT_BOUNDS(lo,hi,x) assert((x)>=(lo) && (x)<(hi))
#define foreach_(item,seq) for (size_t ix=0; ix<(seq).size(); ++ix) for (bool once=true; once; once=false) for (item=(seq)[ix]; once; once=false)
#include "OwnedPlotIndex.h"
struct CvArea { int id; };
struct CvPlot;
struct CvPlayer { int team; int getTeam() const { return team; } } players[MAX_PLAYERS];
#define GET_PLAYER(p) players[(p)]
bool wars[MAX_TEAMS][MAX_TEAMS];
bool atWar(int a, int b) { return wars[a][b]; }
unsigned plotReads=0, plotCounts=0, unitVisits=0;
struct CvUnit {
    int owner, combatOwner;
    bool dead, animal, defends;
    unsigned invisible, coexist, incursion;
    CvPlot* position;
    bool isDead() const { ++unitVisits; return dead; }
    bool isAnimal() const { return animal; }
    bool canDefend() const { return defends; }
    bool isInvisible(int team, bool) const { return (invisible & (1u<<team))!=0; }
    bool canCoexistWithTeam(int team) const { return (coexist & (1u<<team))!=0; }
    int getCombatOwner(int, const CvPlot*) const { return combatOwner<0 ? owner : combatOwner; }
    int getOwner() const { return owner; }
    int getTeam() const { return GET_PLAYER(owner).getTeam(); }
    CvPlot* plot() const { return position; }
};
namespace TerritoryIncursions {
    bool targetFor(const CvUnit& unit, int team) { return (unit.incursion & (1u<<team))!=0; }
}
typedef bool (*ConstPlotUnitFunc)(const CvUnit*,int,int,const CvUnit*);
bool PUF_isVisible(const CvUnit*,int,int,const CvUnit* = NULL);
bool PUF_canDefend(const CvUnit*,int=0,int=0,const CvUnit* = NULL);
bool PUF_isEnemy(const CvUnit*,int,int,const CvUnit* = NULL);
bool PUF_canDefendEnemyNoAnimal(const CvUnit*,int,int,const CvUnit* = NULL);
struct CvPlot {
    int id, m_eOwner;
    CvArea* region;
    std::vector<const CvUnit*> occupants;
    int getOwner() const { return m_eOwner; }
    int getTeam() const { return m_eOwner<0 ? NO_TEAM : GET_PLAYER(m_eOwner).getTeam(); }
    int getX() const { return id; }
    int getY() const { return 0; }
    CvArea* area() const { return region; }
    const std::vector<const CvUnit*>& units() const { return occupants; }
    std::vector<const CvPlot*> rect(int,int) const { assert(false); return std::vector<const CvPlot*>(); }
    int plotCount(ConstPlotUnitFunc,int,int,const CvUnit*,int,int,ConstPlotUnitFunc,int,int=0,int=0) const;
    void assign(PlayerTypes eNewValue);
};
struct CvMap {
    int id;
    std::vector<CvPlot> tiles;
    std::vector<CvArea> regions;
    OwnedPlotIndex m_ownedPlotIndex;
    int getType() const { return id; }
    bool plotsInitialized() const { return !tiles.empty(); }
    int numPlots() const { return (int)tiles.size(); }
    CvPlot* plotByIndex(int index) const { ++plotReads; return const_cast<CvPlot*>(&tiles[index]); }
    int plotNum(int x,int y) const { assert(y==0); return x; }
    void rebuildOwnedPlotIndex();
    const std::vector<int>& getOwnedPlotIndices(int) const;
    void updateOwnedPlotIndex(const CvPlot&,int);
} maps[2];
int currentMap=0;
struct Globals { CvMap& getMap() { return maps[currentMap]; } } GC;
struct CvTeam {
    int id;
    int getID() const { return id; }
    int getLeaderID() const { for (int p=0; p<MAX_PLAYERS; ++p) if (players[p].team==id) return p; return 0; }
    int countEnemyDangerByArea(const CvArea*,int) const;
    int countEnemyDanger(int) const;
} teams[MAX_TEAMS];
// EXTRACTED_PRODUCTION
unsigned seed=0x183681, comparisons=0;
unsigned rnd(unsigned n) { seed=1664525u*seed+1013904223u; return (seed>>8)%n; }
std::vector<CvUnit> units[2];
void moveUnit(int mapId, int index, int destination) {
    CvUnit& unit=units[mapId][index];
    std::vector<const CvUnit*>& previous=unit.position->occupants;
    previous.erase(std::find(previous.begin(),previous.end(),&unit));
    unit.position=&maps[mapId].tiles[destination];
    unit.position->occupants.push_back(&unit);
}
void setup(int which, int plots, int areas, int unitCount) {
    CvMap& map=maps[which]; map.m_ownedPlotIndex.clear(); map.id=which;
    map.tiles.clear(); map.tiles.resize(plots); map.regions.resize(areas);
    for (int a=0; a<areas; ++a) map.regions[a].id=a;
    for (int i=0; i<plots; ++i) {
        CvPlot& plot=map.tiles[i]; plot.id=i; plot.m_eOwner=(int)rnd(MAX_PLAYERS+1)-1;
        plot.region=&map.regions[rnd(areas)];
    }
    units[which].clear(); units[which].resize(unitCount);
    for (int i=0; i<unitCount; ++i) {
        CvUnit& unit=units[which][i]; unit.owner=rnd(MAX_PLAYERS);
        unit.combatOwner=rnd(7)==0 ? (int)rnd(MAX_PLAYERS) : -1;
        unit.dead=rnd(19)==0; unit.animal=rnd(4)==0; unit.defends=rnd(5)!=0;
        unit.invisible=rnd(64); unit.coexist=rnd(64)&rnd(64); unit.incursion=rnd(64)&rnd(64);
        unit.position=&map.tiles[rnd(plots)]; unit.position->occupants.push_back(&unit);
    }
}
void check() {
    CvMap& map=GC.getMap();
    for (int p=0; p<MAX_PLAYERS; ++p) {
        std::vector<int> expected;
        for (int i=0; i<map.numPlots(); ++i) if (map.tiles[i].getOwner()==p) expected.push_back(i);
        assert(map.getOwnedPlotIndices(p)==expected);
    }
    for (int team=0; team<MAX_TEAMS; ++team) for (int enemy=NO_TEAM; enemy<MAX_TEAMS; ++enemy) {
        plotReads=plotCounts=unitVisits=0;
        int expected=0;
        for (size_t a=0; a<map.regions.size(); ++a)
            expected+=teams[team].countEnemyDangerByArea(&map.regions[a],enemy);
        assert(plotReads==map.tiles.size()*map.regions.size());
        const unsigned oldCounts=plotCounts, oldUnitVisits=unitVisits;
        plotReads=plotCounts=unitVisits=0;
        assert(teams[team].countEnemyDanger(enemy)==expected);
        assert(plotReads==oldCounts && plotCounts==oldCounts && unitVisits==oldUnitVisits);
        ++comparisons;
    }
}
void livePredicates() {
    currentMap=0; setup(0,4,2,6);
    for (int i=0; i<4; ++i) maps[0].tiles[i].assign(i==3 ? MAX_PLAYERS-1 : i);
    for (int i=0; i<6; ++i) {
        CvUnit& unit=units[0][i]; moveUnit(0,i,0);
        unit.owner=2; unit.combatOwner=-1; unit.dead=unit.animal=false; unit.defends=true;
        unit.invisible=unit.coexist=unit.incursion=0;
    }
    assert(teams[0].countEnemyDanger(1)==6);
    units[0][0].dead=true; units[0][1].animal=true; units[0][2].defends=false;
    units[0][3].invisible=1; units[0][4].coexist=1;
    assert(teams[0].countEnemyDanger(1)==1);
    wars[0][1]=wars[1][0]=false;
    assert(teams[0].countEnemyDanger(1)==0);
    units[0][5].incursion=1;
    assert(teams[0].countEnemyDanger(1)==1 && teams[0].countEnemyDanger(2)==0);
    units[0][5].incursion=0; units[0][5].combatOwner=0; wars[0][1]=wars[1][0]=true;
    assert(teams[0].countEnemyDanger(1)==0);
    units[0][5].combatOwner=-1; moveUnit(0,5,1);
    assert(teams[0].countEnemyDanger(1)==1);
    maps[0].tiles[1].assign(2); assert(teams[0].countEnemyDanger(1)==0);
    maps[0].tiles[1].assign(1); assert(teams[0].countEnemyDanger(1)==1);
    players[1].team=5; assert(teams[0].countEnemyDanger(1)==0);
    players[1].team=0; assert(teams[0].countEnemyDanger(1)==1);
    moveUnit(0,5,3); assert(teams[5].countEnemyDanger(1)==1);
    check();
}
int main() {
    for (int t=0; t<MAX_TEAMS; ++t) {
        teams[t].id=t; for (int b=0; b<MAX_TEAMS; ++b) wars[t][b]=t!=b;
    }
    for (int p=0; p<MAX_PLAYERS; ++p) players[p].team=p/2;
    livePredicates();
    setup(0,256,8,220); setup(1,192,11,200);
    currentMap=0; plotReads=0; maps[0].getOwnedPlotIndices(0); assert(plotReads==256);
    check();
    for (int i=0; i<1000; ++i) {
        currentMap=i%2; CvMap& map=GC.getMap(); int event=i%9;
        if (event==0) map.tiles[rnd(map.tiles.size())].assign((int)rnd(MAX_PLAYERS+1)-1);
        else if (event==1) moveUnit(currentMap,rnd(units[currentMap].size()),rnd(map.tiles.size()));
        else if (event==2) { CvUnit& u=units[currentMap][rnd(units[currentMap].size())]; u.invisible^=1u<<rnd(MAX_TEAMS); u.dead=!u.dead; }
        else if (event==3) { CvUnit& u=units[currentMap][rnd(units[currentMap].size())]; u.animal=!u.animal; u.defends=!u.defends; u.coexist^=1u<<rnd(MAX_TEAMS); }
        else if (event==4) { int a=rnd(MAX_TEAMS),b=rnd(MAX_TEAMS); wars[a][b]=wars[b][a]=a!=b&&!wars[a][b]; }
        else if (event==5) players[rnd(MAX_PLAYERS)].team=rnd(MAX_TEAMS);
        else if (event==6) map.m_ownedPlotIndex.clear();
        else if (event==7) { CvUnit& u=units[currentMap][rnd(units[currentMap].size())]; u.incursion^=1u<<rnd(MAX_TEAMS); u.combatOwner=(int)rnd(MAX_PLAYERS+1)-1; }
        else {
            CvPlot& plot=map.tiles[rnd(map.tiles.size())]; int owner=plot.getOwner();
            for (int n=0; n<100; ++n) plot.assign(rnd(MAX_PLAYERS)); plot.assign(owner);
            plot.region=&map.regions[rnd(map.regions.size())];
        }
        check();
    }
    for (int p=0; p<MAX_PLAYERS; ++p) players[p].team=p/2;
    currentMap=0;
    for (size_t i=0; i<maps[0].tiles.size(); ++i) maps[0].tiles[i].assign(NO_PLAYER);
    check();
    for (size_t i=0; i<maps[0].tiles.size(); ++i) maps[0].tiles[i].assign(i%2);
    check();
    setup(0,0,0,0); check();
    printf("PASS %u full-area-sum/indexed comparisons: live predicates, moves, captures, neutral plots, "
           "shared teams, NPC slots, war/peace, incursions, combat owners, resets and two maps; "
           "one warm read per owned plot and identical plotCount/unit visits.\n",comparisons);
}
