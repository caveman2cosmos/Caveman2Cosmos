#include <algorithm>
#include <cassert>
#include <climits>
#include <cstdio>
#include <map>
#include <set>
#include <vector>
#include <boost155/foreach.hpp>
typedef int UnitTypes;
typedef int BuildingTypes;
typedef int PropertyTypes;
typedef unsigned int uint32_t;
typedef __int64 int64_t;
enum { NO_UNIT=-1,NO_PROPERTY=-1,NUM_UNITS=8,NUM_BUILDINGS=4,MAX_INT=INT_MAX,
       ORDER_TRAIN=1,UNITAI_CITY_YIELD_SUPPORT=2,UNITAI_ESCORT=3,
       MISSION_SKIP=4,MISSIONAI_WAIT_FOR_ESCORT=5,LOW_PRIORITY_ESCORT_PRIORITY=100,
       DEFENSIVE_UNITCAPABILITIES=1,LEADER_PRIORITY_MAX=100,
       CONTRACTUAL_STATE_NONE=0,CONTRACTUAL_STATE_AWAITING_ANSWER=1 };
#define foreach_ BOOST_155_FOREACH
#define PROFILE_FUNC() ((void)0)
#define GET_PLAYER(p) players[p]
#define GET_TEAM(t) teams[t]
unsigned checks=0;int unitTypeReads=0,presenceScans=0;
#define CHECK(c) do {++checks;assert(c);} while(0)
struct CvUnit;struct CvUnitAI;struct CvCity;struct CvCityAI;
struct GameObject {bool valid;GameObject():valid(true){}};
struct BoolExpr {bool evaluate(const GameObject* o)const{return o->valid;}};
struct CvBuildingInfo {
    int unit,property,nativeValue;bool automatic,civic,map;
    const BoolExpr* condition;
    CvBuildingInfo():unit(NO_UNIT),property(NO_PROPERTY),nativeValue(0),automatic(false),civic(true),map(true),condition(NULL){}
    int getUnitPresenceType()const{return unit;}
    bool isAutoBuildOnUnitPresence()const{return unit!=NO_UNIT;}
    bool isRequiresActiveCivics()const{return civic;}
    const BoolExpr* getConstructCondition()const{return condition;}
};
struct Game {bool initialized;int turn,randomValue,randomCalls;Game():initialized(true),turn(10),randomValue(0),randomCalls(0){}
    bool isFinalInitialized()const{return initialized;}
    int getGameTurn()const{return turn;}
    int getSorenRandNum(int,const char*){++randomCalls;return randomValue;}
};
struct Globals {
    CvBuildingInfo buildings[NUM_BUILDINGS];Game game;
    std::vector<int> m_unitPresenceBuildings;
    std::vector<std::vector<int> > m_unitPresenceBuildingIndices;
    int getNumUnitInfos()const{return NUM_UNITS;}int getNumBuildingInfos()const{return NUM_BUILDINGS;}
    const CvBuildingInfo&getBuildingInfo(int n)const{return buildings[n];}
    const std::vector<int>&getUnitPresenceBuildings()const{return m_unitPresenceBuildings;}
    const std::vector<int>&getUnitPresenceBuildingIndices(int n)const{return m_unitPresenceBuildingIndices[n];}
    Game&getGame(){return game;}
    void rebuildPresenceIndex();
} GC;
struct CvPlot {unsigned m_stackSupportRevision;CvCity* city;std::vector<const CvUnit*> residents;CvPlot():m_stackSupportRevision(0),city(NULL){}
    void invalidateStackSupport(const CvUnit* presenceUnit=NULL);
    CvCity*getPlotCity()const{return city;}
    const std::vector<const CvUnit*>&units()const{++presenceScans;return residents;}
};
bool isMapCategory(const CvPlot&,const CvBuildingInfo&b){return b.map;}
struct Team {bool obsolete[NUM_BUILDINGS];Team(){std::fill_n(obsolete,static_cast<int>(NUM_BUILDINGS),false);}
    bool isObsoleteBuilding(int b)const{return obsolete[b];}} teams[2];
