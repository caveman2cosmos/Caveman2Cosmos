// The runner inserts CURRENT production types/functions at the markers below.
#include <algorithm>
#include <cstdio>
#include <cstdlib>
#include <deque>
#include <vector>
#define PROFILE_EXTRA_FUNC()
#define foreach_(decl, v) for(size_t idx=0;idx<(v).size();++idx) for(bool once=true;once;) for(decl=(v)[idx];once;once=false)
#define CHECK(expr) do { if(!(expr)) { std::fprintf(stderr,"FAIL line %d: %s\n",__LINE__,#expr); std::exit(1); } } while(0)
typedef int PropertyTypes;
enum { CRIME, DISEASE, EDUCATION, PROPERTY_COUNT, OBJECT_COUNT=257 };
struct CvGameObject {
    int id, amount[PROPERTY_COUNT];
    const CvGameObject* getPropertiesConst() const { return this; }
    int getValueByProperty(int property) const { CHECK(property>=0 && property<PROPERTY_COUNT); return amount[property]; }
};
struct CvPropertyPropagator {
    int property;
    bool active;
    mutable int targetVisits;
    std::vector<const CvGameObject*> targetList;
    CvPropertyPropagator(): property(CRIME), active(true), targetVisits(0) {}
    virtual ~CvPropertyPropagator() {}
    int getProperty() const { return property; }
    bool isActive(const CvGameObject*) const { return active; }
    void getTargetObjects(const CvGameObject* source, std::vector<const CvGameObject*>& targets) const {
        ++targetVisits;
        targets.push_back(source);
        targets.insert(targets.end(),targetList.begin(),targetList.end());
    }
    virtual void getPredict(const std::vector<int>&,std::vector<int>&) const=0;
    virtual void getCorrect(const std::vector<int>&,const std::vector<int>&,std::vector<int>&) const=0;
};
struct CvPropertyPropagatorSpread: CvPropertyPropagator {
    int m_iPercent;
    void getPredict(const std::vector<int>&,std::vector<int>&) const;
    void getCorrect(const std::vector<int>&,const std::vector<int>&,std::vector<int>&) const;
};
struct CvPropertyPropagatorGather: CvPropertyPropagator {
    int m_iAmountPerTurn;
    void getPredict(const std::vector<int>&,std::vector<int>&) const;
    void getCorrect(const std::vector<int>&,const std::vector<int>&,std::vector<int>&) const;
};
struct CvPropertyPropagatorDiffuse: CvPropertyPropagator {
    int m_iPercent;
    void getPredict(const std::vector<int>&,std::vector<int>&) const;
    void getCorrect(const std::vector<int>&,const std::vector<int>&,std::vector<int>&) const;
};
class CvPropertySolver;
// @PRODUCTION_TYPES@
struct StageMap {
    CvPropertySolver* solver;
    void computePredictValues();
    void applyChanges();
};
struct CvPropertySolver {
    PropertyPropagationStorage<PropertyPropagatorContext> m_aPropagatorContexts;
    PropertyPropagatorTargets m_aPropagatorTargets;
    std::vector<const CvGameObject*> m_apPropagatorTargetScratch;
    std::vector<int> m_aiPropagatorAmountScratch, a, b, predictions, changes;
    std::vector<int> m_aInteractionContexts, m_aSourceContexts, events;
    StageMap m_mapProperties;
    CvPropertyPropagator* lifecycleRule;
    const CvGameObject* lifecycleObject;
    CvPropertySolver(): lifecycleRule(NULL), lifecycleObject(NULL) { m_mapProperties.solver=this; }
    std::vector<int>& getCache1() { return a; }
    std::vector<int>& getCache2() { return b; }
    int getPredictValue(const CvGameObject* object,int property) {
        return predictions.at(object->id*PROPERTY_COUNT+property);
    }
    void addChange(const CvGameObject* object,int property,int value) {
        changes.at(object->id*PROPERTY_COUNT+property)+=value;
    }
    void instantiatePropagator(const CvGameObject*,CvPropertyPropagator*);
    void predictPropagators();
    void correctPropagators();
    void gatherAndSolve();
    void gatherActiveManipulators() {
        events.push_back(1);
        instantiatePropagator(lifecycleObject,lifecycleRule);
        m_aInteractionContexts.push_back(1); m_aSourceContexts.push_back(1);
    }
    void predictInteractions() {
        CHECK(m_aPropagatorContexts.size()==0 && m_aPropagatorTargets.size()==0);
        events.push_back(4);
    }
    void correctInteractions() { events.push_back(5); }
    void predictSources() { CHECK(m_aInteractionContexts.empty()); events.push_back(6); }
    void correctSources() { events.push_back(7); }
};
void StageMap::computePredictValues() { solver->events.push_back(2); }
void StageMap::applyChanges() {
    // Publication can invoke property-dependent callbacks. No stale snapshot
    // may remain visible at this point or enter the next stage/turn.
    CHECK(solver->m_aPropagatorContexts.size()==0);
    CHECK(solver->m_aPropagatorTargets.size()==0);
    CHECK(solver->m_apPropagatorTargetScratch.empty());
    solver->events.push_back(3);
}
// @PRODUCTION_FUNCTIONS@

