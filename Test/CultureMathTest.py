"""Current culture arithmetic and call sites, exact oracles, x86 overflow checks.

Run with Python 3 and retained Clang 23 / MSVC SDK inputs. --mutations proves
that the fixture rejects representative helper and caller regressions. These
are extracted native tests, not a full game/save compatibility benchmark.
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
LO,HI=-(1<<31),(1<<31)-1


def trunc(n,d):
    return -(abs(n)//d) if n<0 else n//d


def clamp(n):return min(HI,max(LO,n))


def scaled(n,f,d):return 0 if n<=0 or f<=0 else clamp(n*f//d)


def percent(n,total,digits=0):
    return 0 if total<=0 else clamp(trunc(100*n*10**max(0,digits),total))


def function(text,signature):
    start=text.index(signature);at=text.index('{',start)+1;depth=1
    while depth:
        depth+=(text[at]=='{')-(text[at]=='}');at+=1
    return text[start:at]


def declaration(text,start):
    at=text.index(start);return text[at:text.index(';',at)+1]


def expression(text,start):
    at=text.index(start);end=text.index('(',at)+1;depth=1
    while depth:
        depth+=(text[end]=='(')-(text[end]==')');end+=1
    return text[at:end]


def extract():
    sources={n:(ROOT/'Sources'/n).read_text() for n in
             ('CvCity.cpp','CvPlot.cpp','CvTeam.cpp','CvUnit.cpp','CvPlayer.cpp','CvPlayerAI.cpp','CvGameTextMgr.cpp')}
    functions={}
    signatures={
      'CvCity.cpp':['int CvCity::getCultureTimes100(', 'int CvCity::countTotalCultureTimes100()',
        'int64_t CvCity::countTotalCultureTimes100Wide()', 'int CvCity::calculateCulturePercent(',
        'int CvCity::calculateTeamCulturePercent(', 'int CvCity::getCulturePercentAnger()',
        'void CvCity::setCulture(', 'void CvCity::changeCulture(', 'void CvCity::changeCultureTimes100('],
      'CvPlot.cpp':['int CvPlot::countTotalCulture()', 'int64_t CvPlot::countTotalCultureWide()',
        'int64_t CvPlot::countFriendlyCulture(', 'int CvPlot::calculateCulturePercent(',
        'int CvPlot::calculateTeamCulturePercent(', 'void CvPlot::changeCulture('],
      'CvTeam.cpp':['void CvTeam::setWarWearinessTimes100(',
        'void CvTeam::changeWarWearinessTimes100(TeamTypes eIndex, int iChange)',
        'void CvTeam::changeWarWearinessTimes100(TeamTypes eOtherTeam, const CvPlot& kPlot, int iFactor)']}
    for file,items in signatures.items():
        for sig in items:functions[sig]=function(sources[file],sig)
    cost=function(sources['CvPlayer.cpp'],'int64_t CvPlayer::getEspionageMissionBaseCost(')
    cost=cost[cost.index('const int iCultureAmount ='):]
    spy_cost=declaration(cost,'const int iCultureAmount =')+'\n'+declaration(cost,'iMissionCost = iBaseMissionCost')
    execution=function(sources['CvPlayer.cpp'],'bool CvPlayer::doEspionageMission(')
    spy_exec=declaration(execution,'const int iCultureAmount =')+'\n'+declaration(execution,'const int iPlotCultureAmount =')
    ui=function(sources['CvGameTextMgr.cpp'],'void CvGameTextMgr::setEspionageCostHelp(')
    ui=ui[ui.index('TXT_KEY_ESPIONAGE_HELP_INSERT_CULTURE'):]
    spy_ui=expression(ui,'std::max(1, CultureMath::scaledAmount(')
    work=function(sources['CvUnit.cpp'],'bool CvUnit::greatWork()')
    work=work[work.index('const int64_t iCultureToAdd ='):]
    work=work[:work.index('if (iNumTurnsApplied > 0)')]+function(work,'if (iNumTurnsApplied > 0)')
    influence=function(sources['CvUnit.cpp'],'void CvUnit::influencePlots(')
    influence=influence[influence.index('int iCultureTransfer = CultureMath::clampToInt('):]
    influence=influence[:influence.index('if (iCultureTransfer > 0)')]
    pillage=function(sources['CvUnit.cpp'],'int CvUnit::doPillageInfluence()')
    pillage=pillage[pillage.index('int iCultureTransfer = CultureMath::scaledAmount('):]
    end=pillage.index('if (iTargetCulture <= iCultureTransfer)')
    pillage=pillage[:end]+function(pillage,'if (iTargetCulture <= iCultureTransfer)')
    found=function(sources['CvPlayerAI.cpp'],'int CvPlayerAI::AI_foundValue(')
    threshold=declaration(found,'const int64_t iClaimThreshold =')
    claim=declaration(found,'const int64_t claim =')+'\n'+declaration(found,'const int64_t resistance =')+'\n'+declaration(found,'iCultureMultiplier = static_cast<int>')
    liberation=function(sources['CvCity.cpp'],'PlayerTypes CvCity::getLiberationPlayer(')
    liberation=liberation[liberation.index('int64_t iCultureTimes100 ='):]
    end=liberation.index('const int64_t iValue =')
    liberation=liberation[:end]+declaration(liberation,'const int64_t iValue =')
    setter=function(sources['CvPlot.cpp'],'void CvPlot::setCulture(')
    rescale=function(setter,'if (iNewValue > 1000000000)')
    return functions,dict(SPY_COST=spy_cost,SPY_EXECUTION=spy_exec,SPY_UI=spy_ui,WORK=work,
                         INFLUENCE=influence,PILLAGE=pillage,CLAIM_THRESHOLD=threshold,CLAIM=claim,
                         LIBERATION=liberation,RESCALE=rescale)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,default=ROOT/'Build/CultureMathTest')
    parser.add_argument('--mutations',action='store_true')
    args=parser.parse_args();out=args.output.resolve();out.mkdir(parents=True,exist_ok=True)
    count=int(re.search(r'#define MAX_PLAYERS\s+\((\d+)\)',(ROOT/'Sources/CvDefines.h').read_text()).group(1))
    limit=count*HI;rng=random.Random(0xC2C)
    math=[]
    def add(op,a=0,b=0,c=0,d=0,e1=0,e2=0,e3=0):math.append((op,a,b,c,d,e1,e2,e3))
    values=[-(1<<63),LO-1,LO,-1,0,1,HI,HI+1,(1<<63)-1]
    for a in values:add(0,a,e1=clamp(a))
    for a,f,d in itertools.product([-1,0,1,HI-1,HI,HI+1,limit,(1<<63)-1],[-1,0,1,10,100,HI],[1,100,10000,HI]):
        add(1,a,f,d,e1=scaled(a,f,d))
    for a,b,digits in itertools.product([-2*HI,-HI,-1,0,1,HI,limit],[-1,0,1,3,HI,limit],[0,1,2,3,8,12,30]):
        add(2,a,b,digits,e1=percent(a,b,digits))
    for old,delta,flag in itertools.product([0,1,100,HI-1,HI],[LO,-100,-1,0,1,100,HI],[0,1]):
        add(3,old,delta,flag,e1=max(0,clamp(old+delta)),e2=int(delta!=0),e3=(2+flag if delta else 0))
    for value,flags in itertools.product([0,1,HI//100,HI//100+1,HI],range(8)):
        add(4,value,flags,e1=clamp(100*value),e2=1,e3=flags)
    for old,delta,flags in itertools.product([0,1,100,HI-1,HI],[LO,-100,-1,0,1,100,HI],range(4)):
        change=clamp(100*delta)
        add(5,old,delta,flags,e1=min(HI,max(0,old+change)),e2=int(change!=0),e3=(change//100 if change>99 else 0))
    for old,delta in itertools.product([0,1,HI-1,HI],[LO,-100,-1,0,1,100,HI]):
        add(6,old,delta,e1=max(0,clamp(old+delta)))
    for city,plot,factor,cost in itertools.product([0,1,HI,HI+1,limit],[0,1,HI,limit],[0,1,10,100,HI],[0,100,HI]):
        amount=max(1,scaled(city,factor,10000));plot_amount=max(1,scaled(plot,factor,100))
        add(7,city,plot,factor,cost,amount,plot_amount,17+cost*amount//100)
    for value,turns in itertools.product([0,1,100,HI//100,HI],[0,1,2,10,1000]):
        q=min(HI,100*value//turns) if turns else 0
        rem=100*value%turns if turns else 0
        add(8,value,turns,0,0,min(HI,q*turns+rem),turns*int(q!=0)+int(rem!=0),
            turns*(q//100 if q>99 else 0)+(rem//100 if rem>99 else 0))
    for mult,dist,target,fort in itertools.product([1,100,10000,HI],[1,25,100],[1,100,HI],[0,1]):
        transfer=min(target,max(0,clamp((mult*dist//100)*target//10000)))
        if fort and transfer==target:transfer-=1
        add(9,mult,dist,target,fort,transfer)
    for target,factor in itertools.product([1,100,HI],[0,1,100,HI]):
        add(10,target,factor,e1=min(target,max(1,scaled(target,factor,100))))
    for own,other,threshold,easy in itertools.product([0,1,HI],[0,1,HI],[0,1,HI],[0,1]):
        t=max(1,threshold)*(140 if easy else 100)
        add(11,own,other,threshold,easy,min(100,(100*own+t)//((100*max(1,other)+t)//100)))
    for own,total,distance,flags in itertools.product([0,1,HI],[HI,limit],[0,1,100],range(4)):
        v=own*3//2 if flags&1 else own
        if flags&2:v=(2*v+total)//2
        add(12,own,total,distance,flags,max(100,v)//max(1,distance))
    for old,other,delta in itertools.product([0,999999999,1000000000,HI],[1,999999999,HI],[0,1,100,HI]):
        new=max(0,clamp(old+delta))
        reduce=delta!=0 and new!=old and new>1000000000
        add(13,old,other,delta,e1=(new//10 if reduce else new),e2=(other//10 if reduce else other))
    for _ in range(4000):
        a=rng.randint(-2*HI,limit);total=rng.randint(0,limit);digits=rng.choice([0,1,2,6,12])
        add(2,a,total,digits,e1=percent(a,total,digits))
    (out/'math.bin').write_bytes(b''.join(struct.pack('<i7q',*r) for r in math))
    worlds=[]
    for iteration in range(130):
        plots=[rng.choice([0,1,100,HI,rng.randint(0,HI)]) for _ in range(count)]
        cities=[rng.choice([-1,0,1,HI,rng.randint(0,HI)]) for _ in range(count)]
        alive=[rng.randrange(2) for _ in range(count)];team=[rng.randrange(4) for _ in range(count)]
        if iteration==0:plots=[0]*count;cities=[0]*count;alive=[0]*count
        if iteration==1:plots=[HI]*count;cities=[HI]*count;alive=[1]*count
        wars=[0]*4
        for a in range(4):
            for b in range(a+1,4):
                if rng.randrange(2):wars[a]|=1<<b;wars[b]|=1<<a
        vassals=[rng.randrange(16) for _ in range(4)];borders=[rng.randrange(16) for _ in range(4)]
        digits=rng.choice([0,1,2,6,12]);owner=team[0]
        war_mod=rng.choice([-150,-100,0,50,150]);anger=400
        factor=rng.choice([LO,-100,0,1,100,HI]);old=rng.choice([0,HI-1,HI]);rebel=rng.randrange(3)
        city_values=[max(0,x) if x>=0 else HI for x in cities]
        pt=sum(x for x,live in zip(plots,alive) if live);ct=sum(x for x,live in zip(city_values,alive) if live)
        angry=0
        for i in range(count):
            if alive[i] and team[i]!=owner and plots[i]>0:
                v=plots[i]
                if wars[team[i]]&(1<<owner):v=v*max(0,100+war_mod)//100
                angry+=v
        anger_value=clamp(anger*angry//pt) if pt else 0
        friendly=[sum(plots[i] for i in range(count) if alive[i] and
                     (team[i]==t or (vassals[team[i]]&(1<<t)) or (borders[team[i]]&(1<<t)))) for t in range(4)]
        enemy=(owner+1)%4;total=friendly[owner]+friendly[enemy]
        ratio=percent(friendly[enemy],total) if total else 100
        if rebel==1:ratio=min(40,ratio)
        elif rebel==2:ratio=min(60,ratio)
        weariness=max(0,clamp(old+clamp(ratio*factor)))
        results=[pt,clamp(pt),ct,clamp(ct),anger_value,weariness]+friendly
        results += [percent(x,pt,digits) for x in plots]+[percent(x,ct) for x in city_values]
        results += [sum(percent(plots[i],pt) for i in range(count) if alive[i] and team[i]==t) for t in range(4)]
        results += [sum(percent(city_values[i],ct) for i in range(count) if alive[i] and team[i]==t) for t in range(4)]
        inputs=plots+cities+alive+team+wars+vassals+borders+[digits,owner,war_mod,anger,factor,old,rebel]
        worlds.append((inputs,results))
    result_count=18+2*count;world_bytes=4*(4*count+19)
    (out/'worlds.bin').write_bytes(b''.join(struct.pack('<'+'i'*len(i),*i)+struct.pack('<'+'q'*len(r),*r) for i,r in worlds))
    helper=(ROOT/'Sources/CultureMath.h').read_text();functions,parts=extract()
    fixture=(ROOT/'Test/CultureMathFixtureTest.cpp').read_text()
    common=Path(subprocess.check_output(['git','rev-parse','--git-common-dir'],cwd=ROOT,text=True).strip())
    if not common.is_absolute():common=ROOT/common
    shared=common.resolve().parent
    cc=Path(os.environ.get('C2C_CLANG23',str(shared/'Build/PerformanceFinalClang23_2026-11-25/llvm/bin/clang-cl.exe')))
    version=subprocess.check_output([str(cc),'--version'],text=True)
    if not re.search(r'clang version 23\.',version):raise RuntimeError('Clang 23 required: '+version)
    vc=Path(os.environ.get('C2C_TEST_MSVC',str(shared/'Build/OpenCiv4/deps/msvc/VC/Tools/MSVC/14.44.35207')))
    kits=Path(os.environ.get('C2C_TEST_WINDOWS_KITS',str(shared/'Build/OpenCiv4/deps/msvc/Windows Kits/10')))
    sdk=os.environ.get('C2C_TEST_WINDOWS_SDK','10.0.26100.0');libs=vc/'lib/x86'
    if not libs.exists():libs=shared/'Build/CrossCompilerDeterminism/msvc/lib/x86'
    libs=Path(os.environ.get('C2C_TEST_MSVC_LIB',str(libs)))
    env=dict(os.environ);env['PATH']=str(cc.parent)+os.pathsep+env['PATH']

    def run(name,h=helper,f=functions,p=parts,bad=False):
        code=fixture.replace('// @HELPER@',h).replace('// @FUNCTIONS@','\n'.join(f.values()))
        for token,value in p.items():code=code.replace('// @'+token+'@',value).replace('@'+token+'@',value)
        for token,value in dict(PLAYERS=count,WORLD_RESULTS=result_count,WORLD_BYTES=world_bytes,MATH_COUNT=len(math),WORLD_COUNT=len(worlds)).items():code=code.replace('@'+token+'@',str(value))
        src=out/(name+'Test.cpp');exe=out/(name+'Test.exe');src.write_text(code)
        cmd=[str(cc),'--target=i686-pc-windows-msvc','/nologo','/O2','/MT','/EHsc','/W0','/std:c++14',
             '/D_CRT_SECURE_NO_WARNINGS','/clang:-fuse-ld=lld','/clang:-fsanitize=signed-integer-overflow,integer-divide-by-zero',
             '/clang:-fno-sanitize-link-runtime','/I'+str(vc/'include')]
        cmd+=['/I'+str(kits/'Include'/sdk/x) for x in ('ucrt','shared','um')]
        cmd+=[str(src),'/Fo'+str(out/(name+'Test.obj')),'/Fe'+str(exe),'/link','/LIBPATH:'+str(libs),
              '/NODEFAULTLIB:clang_rt.ubsan_standalone.lib','/NODEFAULTLIB:clang_rt.ubsan_standalone_cxx.lib']
        cmd+=['/LIBPATH:'+str(kits/'Lib'/sdk/x/'x86') for x in ('ucrt','um')]
        build=subprocess.run(cmd,cwd=out,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
        (out/(name+'-build.log')).write_text(build.stdout)
        if build.returncode:raise RuntimeError(build.stdout)
        result=subprocess.run([str(exe),str(out/'math.bin'),str(out/'worlds.bin')],cwd=out,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,timeout=60)
        (out/(name+'-run.log')).write_text(result.stdout)
        if bad:
            if result.returncode not in (1,2) or 'FAIL:' not in result.stdout:raise AssertionError('Mutation escaped or crashed: '+name+'\n'+result.stdout)
            print('PASS rejected '+name,flush=True)
        else:
            if result.returncode:raise AssertionError(result.stdout)
            print('PASS '+str(len(math))+' x86 arithmetic/pipeline cases and '+str(len(worlds))+' multi-player worlds',flush=True)

    run('CultureMath')
    rejected=[]
    if args.mutations:
        variants=[]
        def header_mutation(name,old,new):variants.append((name,replace_once(helper,old,new),functions,parts))
        def function_mutation(name,key,old,new):
            f=dict(functions);f[key]=replace_once(f[key],old,new);variants.append((name,helper,f,parts))
        def part_mutation(name,key,old,new):
            p=dict(parts);p[key]=replace_once(p[key],old,new);variants.append((name,helper,functions,p))
        header_mutation('MissingUpperClamp','if (value > INT_MAX) return INT_MAX;','/* upper clamp omitted */')
        header_mutation('NarrowScale','culture * factor / divisor','static_cast<int>(culture) * factor / divisor')
        header_mutation('NarrowPercent','const long long numerator = 100 * culture;','const int numerator = 100 * static_cast<int>(culture);')
        header_mutation('MissingExtraDigits','if (extraDigits > 0)','if (false)')
        function_mutation('NarrowPlotSum','int64_t CvPlot::countTotalCultureWide()','int64_t iTotalCulture = 0;','int iTotalCulture = 0;')
        function_mutation('NarrowCitySum','int64_t CvCity::countTotalCultureTimes100Wide()','int64_t iTotalCulture = 0;','int iTotalCulture = 0;')
        function_mutation('NarrowPlotChange','void CvPlot::changeCulture(','static_cast<int64_t>(getCulture(eIndex)) + iChange','getCulture(eIndex) + iChange')
        function_mutation('MissingOpenBorders','int64_t CvPlot::countFriendlyCulture(','kLoopTeam.isOpenBorders(eTeam)','false')
        function_mutation('NarrowAnger','int CvCity::getCulturePercentAnger()','int64_t iAngryCulture = 0;','int iAngryCulture = 0;')
        function_mutation('NarrowWeariness','void CvTeam::changeWarWearinessTimes100(TeamTypes eIndex, int iChange)',
            'static_cast<int64_t>(getWarWearinessTimes100(eIndex)) + iChange','getWarWearinessTimes100(eIndex) + iChange')
        part_mutation('CappedSpyTotal','SPY_COST','pCity->countTotalCultureTimes100Wide()','pCity->countTotalCultureTimes100()')
        part_mutation('NarrowGreatWork','WORK','const int64_t iCultureToAdd = 100LL','const int iCultureToAdd = 100')
        part_mutation('NarrowInfluence','INFLUENCE','static_cast<int64_t>(iMult) * iDistanceMultiplier','iMult * iDistanceMultiplier')
        part_mutation('NarrowFoundClaim','CLAIM','100LL * pLoopPlot->getCulture(getID())','100 * pLoopPlot->getCulture(getID())')
        part_mutation('NarrowLiberation','LIBERATION','int64_t iCultureTimes100 =','int iCultureTimes100 =')
        part_mutation('MissingPlotRescale','RESCALE','iNewValue /= 10;','/* reduction omitted */')
        for name,h,f,p in variants:run(name,h,f,p,bad=True);rejected.append(name)
    (out/'results.json').write_text(json.dumps(dict(target='x86',players=count,arithmeticCases=len(math),worldCases=len(worlds),
        compiler=version,productionPassed=True,rejectedMutations=rejected),indent=2))


def replace_once(text,old,new):
    if text.count(old)!=1:raise RuntimeError('Mutation anchor changed: '+old)
    return text.replace(old,new,1)


if __name__=='__main__':main()