struct Broker {int requests;const CvUnit* join;
    Broker():requests(0),join(NULL){}
    void advertiseWork(int,int,int,int,const CvUnit*u,int role){CHECK(role==UNITAI_ESCORT);join=u;++requests;}
};
struct CvPlayer {bool human,active;Broker broker;int trades,m_iCoastalTradeRoutes,m_iTradeRoutes,m_iForceAllTradeRoutes;
    CvPlayer():human(true),active(true),trades(0),m_iCoastalTradeRoutes(0),m_iTradeRoutes(0),m_iForceAllTradeRoutes(0){}
    bool hasValidCivics(int)const{return active;}
    bool isHumanPlayer()const{return human;}
    Broker&getContractBroker(){return broker;}
    void updateTradeRoutes(){++trades;}
    void changeCoastalTradeRoutes(int);void changeTradeRoutes(int);void changeForceAllTradeRoutes(int);
} players[2];
struct Group {std::vector<const CvUnit*> members;int missions,mission,missionAI;
    Group():missions(0),mission(0),missionAI(0){}
    const std::vector<const CvUnit*>&units()const{return members;}
    void pushMission(int m,int=-1,int=-1,int=0,bool=false,bool=false,int ai=0){++missions;mission=m;missionAI=ai;}
};
struct CvUnit {int owner,type;bool cargo,dead,delayed,temp,defender;CvPlot*tile;
    CvUnit(int t=0):owner(0),type(t),cargo(false),dead(false),delayed(false),temp(false),defender(false),tile(NULL){}
    int getUnitType()const{++unitTypeReads;return type;}int getOwner()const{return owner;}
    bool isCargo()const{return cargo;}bool isDead()const{return dead;}
    bool isDelayedDeath()const{return delayed;}bool isTempUnit()const{return temp;}
    bool canDefend()const{return defender&&!cargo;}
    CvPlot*plot()const{return tile;}
};
struct CvUnitAI:CvUnit {Group group;int m_contractualState,m_contractsLastEstablishedTurn,leader,cancelled,retreats;bool retreatResult;
    CvUnitAI(int t=0):CvUnit(t),m_contractualState(0),m_contractsLastEstablishedTurn(-1),leader(0),cancelled(0),retreats(0),retreatResult(true){group.members.push_back(this);}
    Group*getGroup(){return &group;}
    int getX()const{return 0;}int getY()const{return 0;}
    void AI_setLeaderPriority(int n){leader=n;}
    void contractFulfilled(){++cancelled;m_contractualState=0;m_contractsLastEstablishedTurn=-1;}
    bool AI_retreatToCity(){++retreats;return retreatResult;}
    void AI_unitPresenceMove();
};
struct CvCity {int owner,transitions,tradeUpdates,m_iExtraTradeRoutes,m_iTradeRouteModifier,m_iForeignTradeRouteModifier;
    bool present[NUM_BUILDINGS];CvPlot tile;GameObject object;
    CvCity():owner(0),transitions(0),tradeUpdates(0),m_iExtraTradeRoutes(0),m_iTradeRouteModifier(0),m_iForeignTradeRouteModifier(0){tile.city=this;std::fill_n(present,static_cast<int>(NUM_BUILDINGS),false);}
    int getOwner()const{return owner;}int getTeam()const{return owner;}
    CvPlot*plot()const{return const_cast<CvPlot*>(&tile);}
    const GameObject*getGameObject()const{return &object;}
    bool hasBuilding(int b)const{return present[b];}
    void changeHasBuilding(int b,bool value){CHECK(present[b]!=value);present[b]=value;++transitions;}
    void updateUnitPresenceBuildings();
    void updateTradeRoutes(){++tradeUpdates;}
    void changeExtraTradeRoutes(int);void changeTradeRouteModifier(int);void changeForeignTradeRouteModifier(int);
};
struct CvChecksum {unsigned value;CvChecksum():value(0){}void add(int n){value=value*31+n;}int get()const{return value;}};
struct CvCityAI:CvCity {std::map<int,int> m_buildValueCache;int uncached,orders,chosen,queuedRole,nativeBias;
    bool trainable[NUM_UNITS];int turns[NUM_UNITS],progress[NUM_UNITS];
    CvCityAI():uncached(0),orders(0),chosen(-1),queuedRole(-1),nativeBias(0){std::fill_n(trainable,static_cast<int>(NUM_UNITS),true);std::fill_n(turns,static_cast<int>(NUM_UNITS),1);std::fill_n(progress,static_cast<int>(NUM_UNITS),0);}
    int AI_unitPresenceValue(int,int);
    bool AI_chooseUnitPresence(int,int,int,int,int64_t,int);
    int AI_buildingValueThresholdOriginal(int,int,int,bool,bool,bool);
    // Adapter isolates delegation/cache behavior; the full native value engine is built separately.
    int AI_buildingValueThresholdOriginalUncached(int b,int flags,int,bool,bool,bool){++uncached;return GC.buildings[b].nativeValue+flags+nativeBias;}
    bool canTrain(int t)const{return trainable[t];}
    int getProductionTurnsLeft(int t,int)const{return turns[t];}
    int getProgressOnUnit(int t)const{return progress[t];}
    int getOrderQueueLength()const{return orders;}
    void pushOrder(int,int unit,int role,bool,bool,bool){++orders;chosen=unit;queuedRole=role;}
};
bool AI_buildingInfluencesProperty(const CvCity*,const CvBuildingInfo&b,int property){return b.property==property;}

