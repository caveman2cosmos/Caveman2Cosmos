"""Run the current AI_join admission checks on x86 with overflow detection.

Python 3; Clang 23 plus the retained MSVC/Windows SDK inputs. No game or save
is launched. The fixture extracts the production prefix and default argument;
later city/specialist selection remains outside this focused test.
"""
from pathlib import Path
import argparse
import json
import os
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=ROOT/'Build/AiSpecialistSettlementTest')
    parser.add_argument('--mutations', action='store_true')
    args = parser.parse_args()
    out = args.output.resolve(); out.mkdir(parents=True, exist_ok=True)
    source = (ROOT/'Sources/CvUnitAI.cpp').read_text()
    start = source.index('bool CvUnitAI::AI_join(int iMaxCount)')
    end = source.index('\n\tconst CvPlot* pBestPlot', start)
    prefix = source[start:end]
    declaration = re.search(r'bool AI_join\(int iMaxCount\s*=\s*[^;]+;',
                            (ROOT/'Sources/CvUnitAI.h').read_text()).group(0)
    fixture = r'''
#include <vadefs.h>
#undef __crt_va_start
#define __crt_va_start(ap, param) __builtin_va_start(ap, param)
#undef __crt_va_arg
#define __crt_va_arg(ap, type) __builtin_va_arg(ap, type)
#undef __crt_va_end
#define __crt_va_end(ap) __builtin_va_end(ap)
#include <cstdio>
#include <cstdlib>
#include <cstdint>
#include <climits>
#include <cstring>
#define CHECK(x) do {if(!(x)){std::puts("FAIL: " #x);std::exit(1);}}while(0)
#define PROFILE_FUNC()
const int MAX_INT=INT_MAX;
// Local UBSan handlers keep this x86 test independent of sanitizer runtimes.
extern "C" void __ubsan_handle_add_overflow(void*,uintptr_t,uintptr_t) {std::puts("FAIL: signed addition overflow");std::exit(2);}
extern "C" void __ubsan_handle_sub_overflow(void*,uintptr_t,uintptr_t) {std::puts("FAIL: signed subtraction overflow");std::exit(2);}
struct Player {int cities;int getNumCities()const{return cities;}} player;
#define GET_PLAYER(owner) player
struct Game {
 int roll,draws;
 int getSorenRandNum(int bound,const char* label) {
  CHECK(bound==11 && std::strcmp(label,"Settle GG")==0);
  ++draws; return roll;
 }
} game;
struct Globals {Game& getGame(){return game;}} GC;
struct CvUnitAI {int getOwner()const{return 0;} @DECLARATION@};
@PREFIX@
 // Reaching this point means the production gate allowed city selection.
 return true;
}
int main() {
 static_assert(sizeof(void*)==4,"x86 test required");
 CvUnitAI unit;
 const int limits[]={INT_MIN,-1,0,1,2,4,6,INT_MAX-5,INT_MAX-4,INT_MAX-1,INT_MAX};
 const int cityCounts[]={0,1,5};
 int cases=0;
 for(int cities:cityCounts) for(int roll=0;roll<11;++roll) {
  player.cities=cities;game.roll=roll;
  for(int limit:limits) {
   game.draws=0;
   const bool actual=unit.AI_join(limit);
   // Wide independent oracle: finite limits keep the original comparison.
   const bool expected=cities!=0 && (limit==0 || limit==INT_MAX ||
       int64_t(roll)>=int64_t(limit)+5);
   CHECK(actual==expected);
   CHECK(game.draws==((cities!=0 && limit!=0)?1:0));
   ++cases;
  }
  game.draws=0;
  CHECK(unit.AI_join()==(cities!=0));
  CHECK(game.draws==(cities!=0?1:0));
  ++cases;
 }
 CHECK(cases==396);
 std::puts("PASS 396 x86 AI_join cases: finite/default/unrestricted limits, integer boundaries, all rolls, no-city early return, exact RNG count/bound/label and no signed overflow");
}
'''
    common = Path(subprocess.check_output(['git','rev-parse','--git-common-dir'], cwd=ROOT, text=True).strip())
    if not common.is_absolute(): common = ROOT/common
    shared = common.resolve().parent
    cc = Path(os.environ.get('C2C_CLANG23', str(shared/'Build/PerformanceFinalClang23_2026-11-25/llvm/bin/clang-cl.exe')))
    version = subprocess.check_output([str(cc),'--version'], text=True)
    if not re.search(r'clang version 23\.',version): raise RuntimeError('Clang 23 required: '+version)
    vc = Path(os.environ.get('C2C_TEST_MSVC', str(shared/'Build/OpenCiv4/deps/msvc/VC/Tools/MSVC/14.44.35207')))
    kits = Path(os.environ.get('C2C_TEST_WINDOWS_KITS', str(shared/'Build/OpenCiv4/deps/msvc/Windows Kits/10')))
    sdk = os.environ.get('C2C_TEST_WINDOWS_SDK','10.0.26100.0')
    libs = vc/'lib/x86'
    if not libs.exists(): libs = shared/'Build/CrossCompilerDeterminism/msvc/lib/x86'
    libs = Path(os.environ.get('C2C_TEST_MSVC_LIB',str(libs)))
    env = dict(os.environ);env['PATH']=str(cc.parent)+os.pathsep+env['PATH']

    def run(name, code, bad=False):
        src=out/(name+'Test.cpp');exe=out/(name+'Test.exe')
        src.write_text(fixture.replace('@DECLARATION@',declaration).replace('@PREFIX@',code))
        cmd=[str(cc),'--target=i686-pc-windows-msvc','/nologo','/O2','/MT','/EHsc','/W0',
             '/std:c++14','/clang:-fuse-ld=lld','/clang:-fsanitize=signed-integer-overflow',
             '/clang:-fno-sanitize-link-runtime','/I'+str(vc/'include')]
        cmd+=['/I'+str(kits/'Include'/sdk/p) for p in ('ucrt','shared','um')]
        cmd+=[str(src),'/Fo'+str(out/(name+'Test.obj')),'/Fe'+str(exe),'/link','/LIBPATH:'+str(libs),
              '/NODEFAULTLIB:clang_rt.ubsan_standalone.lib','/NODEFAULTLIB:clang_rt.ubsan_standalone_cxx.lib']
        cmd+=['/LIBPATH:'+str(kits/'Lib'/sdk/p/'x86') for p in ('ucrt','um')]
        build=subprocess.run(cmd,cwd=out,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
        (out/(name+'-build.log')).write_text(build.stdout)
        if build.returncode: raise RuntimeError(build.stdout)
        result=subprocess.run([str(exe)],cwd=out,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,timeout=30)
        (out/(name+'-run.log')).write_text(result.stdout)
        if bad:
            if result.returncode not in (1,2) or 'FAIL:' not in result.stdout:
                raise AssertionError('Mutation escaped or crashed: '+name+'\n'+result.stdout)
            if name=='OriginalOverflow' and 'signed addition overflow' not in result.stdout:
                raise AssertionError('Original overflow was not detected: '+result.stdout)
            print('PASS rejected '+name,flush=True)
        else:
            if result.returncode: raise AssertionError(result.stdout)
            print(result.stdout,end='',flush=True)

    run('AiSpecialistSettlement',prefix)
    rejected=[]
    if args.mutations:
        gate_start=prefix.index('\n\tif (iMaxCount)\n')
        original=prefix[:gate_start]+'''\n\tif (iMaxCount && GC.getGame().getSorenRandNum(11, "Settle GG") < iMaxCount + 5)
\t{ return false; }\n'''
        variants=[('OriginalOverflow',original),
                  ('SkippedUnlimitedDraw',prefix.replace('if (iMaxCount)','if (iMaxCount && iMaxCount != MAX_INT)')),
                  ('UnlimitedRejected',prefix.replace('iMaxCount != MAX_INT && ','')),
                  ('ChangedFiniteBoundary',prefix.replace('iSettleRoll - 5 < iMaxCount','iSettleRoll - 5 <= iMaxCount'))]
        for name,code in variants:
            run(name,code,bad=True);rejected.append(name)
    (out/'results.json').write_text(json.dumps(dict(target='x86',cases=396,compiler=version,
        productionPassed=True,rejectedMutations=rejected),indent=2))


if __name__=='__main__':main()
