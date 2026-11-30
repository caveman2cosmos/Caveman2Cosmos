"""Run the real reload decision with counted graphics operations."""
from NativeFixtureTest import ROOT, compile_and_run, function

source = (ROOT / 'Sources/CvUnit.cpp').read_text(encoding='latin1')
reload = function(source, 'void CvUnit::reloadEntity(')
groups = (ROOT / 'Sources/CvSelectionGroup.cpp').read_text(encoding='latin1')
for name in ('bool CvSelectionGroup::addUnit(', 'void CvSelectionGroup::removeUnit('):
    assert function(groups, name).count('->refreshGroupEntity()') == 2

fixture = r'''
#include <cassert>
#include <cstdio>
struct CvUnit;
struct CvEntity {};
static CvEntity dummy, real;
static CvEntity* g_dummyEntity=&dummy;
static bool g_bUseDummyEntities=true;
static int g_numEntities=1, g_dummyUsage=0, destroyed=0, created=0, setup=0;
static void OutputDebugString(const char*) {}
struct CvString {
    static CvString format(const char*,...) { return CvString(); }
    const char* c_str() const { return ""; }
};
struct CvPlot {
    bool visible;
    CvUnit* center;
    bool isActiveVisible(bool) const { return visible; }
    CvUnit* getCenterUnit(bool) const { return center; }
};
struct Game { int getActivePlayer() const { return 1; } };
struct Globals {
    Game getGame() const { return Game(); }
    bool IsGraphicsInitialized() const { return true; }
} GC;
struct EntityInterface { void RemoveUnitFromBattle(CvUnit*) {} };
struct Utility {
    bool GetDone() const { return false; }
    EntityInterface* getEntityIFace() { return &entities; }
    EntityInterface entities;
} utility;
static Utility* gDLL=&utility;
struct CvDLLEntity {
    static void removeEntity() {}
    static void destroyEntity() { ++destroyed; }
    static void createUnitEntity(CvUnit* unit);
};
struct CvUnit : CvDLLEntity {
    CvEntity* entity;
    CvPlot* tile;
    int owner;
    bool bGraphicsSetup, selected;
    CvPlot* plot() const { return tile; }
    int getOwner() const { return owner; }
    bool IsSelected() const { return selected; }
    CvEntity* getEntity() const { return entity; }
    bool isUsingDummyEntities() const { return entity==&dummy; }
    static bool isRealEntity(const CvEntity*);
    static bool isDummyEntity(const CvEntity*);
    void setEntity(CvEntity* value) { entity=value; }
    void setupGraphical() { ++setup; }
    void reloadEntity(bool force=false, bool keep=false);
    void refreshGroupEntity() { reloadEntity(false, true); }
};
void CvDLLEntity::createUnitEntity(CvUnit* unit) {
    ++created;
    unit->setEntity(&real);
}
RELOAD
int main() {
    CvPlot tile={true,NULL};
    CvUnit unit;
    unit.entity=&real;
    unit.tile=&tile;
    unit.owner=1;
    unit.bGraphicsSetup=true;
    unit.selected=false;
    for (int i=0; i<5000; ++i) unit.refreshGroupEntity();
    assert(destroyed==0 && created==0 && setup==0);
    unit.reloadEntity(true);
    assert(destroyed==1 && created==1 && setup==1);
    tile.visible=false;
    unit.refreshGroupEntity();
    assert(unit.isUsingDummyEntities() && destroyed==2);
    tile.visible=true;
    unit.refreshGroupEntity();
    assert(!unit.isUsingDummyEntities() && created==2 && setup==2);
    unit.bGraphicsSetup=false;
    unit.refreshGroupEntity();
    assert(created==3 && setup==3);
    unit.owner=2;
    tile.center=&unit;
    unit.refreshGroupEntity();
    assert(created==3);
    unit.selected=true;
    tile.center=NULL;
    unit.refreshGroupEntity();
    assert(!unit.isUsingDummyEntities() && destroyed==3);
    puts("PASS 5000 group head refreshes reuse ready models; forced reload, visibility, dummy transition, setup and selection preserved");
}
'''
actual = function(source, 'bool CvUnit::isRealEntity(')+'\n'+function(source, 'bool CvUnit::isDummyEntity(')+'\n'+reload
compile_and_run(fixture.replace('RELOAD', actual), 'group_entity_refresh')
