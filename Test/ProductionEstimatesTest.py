"""Exercise the current production-turn estimator on x86 against exact arithmetic.

Run with Python 3 and the retained Clang 23 / MSVC SDK inputs. --mutations
proves that the tests reject overflow and rounding regressions. No game or
save is launched; the actual four-argument production function is extracted.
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

ROOT = Path(__file__).resolve().parents[1]
INT_MIN, INT_MAX = -(1 << 31), (1 << 31) - 1


def expected(required, current, next_turn, rate):
    remaining = max(0, required-current-next_turn)
    if rate == 0:
        turns = remaining+1
    elif rate > 0:
        turns = (remaining+rate-1)//rate+1
    else:
        # Preserve the existing semantics for signed inputs, including C++
        # division toward zero; Python's // alone rounds toward -infinity.
        quotient = -(remaining//-rate)
        turns = quotient+int(quotient*rate < remaining)+1
    return min(INT_MAX, max(1, turns))


def replace_once(text, old, new):
    if text.count(old) != 1: raise RuntimeError('Mutation anchor changed: '+old)
    return text.replace(old,new,1)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,default=ROOT/'Build/ProductionEstimatesTest')
    parser.add_argument('--mutations',action='store_true')
    args=parser.parse_args()
    out=args.output.resolve();out.mkdir(parents=True,exist_ok=True)
    source=(ROOT/'Sources/CvCity.cpp').read_text()
    start=source.index('int CvCity::getProductionTurnsLeft(int totalRequiredProduction,')
    end=source.index('{',start)+1;depth=1
    while depth:
        depth+=(source[end]=='{')-(source[end]=='}');end+=1
    method=source[start:end]
    golden=[(100,0,10,10,10),(101,0,10,10,11),(100,100,20,10,1),
            (0,0,0,0,1),(100,0,0,0,101),(INT_MAX,0,0,0,INT_MAX),
            (INT_MAX,0,0,1,INT_MAX),(INT_MAX,INT_MIN,INT_MIN,1,INT_MAX),
            (INT_MIN,INT_MAX,INT_MAX,1,1)]
    for row in golden:
        if expected(*row[:4])!=row[4]: raise AssertionError('Bad golden oracle: '+str(row))
    boundary=[INT_MIN,INT_MIN+1,-100,-1,0,1,2,99,100,INT_MAX-1,INT_MAX]
    cases=list(golden)
    for inputs in itertools.product(boundary,repeat=4): cases.append((*inputs,expected(*inputs)))
    rng=random.Random(0xC2C)
    for _ in range(10000):
        inputs=tuple(rng.randint(INT_MIN,INT_MAX) for _ in range(4))
        cases.append((*inputs,expected(*inputs)))
    for required in (0,1,99,100,101,1000):
        for current in (0,1,100,999):
            for next_turn in (0,1,10,100):
                for rate in (0,1,3,10,100):
                    inputs=(required,current,next_turn,rate)
                    cases.append((*inputs,expected(*inputs)))
    data=out/'cases.bin'
    data.write_bytes(b''.join(struct.pack('<5i',*row) for row in cases))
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
extern "C" void __ubsan_handle_sub_overflow(void*,uintptr_t,uintptr_t) {std::puts("FAIL: signed subtraction overflow");std::exit(2);}
extern "C" void __ubsan_handle_mul_overflow(void*,uintptr_t,uintptr_t) {std::puts("FAIL: signed multiplication overflow");std::exit(2);}
extern "C" void __ubsan_handle_divrem_overflow(void*,uintptr_t,uintptr_t) {std::puts("FAIL: signed division overflow");std::exit(2);}
struct CvCity {int getProductionTurnsLeft(int,int,int,int)const;};
@METHOD@
struct Case {int required,current,nextTurn,rate,expected;};
int wmain(int argc,wchar_t** argv) {
 static_assert(sizeof(void*)==4,"x86 test required");
 static_assert(sizeof(Case)==20,"Unexpected case layout");
 CHECK(argc==2);
 FILE* file=_wfopen(argv[1],L"rb");CHECK(file!=NULL);
 CvCity city;Case row;unsigned count=0;
 while(std::fread(&row,sizeof(row),1,file)==1) {
  int actual=city.getProductionTurnsLeft(row.required,row.current,row.nextTurn,row.rate);
  CHECK(actual==row.expected && actual>=1);
  ++count;
 }
 CHECK(!std::ferror(file) && count==@COUNT@);
 std::fclose(file);
 std::puts("PASS production x86 estimates match exact oracle without signed overflow");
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
        src.write_text(fixture.replace('@METHOD@',code).replace('@COUNT@',str(len(cases))))
        cmd=[str(cc),'--target=i686-pc-windows-msvc','/nologo','/O2','/MT','/EHsc','/W0',
             '/std:c++14','/D_CRT_SECURE_NO_WARNINGS','/clang:-fuse-ld=lld',
             '/clang:-fsanitize=signed-integer-overflow','/clang:-fno-sanitize-link-runtime',
             '/I'+str(vc/'include')]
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
            print('PASS '+str(len(cases))+' production x86 cases against exact oracle; no signed overflow',flush=True)

    run('ProductionEstimates',method)
    rejected=[]
    if args.mutations:
        variants=[
            ('NarrowSubtraction',replace_once(method,'static_cast<int64_t>(totalRequiredProduction)','totalRequiredProduction')),
            ('OverflowZeroRate',replace_once(method,
                'return static_cast<int>(std::min<int64_t>(MAX_INT, remainingProduction + 1));',
                'return static_cast<int>(remainingProduction) + 1;')),
            ('NarrowTurnCounter',replace_once(method,'int64_t turnsLeft =','int turnsLeft =')),
            ('WrongRounding',replace_once(method,'turnsLeft * perTurnProduction < remainingProduction',
                'turnsLeft * perTurnProduction <= remainingProduction')),
            ('MissingFinalClamp',replace_once(method,
                'return static_cast<int>(std::min<int64_t>(MAX_INT, std::max<int64_t>(1, turnsLeft)));',
                'return static_cast<int>(std::max<int64_t>(1, turnsLeft));'))]
        for name,code in variants:
            run(name,code,bad=True);rejected.append(name)
    (out/'results.json').write_text(json.dumps(dict(target='x86',cases=len(cases),compiler=version,
        productionPassed=True,rejectedMutations=rejected),indent=2))


if __name__=='__main__':main()
