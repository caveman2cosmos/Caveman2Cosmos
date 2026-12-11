"""Run the production contract-assignment return path with live/stale targets."""
from NativeRegressionTest import ROOT, function, compile_and_run

source = (ROOT/'Sources/CvContractBroker.cpp').read_text()
body = function(source, 'bool CvContractBroker::makeContract(')
tail = body[body.index('\t// Now see if this unit has work assigned'):]
fixture = r'''
#include <vector>
#include <cstdio>
#include <cstdlib>
#define CHECK(c) if(!(c)){printf("FAIL line %d: %s\n",__LINE__,#c);exit(1);}
#define FAssert(c) CHECK(c)
#define PROFILE_FUNC()
namespace PeacekeepingMissions { bool enabled(){return true;} }
struct CvUnit {int id;CvUnit(int i):id(i){}int getID()const{return id;}};
struct workRequest {int iWorkRequestId,iUnitId,iAtX,iAtY;};
struct advertisingUnit {int iUnitId,iContractedWorkRequest;};
struct CvContractBroker {
 std::vector<workRequest>m_workRequests;std::vector<advertisingUnit>m_advertisingUnits;CvUnit target;
 CvContractBroker():target(10){}
 const workRequest*findWorkRequest(int id)const;
 CvUnit*findUnit(int id){return id==target.id?&target:NULL;}
 bool assigned(CvUnit*pUnit,int&iAtX,int&iAtY,CvUnit*&pJoinUnit);
};
'''
fixture += function(source, 'const workRequest* CvContractBroker::findWorkRequest(')+'\n'
fixture += 'bool CvContractBroker::assigned(CvUnit*pUnit,int&iAtX,int&iAtY,CvUnit*&pJoinUnit){\n'+tail+'\n'
fixture += r'''
int main(){
 CvContractBroker b;CvUnit worker(4);int x=0,y=0;CvUnit*join=NULL;
 workRequest r={7,-1,12,14};advertisingUnit a={4,7};
 b.m_workRequests.push_back(r);b.m_advertisingUnits.push_back(a);
 CHECK(b.assigned(&worker,x,y,join));CHECK(!join&&x==12&&y==14); // Fixed city/plot.
 b.m_workRequests[0].iUnitId=10;
 CHECK(b.assigned(&worker,x,y,join));CHECK(join==&b.target); // Live unit.
 b.m_workRequests[0].iUnitId=11;
 CHECK(!b.assigned(&worker,x,y,join));CHECK(b.m_advertisingUnits[0].iContractedWorkRequest==-1);
 b.m_advertisingUnits[0].iContractedWorkRequest=7;b.m_workRequests.clear();
 CHECK(!b.assigned(&worker,x,y,join));CHECK(b.m_advertisingUnits[0].iContractedWorkRequest==-1);
 b.m_advertisingUnits[0].iUnitId=5;CHECK(!b.assigned(&worker,x,y,join));
 puts("PASS production contract assignment: plot/city jobs, live units, dead targets and removed requests");
}
'''
compile_and_run(fixture, 'contract_assignment')
