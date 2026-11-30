"""Check current broker timing and queue-placement expressions on x86.

Python 3; retained Clang 23 and MSVC/Windows SDK inputs. --mutations proves
that overflow, infinite-duration and queue-priority regressions are rejected.
Extracts the production timing blocks; pathfinding and the remaining contract
selection algorithm are outside this fixture. No game or save is launched.
"""
from pathlib import Path
import argparse
import itertools
import json
import os
import random
import re
import struct
import subprocess

ROOT=Path(__file__).resolve().parents[1]
INT_MAX=(1<<31)-1


def expected(queued,unit,current,producing,training,threshold):
    total=unit+(queued if producing and training else 0)
    accepted=total<INT_MAX
    score=1000000//total if accepted else -1
    nearly=current<INT_MAX and (current<=threshold or current+3<=unit)
    append=bool(producing and training) or nearly
    return int(accepted),score,int(nearly),int(append)


def replace_once(text,old,new):
    if text.count(old)!=1: raise RuntimeError('Mutation anchor changed: '+old)
    return text.replace(old,new,1)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,default=ROOT/'Build/AiProductionContractTest')
    parser.add_argument('--mutations',action='store_true')
    args=parser.parse_args()
    out=args.output.resolve();out.mkdir(parents=True,exist_ok=True)
    source=(ROOT/'Sources/CvContractBroker.cpp').read_text()
    function_start=source.index('void CvContractBroker::finalizeTenderContracts()')
    start=source.index('const int64_t iUnitTurns =',function_start)
    end=source.index('iValue /= static_cast<int>(iTurns);',start)+len('iValue /= static_cast<int>(iTurns);')
    timing=source[start:end]
    start=source.index('const int iCurrentTurns =',end)
    end=source.index('|| bNearlyFinished;',start)+len('|| bNearlyFinished;')
    placement=source[start:end]
    golden=[(10,5,2,1,1,3,1,66666,1,1),
            (10,5,4,1,0,3,1,200000,0,0),
            (INT_MAX,1,INT_MAX,1,0,3,1,1000000,0,0),
            (INT_MAX,1,INT_MAX,1,1,3,0,-1,0,1),
            (1,INT_MAX-1,INT_MAX-1,1,1,3,0,-1,0,1),
            (0,10,7,1,0,3,1,100000,1,1),
            (0,10,INT_MAX,1,0,INT_MAX,1,100000,0,0)]
    for row in golden:
        if expected(*row[:6])!=row[6:]: raise AssertionError('Bad golden oracle: '+str(row))
    queues=[0,1,3,20,INT_MAX//2,INT_MAX-4,INT_MAX-3,INT_MAX-2,INT_MAX-1,INT_MAX]
    units=[1,2,3,20,INT_MAX//2,INT_MAX-3,INT_MAX-1,INT_MAX]
    current=[0,1,2,3,20,INT_MAX-4,INT_MAX-3,INT_MAX-2,INT_MAX-1,INT_MAX]
    cases=list(golden)
    for inputs in itertools.product(queues,units,current,(0,1),(0,1),(0,3,20,INT_MAX)):
        cases.append((*inputs,*expected(*inputs)))
    rng=random.Random(0xC2C)
    for _ in range(10000):
        inputs=(rng.randint(0,INT_MAX),rng.randint(1,INT_MAX),rng.randint(0,INT_MAX),
                rng.randrange(2),rng.randrange(2),rng.randint(0,INT_MAX))
        cases.append((*inputs,*expected(*inputs)))
    data=out/'cases.bin'
    data.write_bytes(b''.join(struct.pack('<10i',*row) for row in cases))
    fixture=r'''
#include <vadefs.h>
#undef __crt_va_start
#define __crt_va_start(ap, param) __builtin_va_start(ap, param)
#undef __crt_va_arg
#define __crt_va_arg(ap, type) __builtin_va_arg(ap, type)
#undef __crt_va_end
#define __crt_va_end(ap) __builtin_va_end(ap)
#include <cstdint>
#include <climits>
#include <cstdio>
#include <cstdlib>
#define CHECK(x) do {if(!(x)){std::puts("FAIL: " #x);std::exit(1);}}while(0)
const int MAX_INT=INT_MAX,ORDER_TRAIN=0,ORDER_MAINTAIN=1;
extern "C" void __ubsan_handle_add_overflow(void*,uintptr_t,uintptr_t) {std::puts("FAIL: signed addition overflow");std::exit(2);}
extern "C" void __ubsan_handle_mul_overflow(void*,uintptr_t,uintptr_t) {std::puts("FAIL: signed multiplication overflow");std::exit(2);}
extern "C" void __ubsan_handle_divrem_overflow(void*,uintptr_t,uintptr_t) {std::puts("FAIL: invalid signed division");std::exit(2);}
struct Order {int eOrderType;};
struct City {
 int queued,unit,current;bool producing,training;
 int unitQueries,queueQueries,currentQueries;
 City():unitQueries(0),queueQueries(0),currentQueries(0){}
 bool isProduction()const{return producing;}
 Order getOrderData(int index)const{CHECK(producing && index==0);return Order{training?ORDER_TRAIN:ORDER_MAINTAIN};}
 int getProductionTurnsLeft(int type,int index){CHECK(type==0 && index==1);++unitQueries;return unit;}
 int getProductionTurnsLeft(){++currentQueries;return current;}
 int getTotalProductionQueueTurnsLeft(){++queueQueries;return queued;}
};
struct Game {int getGameSpeedType()const{return 0;}};
struct Speed {int getHammerCostPercent()const{return 100;}};
struct Globals {Game getGame()const{return Game();}Speed getGameSpeedInfo(int)const{return Speed();}} GC;
struct Case {int queued,unit,current,producing,training,threshold,accepted,score,nearly,append;};
void verify(const Case& row) {
 City city;city.queued=row.queued;city.unit=row.unit;city.current=row.current;
 city.producing=row.producing!=0;city.training=row.training!=0;
 City* pCity=&city;
 const int eUnit=0;
 bool accepted=false;int score=-1;
 for(int attempt=0;attempt<1;++attempt) {
  int iValue=10000;
@TIMING@
  accepted=true;score=iValue;
 }
 CHECK(accepted==(row.accepted!=0) && score==row.score);
 CHECK(city.unitQueries==1 && city.queueQueries==(row.producing && row.training?1:0));
 city.unitQueries=0;
 City* pBestCity=&city;
 const int eBestUnit=0,iMaxTurntoLeave=row.threshold;
@PLACEMENT@
 CHECK(bNearlyFinished==(row.nearly!=0) && bAppend==(row.append!=0));
 CHECK(city.currentQueries==1);
 CHECK(city.unitQueries==((row.current<MAX_INT && row.current>row.threshold)?1:0));
}
int wmain(int argc,wchar_t** argv) {
 static_assert(sizeof(void*)==4,"x86 test required");
 static_assert(sizeof(Case)==40,"Unexpected case layout");
 CHECK(argc==2);FILE* file=_wfopen(argv[1],L"rb");CHECK(file!=NULL);
 Case row;unsigned count=0;
 while(std::fread(&row,sizeof(row),1,file)==1){verify(row);++count;}
 CHECK(!std::ferror(file) && count==@COUNT@);std::fclose(file);
 std::puts("PASS current x86 contract timing and queue placement match exact oracle without overflow");
}
'''
    common=Path(subprocess.check_output(['git','rev-parse','--git-common-dir'],cwd=ROOT,text=True).strip())
    if not common.is_absolute(): common=ROOT/common
    shared=common.resolve().parent
    cc=Path(os.environ.get('C2C_CLANG23',str(shared/'Build/PerformanceFinalClang23_2026-11-25/llvm/bin/clang-cl.exe')))
    version=subprocess.check_output([str(cc),'--version'],text=True)
    if not re.search(r'clang version 23\.',version): raise RuntimeError('Clang 23 required: '+version)
    vc=Path(os.environ.get('C2C_TEST_MSVC',str(shared/'Build/OpenCiv4/deps/msvc/VC/Tools/MSVC/14.44.35207')))
    kits=Path(os.environ.get('C2C_TEST_WINDOWS_KITS',str(shared/'Build/OpenCiv4/deps/msvc/Windows Kits/10')))
    sdk=os.environ.get('C2C_TEST_WINDOWS_SDK','10.0.26100.0')
    libs=vc/'lib/x86'
    if not libs.exists(): libs=shared/'Build/CrossCompilerDeterminism/msvc/lib/x86'
    libs=Path(os.environ.get('C2C_TEST_MSVC_LIB',str(libs)))
    env=dict(os.environ);env['PATH']=str(cc.parent)+os.pathsep+env['PATH']

    def run(name,timing_code=timing,placement_code=placement,bad=False):
        src=out/(name+'Test.cpp');exe=out/(name+'Test.exe')
        src.write_text(fixture.replace('@TIMING@',timing_code).replace('@PLACEMENT@',placement_code).replace('@COUNT@',str(len(cases))))
        cmd=[str(cc),'--target=i686-pc-windows-msvc','/nologo','/O2','/MT','/EHsc','/W0',
             '/std:c++14','/D_CRT_SECURE_NO_WARNINGS','/clang:-fuse-ld=lld',
             '/clang:-fsanitize=signed-integer-overflow,integer-divide-by-zero',
             '/clang:-fno-sanitize-link-runtime','/I'+str(vc/'include')]
        cmd+=['/I'+str(kits/'Include'/sdk/p) for p in ('ucrt','shared','um')]
        cmd+=[str(src),'/Fo'+str(out/(name+'Test.obj')),'/Fe'+str(exe),'/link','/LIBPATH:'+str(libs),
              '/NODEFAULTLIB:clang_rt.ubsan_standalone.lib','/NODEFAULTLIB:clang_rt.ubsan_standalone_cxx.lib']
        cmd+=['/LIBPATH:'+str(kits/'Lib'/sdk/p/'x86') for p in ('ucrt','um')]
        build=subprocess.run(cmd,cwd=out,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
        (out/(name+'-build.log')).write_text(build.stdout)
        if build.returncode: raise RuntimeError(build.stdout)
        result=subprocess.run([str(exe),str(data)],cwd=out,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,timeout=30)
        (out/(name+'-run.log')).write_text(result.stdout)
        if bad:
            if result.returncode not in (1,2) or 'FAIL:' not in result.stdout:
                raise AssertionError('Mutation escaped or crashed: '+name+'\n'+result.stdout)
            print('PASS rejected '+name,flush=True)
        else:
            if result.returncode: raise AssertionError(result.stdout)
            print('PASS '+str(len(cases))+' production x86 timing/placement cases; no overflow',flush=True)

    run('AiProductionContract')
    rejected=[]
    if args.mutations:
        variants=[
            ('NarrowQueueSum',replace_once(timing,'const int64_t iUnitTurns =','const int iUnitTurns ='),placement),
            ('InfiniteCandidateAllowed',replace_once(timing,'if (iTurns >= MAX_INT) continue;','if (iTurns > MAX_INT) continue;'),placement),
            ('MissingCurrentGuard',timing,replace_once(placement,'iCurrentTurns < MAX_INT','true')),
            ('NarrowCurrentAddition',timing,replace_once(placement,'static_cast<int64_t>(iCurrentTurns) + 3','iCurrentTurns + 3')),
            ('ChangedNearBoundary',timing,replace_once(placement,'iCurrentTurns <= iMaxTurntoLeave','iCurrentTurns < iMaxTurntoLeave')),
            ('ChangedQueuePriority',timing,replace_once(placement,'|| bNearlyFinished;','&& bNearlyFinished;'))]
        for name,t,p in variants:
            run(name,t,p,bad=True);rejected.append(name)
    (out/'results.json').write_text(json.dumps(dict(target='x86',cases=len(cases),compiler=version,
        productionPassed=True,rejectedMutations=rejected),indent=2))


if __name__=='__main__':main()