// EXTRACTED_PRODUCTION_METHODS

void reset(){
    GC=Globals();players[0]=CvPlayer();players[1]=CvPlayer();teams[0]=Team();teams[1]=Team();
    for(int b=0;b<2;++b){GC.buildings[b].automatic=true;GC.buildings[b].unit=b;GC.buildings[b].nativeValue=40+20*b;GC.buildings[b].property=b;}
    GC.rebuildPresenceIndex();
}
void filteredSynchronization(){
    reset();CvCity city;CvUnit male(0),female(1),ordinary(7),foreign(0);foreign.owner=1;
    city.tile.residents.push_back(&male);city.tile.residents.push_back(&female);
    for(int i=0;i<15000;++i)city.tile.residents.push_back(&ordinary);
    unitTypeReads=0;city.updateUnitPresenceBuildings();CHECK(unitTypeReads==2);
    CHECK(city.present[0]&&city.present[1]);
    city.tile.residents.insert(city.tile.residents.begin()+1,&male);
    unitTypeReads=0;city.updateUnitPresenceBuildings();CHECK(unitTypeReads==3);
    presenceScans=0;city.tile.invalidateStackSupport();city.tile.invalidateStackSupport(&ordinary);
    city.tile.invalidateStackSupport(&foreign);CHECK(presenceScans==0);
    players[0].human=false;city.tile.invalidateStackSupport(&male);CHECK(presenceScans==0);
    players[0].human=true;GC.game.initialized=false;city.tile.invalidateStackSupport(&male);CHECK(presenceScans==0);
    GC.game.initialized=true;city.tile.invalidateStackSupport(&male);CHECK(presenceScans==1);
    male.cargo=true;city.tile.invalidateStackSupport(&male);CHECK(!city.present[0]&&city.present[1]);
    male.cargo=false;city.tile.invalidateStackSupport(&male);CHECK(city.present[0]);
    male.dead=true;city.tile.invalidateStackSupport(&male);CHECK(!city.present[0]);
    male.dead=false;male.delayed=true;city.tile.invalidateStackSupport(&male);CHECK(!city.present[0]);
    male.delayed=false;city.tile.invalidateStackSupport(&male);CHECK(city.present[0]);
    CvPlot field;field.invalidateStackSupport(&male);CHECK(presenceScans==6);
    std::puts("PASS early completion before 15000 ordinary units; filtered human sync and provider cargo/death transitions");
}
void presence(){
    reset();CHECK(GC.getUnitPresenceBuildingIndices(7).empty());CHECK(GC.getUnitPresenceBuildings().size()==2);
    CvCity c;CvUnit a(0),duplicate(0),other(1),ordinary(7);
    c.tile.residents.push_back(&ordinary);c.updateUnitPresenceBuildings();CHECK(c.transitions==0);
    c.tile.residents.push_back(&a);c.updateUnitPresenceBuildings();CHECK(c.present[0]&&c.transitions==1);
    c.tile.residents.push_back(&duplicate);c.updateUnitPresenceBuildings();CHECK(c.transitions==1);
    a.cargo=true;c.updateUnitPresenceBuildings();CHECK(c.present[0]&&c.transitions==1);
    duplicate.delayed=true;c.updateUnitPresenceBuildings();CHECK(!c.present[0]&&c.transitions==2);
    a.cargo=false;c.tile.residents.push_back(&other);c.updateUnitPresenceBuildings();CHECK(c.present[0]&&c.present[1]);
    const int n=c.transitions;for(int i=0;i<100;++i)c.updateUnitPresenceBuildings();CHECK(c.transitions==n);
    players[0].active=false;c.updateUnitPresenceBuildings();CHECK(!c.present[0]&&!c.present[1]);
    players[0].active=true;a.dead=true;other.owner=1;c.updateUnitPresenceBuildings();CHECK(!c.present[0]&&!c.present[1]);
    a.dead=false;a.temp=true;c.updateUnitPresenceBuildings();CHECK(!c.present[0]);a.temp=false;
    GC.buildings[2]=GC.buildings[0];GC.buildings[2].automatic=true;GC.rebuildPresenceIndex();
    c.updateUnitPresenceBuildings();CHECK(c.present[0]&&c.present[2]);
    GC.rebuildPresenceIndex();CHECK(GC.getUnitPresenceBuildingIndices(0).size()==2);
    std::puts("PASS presence, duplicate/last provider, exclusions, civic gate, multi-effect unit and index rebuild");
}
void valuation(){
    reset();CvCityAI c;CHECK(c.AI_unitPresenceValue(7,0)==0);CHECK(c.uncached==0);
    CHECK(c.AI_unitPresenceValue(0,0)==40);CHECK(c.uncached==1);
    CHECK(c.AI_unitPresenceValue(0,0)==40);CHECK(c.uncached==1);
    CHECK(c.AI_unitPresenceValue(0,1)==41);CHECK(c.uncached==2);
    CvCityAI second;second.nativeBias=5;CHECK(second.AI_unitPresenceValue(0,0)==45);
    CvUnit provider(0);c.tile.residents.push_back(&provider);CHECK(c.AI_unitPresenceValue(0,0)==0);
    provider.cargo=true;CHECK(c.AI_unitPresenceValue(0,0)==40);provider.cargo=false;provider.owner=1;CHECK(c.AI_unitPresenceValue(0,0)==40);
    players[0].active=false;CHECK(c.AI_unitPresenceValue(0,0)==0);players[0].active=true;
    teams[0].obsolete[0]=true;CHECK(c.AI_unitPresenceValue(0,0)==0);teams[0].obsolete[0]=false;
    BoolExpr condition;GC.buildings[0].condition=&condition;c.object.valid=false;CHECK(c.AI_unitPresenceValue(0,0)==0);
    GC.buildings[0].condition=NULL;GC.buildings[0].map=false;CHECK(c.AI_unitPresenceValue(0,0)==0);
    reset();CvCityAI p;CHECK(p.AI_chooseUnitPresence(0,5,0,-1,0,NO_PROPERTY));CHECK(p.chosen==1&&p.queuedRole==UNITAI_CITY_YIELD_SUPPORT);
    CvCityAI property;CHECK(property.AI_chooseUnitPresence(0,5,0,-1,0,0));CHECK(property.chosen==0);
    CvCityAI threshold;CHECK(!threshold.AI_chooseUnitPresence(0,5,100,-1,0,NO_PROPERTY));
    CvCityAI expensive;expensive.turns[1]=10;CHECK(expensive.AI_chooseUnitPresence(0,5,0,-1,0,NO_PROPERTY));CHECK(expensive.chosen==0);
    CvCityAI cap;std::fill_n(cap.trainable,static_cast<int>(NUM_UNITS),false);CHECK(!cap.AI_chooseUnitPresence(0,5,0,-1,0,NO_PROPERTY));
    CvCityAI building;CHECK(!building.AI_chooseUnitPresence(0,5,0,-1,10000,NO_PROPERTY));
    CvCityAI odds;GC.game.randomValue=99;CHECK(!odds.AI_chooseUnitPresence(0,5,0,50,0,NO_PROPERTY));CHECK(GC.game.randomCalls==1);
    CvCityAI progress;progress.progress[1]=1;CHECK(progress.AI_chooseUnitPresence(0,5,0,50,0,NO_PROPERTY));CHECK(GC.game.randomCalls==1);
    GC.buildings[2]=GC.buildings[0];GC.rebuildPresenceIndex();CvCityAI multi;
    CHECK(multi.AI_unitPresenceValue(0,0)==80);CHECK(multi.AI_chooseUnitPresence(0,5,0,-1,0,NO_PROPERTY));CHECK(multi.chosen==0);
    GC.buildings[0].nativeValue=GC.buildings[2].nativeValue=MAX_INT;CvCityAI saturated;
    CHECK(saturated.AI_unitPresenceValue(0,0)==MAX_INT);
    std::puts("PASS AI valuation delegation/cache, city isolation, production/property/threshold/time/cap/odds decisions");
}
void movement(){
    reset();CvCity home;CvPlot field;CvUnitAI u;u.tile=&home.tile;u.defender=true;
    u.AI_unitPresenceMove();CHECK(u.group.mission==MISSION_SKIP&&u.retreats==0&&players[0].broker.requests==0);
    u.tile=&field;u.AI_unitPresenceMove();CHECK(players[0].broker.requests==1&&u.retreats==0&&u.group.missionAI==MISSIONAI_WAIT_FOR_ESCORT);
    u.AI_unitPresenceMove();CHECK(players[0].broker.requests==1);++GC.game.turn;u.AI_unitPresenceMove();CHECK(players[0].broker.requests==2);
    CvUnit otherProvider(1);otherProvider.defender=true;u.group.members.push_back(&otherProvider);u.AI_unitPresenceMove();CHECK(u.retreats==0);
    CvUnit guard(7);guard.defender=true;guard.dead=true;u.group.members.push_back(&guard);u.AI_unitPresenceMove();CHECK(u.retreats==0);
    guard.dead=false;guard.delayed=true;u.AI_unitPresenceMove();CHECK(u.retreats==0);
    guard.delayed=false;guard.cargo=true;u.AI_unitPresenceMove();CHECK(u.retreats==0);
    guard.cargo=false;u.AI_unitPresenceMove();CHECK(u.retreats==1&&u.cancelled==1);
    u.retreatResult=false;u.AI_unitPresenceMove();CHECK(u.retreats==2&&u.group.mission==MISSION_SKIP);
    u.tile=&home.tile;u.AI_unitPresenceMove();CHECK(u.retreats==2);
    CvUnitAI passenger;passenger.tile=&field;passenger.cargo=true;passenger.AI_unitPresenceMove();CHECK(passenger.retreats==0);
    CHECK(players[0].broker.requests==2);
    std::puts("PASS no city relocation, no self/provider/dead/cargo escort, request deduplication, escorted return and failed-path wait");
}
void trade(){
    CvCity city;CvPlayer player;
    for(int i=0;i<100;++i){city.changeExtraTradeRoutes(0);city.changeTradeRouteModifier(0);city.changeForeignTradeRouteModifier(0);
        player.changeCoastalTradeRoutes(0);player.changeTradeRoutes(0);player.changeForceAllTradeRoutes(0);}
    CHECK(city.tradeUpdates==0&&player.trades==0);
    city.changeExtraTradeRoutes(1);city.changeExtraTradeRoutes(-1);CHECK(city.tradeUpdates==2&&city.m_iExtraTradeRoutes==0);
    player.changeTradeRoutes(1);player.changeTradeRoutes(-1);CHECK(player.trades==2&&player.m_iTradeRoutes==0);
    city.changeTradeRouteModifier(10);city.changeTradeRouteModifier(-10);
    city.changeForeignTradeRouteModifier(20);city.changeForeignTradeRouteModifier(-20);
    player.changeCoastalTradeRoutes(1);player.changeCoastalTradeRoutes(-1);
    player.changeForceAllTradeRoutes(1);player.changeForceAllTradeRoutes(-1);
    CHECK(city.tradeUpdates==6&&city.m_iTradeRouteModifier==0&&city.m_iForeignTradeRouteModifier==0);
    CHECK(player.trades==6&&player.m_iCoastalTradeRoutes==0&&player.m_iForceAllTradeRoutes==0);
    std::puts("PASS actual city/player zero-delta trade methods: 600 zero changes, 0 trade-route recalculations; nonzero control still updates");
}
int main(){presence();filteredSynchronization();valuation();movement();trade();std::printf("PASS %u checks; engine adapters exclude full native valuation, broker dispatch and movement execution\n",checks);}