// Independent per-context storage is the pre-optimization reference. Fresh
// numeric vectors isolate it from every shared-cache/storage implementation.
struct ReferenceContext {
    CvPropertyPropagator* rule;
    std::vector<const CvGameObject*> targets;
    std::vector<int> amounts;
    ReferenceContext(CvPropertyPropagator* r,const CvGameObject* object): rule(r) {
        r->getTargetObjects(object,targets);
        for(size_t i=0;i<targets.size();++i) amounts.push_back(targets[i]->getValueByProperty(r->property));
    }
    void predict(CvPropertySolver& solver) const {
        std::vector<int> result(amounts.size()); rule->getPredict(amounts,result);
        for(size_t i=0;i<targets.size();++i) solver.addChange(targets[i],rule->property,result[i]);
    }
    void correct(CvPropertySolver& solver) const {
        std::vector<int> predicted, result(amounts.size());
        for(size_t i=0;i<targets.size();++i) predicted.push_back(solver.getPredictValue(targets[i],rule->property));
        rule->getCorrect(amounts,predicted,result);
        if(dynamic_cast<CvPropertyPropagatorGather*>(rule) || dynamic_cast<CvPropertyPropagatorDiffuse*>(rule)) {
            int sum=0; for(size_t i=0;i<result.size();++i) sum+=result[i]; CHECK(sum==0);
        }
        for(size_t i=0;i<targets.size();++i) solver.addChange(targets[i],rule->property,result[i]);
    }
};
void initialize(CvPropertySolver& solver) {
    solver.predictions.assign(OBJECT_COUNT*PROPERTY_COUNT,0);
    solver.changes.assign(OBJECT_COUNT*PROPERTY_COUNT,0);
}
void golden(CvPropertyPropagator& rule,const int* current,const int* predicted,const int* expected,int count) {
    CvGameObject objects[3]; CvPropertySolver solver; initialize(solver);
    rule.active=true; rule.targetList.clear();
    for(int i=0;i<count;++i) {
        objects[i].id=i; objects[i].amount[rule.property]=current[i];
        solver.predictions[i*PROPERTY_COUNT+rule.property]=predicted[i];
        if(i) rule.targetList.push_back(&objects[i]);
    }
    // Poison a much larger shared cache; shrinking and replacing are required.
    solver.a.assign(301,123456); solver.b.assign(307,-654321);
    solver.instantiatePropagator(&objects[0],&rule);
    solver.correctPropagators();
    CHECK(solver.a.size()==size_t(count) && solver.b.size()==size_t(count));
    for(int i=0;i<count;++i) {
        CHECK(solver.changes[i*PROPERTY_COUNT+rule.property]==expected[i]);
        CHECK(solver.a[i]==predicted[i] && solver.b[i]==expected[i]);
        for(int p=0;p<PROPERTY_COUNT;++p) if(p!=rule.property) CHECK(solver.changes[i*PROPERTY_COUNT+p]==0);
    }
}
void testGolden() {
    CvPropertyPropagatorSpread spread; spread.property=CRIME; spread.m_iPercent=50;
    const int sc[]={100,20}, sp[]={100,80}, se[]={0,35}; golden(spread,sc,sp,se,2);
    CvPropertyPropagatorGather gather; gather.property=DISEASE; gather.m_iAmountPerTurn=9;
    const int gc[]={0,5,20}, gp[]={0,-5,20}, ge[]={11,-2,-9}; golden(gather,gc,gp,ge,3);
    CvPropertyPropagatorDiffuse diffuse; diffuse.property=EDUCATION; diffuse.m_iPercent=25;
    const int dc[]={100,0}, dp[]={0,80}, de[]={-7,7}; golden(diffuse,dc,dp,de,2);
    const int nc[]={-10,-20}, np[]={-10,-20}, ne[]={0,5}; golden(spread,nc,np,ne,2);
    const int single[]={-7}, zero[]={0}; golden(spread,single,single,zero,1);
    std::puts("PASS independent golden values: Crime spread, Disease gather, Education diffusion, signed and source-only cases");
}
void testStorage() {
    PropertyPropagationStorage<int> storage;
    const int lengths[]={0,1,127,128,129,255,256,257,1025,1,0};
    for(unsigned round=0;round<sizeof(lengths)/sizeof(lengths[0]);++round) {
        storage.clear(); CHECK(storage.size()==0);
        for(int i=0;i<lengths[round];++i) { storage.append(i+10000*round); CHECK(storage.size()==size_t(i+1)); }
        for(int i=0;i<lengths[round];++i) CHECK(storage[i]==i+int(10000*round));
    }
    std::puts("PASS storage page boundaries, clear and reuse across empty/small/large generations");
}
void testTurns() {
    CvPropertyPropagatorSpread spread[PROPERTY_COUNT];
    CvPropertyPropagatorGather gather[PROPERTY_COUNT];
    CvPropertyPropagatorDiffuse diffuse[PROPERTY_COUNT];
    CvPropertyPropagator* rules[9];
    for(int p=0;p<PROPERTY_COUNT;++p) {
        spread[p].property=gather[p].property=diffuse[p].property=p;
        spread[p].m_iPercent=35; gather[p].m_iAmountPerTurn=9; diffuse[p].m_iPercent=25;
        rules[3*p]=&spread[p]; rules[3*p+1]=&gather[p]; rules[3*p+2]=&diffuse[p];
    }
    CvGameObject objects[OBJECT_COUNT];
    CvPropertySolver compact, reference; initialize(compact); initialize(reference);
    size_t jobs=0, targets=0;
    for(int round=0;round<80;++round) {
        std::vector<ReferenceContext> old;
        for(int i=0;i<263;++i) {
            CvPropertyPropagator* rule=rules[i%9]; rule->active=(i+round)%7!=0;
            for(int j=0;j<OBJECT_COUNT;++j) {
                objects[j].id=j;
                for(int p=0;p<PROPERTY_COUNT;++p) objects[j].amount[p]=(round+j*37+p*53)%203-(i%3==1?0:50);
            }
            rule->targetList.clear();
            const int count=(i+round)%4==0?173:(i+round)%17;
            for(int j=0;j<count;++j) rule->targetList.push_back(&objects[(i+j*23)%OBJECT_COUNT]);
            const int visits=rule->targetVisits;
            compact.instantiatePropagator(&objects[i%OBJECT_COUNT],rule);
            CHECK(rule->targetVisits==visits+(rule->active?1:0));
            if(rule->active) old.push_back(ReferenceContext(rule,&objects[i%OBJECT_COUNT]));
        }
        CHECK(compact.m_aPropagatorContexts.size()==old.size());
        jobs+=old.size(); targets+=compact.m_aPropagatorTargets.size();
        int visits=0; for(int r=0;r<9;++r) visits+=rules[r]->targetVisits;
        // Target membership, amounts and active status are frozen at gather.
        for(int j=0;j<OBJECT_COUNT;++j) for(int p=0;p<PROPERTY_COUNT;++p) objects[j].amount[p]=9999;
        for(int r=0;r<9;++r) { rules[r]->targetList.clear(); rules[r]->active=false; }
        compact.a.assign(400,777777); compact.b.assign(400,-888888);
        compact.changes.assign(OBJECT_COUNT*PROPERTY_COUNT,0); reference.changes=compact.changes;
        compact.predictPropagators();
        for(size_t i=0;i<old.size();++i) old[i].predict(reference);
        CHECK(compact.changes==reference.changes);
        for(int j=0;j<OBJECT_COUNT;++j) for(int p=0;p<PROPERTY_COUNT;++p)
            compact.predictions[j*PROPERTY_COUNT+p]=(j*19+round*3+p*71)%241-70;
        reference.predictions=compact.predictions;
        compact.changes.assign(OBJECT_COUNT*PROPERTY_COUNT,0); reference.changes=compact.changes;
        compact.correctPropagators();
        for(size_t i=0;i<old.size();++i) old[i].correct(reference);
        CHECK(compact.changes==reference.changes);
        int after=0; for(int r=0;r<9;++r) after+=rules[r]->targetVisits; CHECK(after==visits);
        compact.m_aPropagatorContexts.clear(); compact.m_aPropagatorTargets.clear();
    }
    CHECK(jobs==18035 && targets==907416);
    std::puts("PASS 18035 contexts / 907416 targets across 80 turns: all three properties and propagation modes, inactive rules, changing counts, frozen snapshots and conservation");
}
void testLifecycle() {
    CvGameObject object; object.id=0; object.amount[CRIME]=30;
    CvPropertyPropagatorSpread rule; rule.m_iPercent=35;
    CvPropertySolver solver; initialize(solver); solver.lifecycleRule=&rule; solver.lifecycleObject=&object;
    const int expected[]={1,2,3,4,2,5,3,6,2,7,3};
    for(int round=0;round<3;++round) {
        solver.events.clear(); solver.gatherAndSolve();
        CHECK(solver.events==std::vector<int>(expected,expected+sizeof(expected)/sizeof(expected[0])));
        CHECK(solver.m_aPropagatorContexts.size()==0 && solver.m_aPropagatorTargets.size()==0);
        CHECK(solver.m_aInteractionContexts.empty() && solver.m_aSourceContexts.empty());
    }
    rule.active=false; solver.gatherAndSolve();
    CHECK(solver.m_aPropagatorContexts.size()==0 && solver.m_aPropagatorTargets.size()==0);
    std::puts("PASS real gatherAndSolve ordering and snapshot cleanup before publication across repeated/empty turns");
}
int main() { testGolden(); testStorage(); testTurns(); testLifecycle(); }
