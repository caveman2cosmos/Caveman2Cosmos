"""Actual rolling entity retirement and pending-model hiding with native stubs."""
from NativeFixtureTest import ROOT, function, compile_and_run
source=(ROOT/'Sources/CvViewport.cpp').read_text()
code=r'''
#include <cassert>
#include <cstdio>
#include <vector>
#define foreach_(declaration,container) for(declaration : container)
struct Entity {bool visible=true,removed=false,destroyed=false,ready=false;};
Entity dummy;
struct CvUnit {
 Entity* entity;bool hidden=false,resident=true;int removes=0,destroys=0;
 Entity* getEntity(){return entity;}
 void setEntity(Entity* e){entity=e;}
 static bool isRealEntity(Entity* e){return e&&e!=&dummy;}
 void setVisible(bool v){assert(isRealEntity(entity));entity->visible=v;}
 void setPagingGraphicsHidden(bool h){if(hidden==h)return;hidden=h;setVisible(!h);}
 void removeEntity(){assert(!entity->visible);entity->removed=true;++removes;}
 void destroyEntity(){assert(entity->removed&&!entity->visible);entity->destroyed=true;entity=NULL;++destroys;}
 bool isInViewport(){return resident;}
 void setupGraphical(){assert(isRealEntity(entity));entity->ready=true;}
};
struct CvCity {Entity* entity;Entity* getEntity(){return entity;}void setVisible(bool v){entity->visible=v;}};
struct CvPlot {CvCity* city=NULL;std::vector<CvUnit*> list;CvCity* getPlotCity(){return city;}std::vector<CvUnit*>& units(){return list;}};
struct Entities {
 Entity replacement;
 void RemoveUnitFromBattle(CvUnit* u){assert(!u->entity->visible);}
 void createUnitEntity(CvUnit* u){assert(!u->entity);replacement=Entity();u->entity=&replacement;}
} entities;
struct DLL {Entities* getEntityIFace(){return &entities;}} dll,*gDLL=&dll;
'''
code+='\n'+function(source,'void hideRollingModels(')
code+='\n'+function(source,'bool retireRollingUnit(')
code+=r'''
int main(){
'''
code+=r'''
 Entity old;CvUnit unit;unit.entity=&old;
 assert(retireRollingUnit(unit));
 assert(old.destroyed&&old.removed&&!old.visible);
 assert(unit.entity!=&old&&!unit.entity->visible&&unit.removes==1&&unit.destroys==1);
 Entity incoming;CvUnit next;next.entity=&incoming;next.hidden=true;
 Entity cityEntity;CvCity city;city.entity=&cityEntity;
 CvUnit missing;missing.entity=NULL;CvUnit placeholder;placeholder.entity=&dummy;
 CvPlot plot;plot.city=&city;plot.list={&next,&missing,&placeholder};
 hideRollingModels(plot);
 assert(!incoming.visible&&!cityEntity.visible&&next.hidden);
 // A native callback/replacement can expose the current entity despite its
 // cached hidden flag. Repeat hiding must still reach the actual scene object.
 incoming.visible=true;cityEntity.visible=true;hideRollingModels(plot);
 assert(!incoming.visible&&!cityEntity.visible);
 assert(!retireRollingUnit(missing)&&!retireRollingUnit(placeholder));
 assert(!missing.removes&&!placeholder.removes);
 puts("PASS actual rolling entity lifecycle: hide before removal/destruction, non-NULL replacement stays hidden, incoming unit/city hidden repeatedly, dummy/NULL safety");
}
'''
compile_and_run(code,'RollingModelLifecycle')
