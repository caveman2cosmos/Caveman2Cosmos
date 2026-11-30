"""Check current building/project timing arithmetic on x86 against exact math.

Python 3; retained Clang 23 and MSVC/Windows SDK inputs. --mutations proves
that both original overflowing expressions and scoring regressions are caught.
Only the production timing adjustments are extracted; candidate selection,
earlier valuation and RNG are outside this fixture. No game/save is launched.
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


def function(source,signature):
    start=source.index(signature);end=source.index('{',start)+1;depth=1
    while depth:
        depth+=(source[end]=='{')-(source[end]=='}');end+=1
    return source[start:end]


def expected(score,turns):
    return max(1,score*100//(turns+3)),max(1,score*1000//max(1,turns+10))


def replace_once(text,old,new):
    if text.count(old)!=1: raise RuntimeError('Mutation anchor changed: '+old)
    return text.replace(old,new,1)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,default=ROOT/'Build/AiTimingScoresTest')
    parser.add_argument('--mutations',action='store_true')
    args=parser.parse_args()
    out=args.output.resolve();out.mkdir(parents=True,exist_ok=True)
    source=(ROOT/'Sources/CvCityAI.cpp').read_text()
    buildings=function(source,'bool CvCityAI::AI_scoreBuildingsFromListThreshold(')
    projects=function(source,'ProjectTypes CvCityAI::AI_bestProject() const')
    building=next(line.strip() for line in buildings.splitlines()
                  if line.strip().startswith('iValue = std::max<int64_t>(1, iValue * 100 /'))
    division=next(line.strip() for line in projects.splitlines() if 'iValue /=' in line)
    scale=next(line.strip() for line in projects.splitlines() if 'iValue *= 1000;' in line)
    minimum=next(line.strip() for line in projects.splitlines() if 'iValue = std::max(1, iValue);' in line)
    building_type=re.search(r'\b(int64_t|int) iValue = 0;',buildings).group(1)
    project_type=re.search(r'\b(int64_t|int) iValue = AI_projectValue',projects).group(1)
    # Respect the original project's pre-scaling MAX_INT/1000 assertion.
    max_score=INT_MAX//1000-1
    golden=[(1000,10,7692,50000),(1,0,33,100),(0,0,1,1),
            (1000,INT_MAX,1,1),(max_score,0,71582733,214748200),
            (1000,INT_MAX-9,1,1)]
    for row in golden:
        if expected(*row[:2])!=row[2:]: raise AssertionError('Bad golden oracle: '+str(row))
    turns=[0,1,2,3,9,10,20,100,INT_MAX-11,INT_MAX-10,INT_MAX-9,
           INT_MAX-4,INT_MAX-3,INT_MAX-2,INT_MAX-1,INT_MAX]
    cases=list(golden)
    for inputs in itertools.product((0,1,2,10,100,1000,max_score),turns):
        cases.append((*inputs,*expected(*inputs)))
    for inputs in itertools.product((0,1,99,100,1000,max_score),range(301)):
        cases.append((*inputs,*expected(*inputs)))
    rng=random.Random(0xC2C)
    for _ in range(10000):
        inputs=rng.randint(0,max_score),rng.randint(0,INT_MAX)
        cases.append((*inputs,*expected(*inputs)))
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
extern "C" void __ubsan_handle_add_overflow(void*,uintptr_t,uintptr_t) {std::puts("FAIL: signed addition overflow");std::exit(2);}
extern "C" void __ubsan_handle_mul_overflow(void*,uintptr_t,uintptr_t) {std::puts("FAIL: signed multiplication overflow");std::exit(2);}
extern "C" void __ubsan_handle_divrem_overflow(void*,uintptr_t,uintptr_t) {std::puts("FAIL: invalid signed division");std::exit(2);}
int64_t buildingScore(int score,int iTurnsLeft) {
 @BUILDING_TYPE@ iValue=score;
 @BUILDING@
 return iValue;
}
int64_t projectScore(int score,int iTurnsLeft) {
 @PROJECT_TYPE@ iValue=score;
 @SCALE@
 @DIVISION@
 @MINIMUM@
 return iValue;
}
struct Case {int score,turns,building,project;};
int wmain(int argc,wchar_t** argv) {
 static_assert(sizeof(void*)==4,"x86 test required");
 static_assert(sizeof(Case)==16,"Unexpected case layout");
 CHECK(argc==2);FILE* file=_wfopen(argv[1],L"rb");CHECK(file!=NULL);
 Case row;unsigned count=0;
 while(std::fread(&row,sizeof(row),1,file)==1) {
  CHECK(buildingScore(row.score,row.turns)==row.building);
  CHECK(projectScore(row.score,row.turns)==row.project);
  ++count;
 }
 CHECK(!std::ferror(file) && count==@COUNT@);std::fclose(file);
 std::puts("PASS current x86 timing scores match exact oracle without signed overflow");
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

    def run(name,b=building,d=division,m=minimum,bad=False):
        src=out/(name+'Test.cpp');exe=out/(name+'Test.exe')
        code=fixture.replace('@BUILDING_TYPE@',building_type).replace('@PROJECT_TYPE@',project_type)
        code=code.replace('@BUILDING@',b).replace('@SCALE@',scale).replace('@DIVISION@',d).replace('@MINIMUM@',m)
        src.write_text(code.replace('@COUNT@',str(len(cases))))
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
            if name.startswith('Original') and 'signed addition overflow' not in result.stdout:
                raise AssertionError('Original overflow not detected: '+result.stdout)
            print('PASS rejected '+name,flush=True)
        else:
            if result.returncode: raise AssertionError(result.stdout)
            print('PASS '+str(len(cases))+' production x86 timing-score cases; no overflow',flush=True)

    run('AiTimingScores')
    rejected=[]
    if args.mutations:
        variants=[
            ('OriginalBuildingOverflow',replace_once(building,'static_cast<int64_t>(iTurnsLeft)','iTurnsLeft'),division,minimum),
            ('OriginalProjectOverflow',building,'iValue /= std::max(1, (iTurnsLeft + 10));',minimum),
            ('ChangedBuildingOffset',replace_once(building,'+ 3','+ 4'),division,minimum),
            ('ChangedProjectOffset',building,replace_once(division,'+ 10','+ 9'),minimum),
            ('LostBuildingMinimum',replace_once(building,'std::max<int64_t>(1,','std::max<int64_t>(0,'),division,minimum),
            ('LostProjectMinimum',building,division,replace_once(minimum,'std::max(1,','std::max(0,'))]
        for name,b,d,m in variants:
            run(name,b,d,m,bad=True);rejected.append(name)
    (out/'results.json').write_text(json.dumps(dict(target='x86',cases=len(cases),compiler=version,
        productionPassed=True,rejectedMutations=rejected),indent=2))


if __name__=='__main__':main()
