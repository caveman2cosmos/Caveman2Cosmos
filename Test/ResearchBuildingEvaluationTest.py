"""Check the current final building-commerce scaling on x86 against exact math.

Python 3 and retained Clang 23 / MSVC SDK inputs. --mutations verifies that
overflow and scoring regressions are detected. The production research boost
and final return are extracted; earlier building valuation is outside scope.
No game or save is launched and no sanitizer runtime needs to be installed.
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
INT_MIN,INT_MAX=-(1<<31),(1<<31)-1


def expected(score,rate,role):
    scaled=score
    if role==1: scaled+=score*score//max(1,rate)
    if scaled>0: return min(INT_MAX,max(1,scaled//100))
    if scaled<0: return min(-1,-((-scaled)//100))
    return 0


def replace_once(text,old,new):
    if text.count(old)!=1: raise RuntimeError('Mutation anchor changed: '+old)
    return text.replace(old,new,1)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,default=ROOT/'Build/ResearchBuildingEvaluationTest')
    parser.add_argument('--mutations',action='store_true')
    args=parser.parse_args()
    out=args.output.resolve();out.mkdir(parents=True,exist_ok=True)
    source=(ROOT/'Sources/CvCityAI.cpp').read_text()
    start=source.index('int CvCityAI::getBuildingCommerceValue(')
    start=source.index('\n\t//\tFor research if this is a significant boost',start)
    end=source.index('\nint CvCityAI::tradeRouteValue(',start)
    tail=source[start:end].rstrip()
    enums=(ROOT/'Sources/CvEnums.h').read_text()
    start=enums.index('enum CommerceTypes\n')
    commerce=enums[start:enums.index('};',start)+2]
    golden=[(100,1000,1,1),(50000,1000,1,25500),(46340,1000,1,21937),
            (46341,1000,1,21938),(100,0,1,101),(100,-100,1,101),
            (-100,1000,1,-1),(-100,1,1,99),(-99,1,0,-1),(0,0,1,0),
            (INT_MAX,1,1,INT_MAX),(INT_MIN,1,1,INT_MAX),
            (INT_MIN,1,3,-21474836),(INT_MAX,1,2,21474836),
            (463409,1,1,2147483646),(463410,1,1,INT_MAX),(1,INT_MAX,1,1)]
    for row in golden:
        if expected(*row[:3])!=row[3]: raise AssertionError('Bad golden oracle: '+str(row))
    scores=[INT_MIN,INT_MIN+1,-1000000,-463410,-463409,-46341,-46340,-100,-99,-1,
            0,1,99,100,46340,46341,50000,463409,463410,1000000,INT_MAX-1,INT_MAX]
    rates=[INT_MIN,-1,0,1,2,99,100,1000,1000000,INT_MAX]
    cases=list(golden)
    for inputs in itertools.product(scores,rates,range(4)): cases.append((*inputs,expected(*inputs)))
    for inputs in itertools.product(range(-1000,1001,10),(0,1,100,1000,INT_MAX),range(4)):
        cases.append((*inputs,expected(*inputs)))
    rng=random.Random(0xC2C)
    for _ in range(10000):
        inputs=(rng.randint(INT_MIN,INT_MAX),rng.randint(INT_MIN,INT_MAX),rng.randrange(4))
        cases.append((*inputs,expected(*inputs)))
    data=out/'cases.bin'
    data.write_bytes(b''.join(struct.pack('<4i',*row) for row in cases))
    fixture=r'''
#include <vadefs.h>
#undef __crt_va_start
#define __crt_va_start(ap, param) __builtin_va_start(ap, param)
#undef __crt_va_arg
#define __crt_va_arg(ap, type) __builtin_va_arg(ap, type)
#undef __crt_va_end
#define __crt_va_end(ap) __builtin_va_end(ap)
#include <algorithm>
#include <cstdint>
#include <climits>
#include <cstdio>
#include <cstdlib>
#define CHECK(x) do {if(!(x)){std::puts("FAIL: " #x);std::exit(1);}}while(0)
const int MAX_INT=INT_MAX;
extern "C" void __ubsan_handle_add_overflow(void*,uintptr_t,uintptr_t) {std::puts("FAIL: signed addition overflow");std::exit(2);}
extern "C" void __ubsan_handle_mul_overflow(void*,uintptr_t,uintptr_t) {std::puts("FAIL: signed multiplication overflow");std::exit(2);}
extern "C" void __ubsan_handle_divrem_overflow(void*,uintptr_t,uintptr_t) {std::puts("FAIL: invalid signed division");std::exit(2);}
@COMMERCE@
struct Player {
 int rate,queries;
 int getCommerceRate(CommerceTypes type) {CHECK(type==COMMERCE_RESEARCH);++queries;return rate;}
} player;
#define GET_PLAYER(owner) player
struct CvCityAI {int getOwner()const{return 0;}int evaluate(int,int)const;};
int CvCityAI::evaluate(int iResult,int iI)const {
@TAIL@
struct Case {int score,rate,role,expected;};
int wmain(int argc,wchar_t** argv) {
 static_assert(sizeof(void*)==4,"x86 test required");
 static_assert(sizeof(Case)==16,"Unexpected case layout");
 CHECK(argc==2);
 FILE* file=_wfopen(argv[1],L"rb");CHECK(file!=NULL);
 const CommerceTypes roles[]={COMMERCE_GOLD,COMMERCE_RESEARCH,COMMERCE_CULTURE,COMMERCE_ESPIONAGE};
 CvCityAI city;Case row;unsigned count=0;
 while(std::fread(&row,sizeof(row),1,file)==1) {
  CHECK(row.role>=0 && row.role<4);
  player.rate=row.rate;player.queries=0;
  CHECK(city.evaluate(row.score,roles[row.role])==row.expected);
  CHECK(player.queries==(row.role==1?1:0));
  ++count;
 }
 CHECK(!std::ferror(file) && count==@COUNT@);
 std::fclose(file);
 std::puts("PASS current x86 research scaling and commerce returns match exact oracle without overflow");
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

    def run(name,code,bad=False):
        src=out/(name+'Test.cpp');exe=out/(name+'Test.exe')
        src.write_text(fixture.replace('@COMMERCE@',commerce).replace('@TAIL@',code).replace('@COUNT@',str(len(cases))))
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
            print('PASS '+str(len(cases))+' production x86 cases against exact oracle; no overflow',flush=True)

    run('ResearchBuildingEvaluation',tail)
    rejected=[]
    if args.mutations:
        variants=[
            ('NarrowSquare',replace_once(tail,'static_cast<int64_t>(iResult) * iResult','iResult * iResult')),
            ('NarrowAccumulator',replace_once(tail,'int64_t iScaledResult = iResult;','int iScaledResult = iResult;')),
            ('MissingResultCap',replace_once(tail,
                'return static_cast<int>(std::min<int64_t>(MAX_INT, std::max<int64_t>(1, iScaledResult / 100)));',
                'return static_cast<int>(std::max<int64_t>(1, iScaledResult / 100));')),
            ('ZeroResearchDivisor',replace_once(tail,
                'if (iPlayerTotal < 1)\n\t\t{\n\t\t\tiPlayerTotal = 1;\n\t\t}', '/* guard omitted */')),
            ('NonResearchBoost',replace_once(tail,'if (iI == COMMERCE_RESEARCH)','if (true)')),
            ('LostNegativeMinimum',replace_once(tail,'std::min<int64_t>(-1, iScaledResult / 100)','iScaledResult / 100'))]
        for name,code in variants:
            run(name,code,bad=True);rejected.append(name)
    (out/'results.json').write_text(json.dumps(dict(target='x86',cases=len(cases),compiler=version,
        productionPassed=True,rejectedMutations=rejected),indent=2))


if __name__=='__main__':main()
