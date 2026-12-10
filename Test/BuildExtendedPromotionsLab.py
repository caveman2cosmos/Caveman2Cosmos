"""Opt-in native performance lab builder; no game deployment or gameplay changes."""
from pathlib import Path
import argparse, hashlib, json, os, subprocess
import xml.etree.ElementTree as E

ROOT=Path(__file__).resolve().parents[1]
common=Path(subprocess.check_output(['git','rev-parse','--git-common-dir'],cwd=ROOT,text=True).strip())
if not common.is_absolute():common=ROOT/common
SHARED=common.resolve().parent
parser=argparse.ArgumentParser(description='Build the opt-in extended stack promotions lab; generated files stay in Build.')
parser.add_argument('--output',type=Path,default=SHARED/'Build/ExtendedPromotionsLab')
parser.add_argument('--baseline',default='de572ef65cc4f03c59e4eacf01cdc5503bb08a58',help='Pre-extension Git ref; default pins the measured master baseline.')
parser.add_argument('--toolchain',type=Path,default=SHARED/'Build/deps/Microsoft Visual C++ Toolkit 2003')
parser.add_argument('--windows-sdk',type=Path,default=SHARED/'Build/deps/Microsoft SDKs/Windows/v6.0')
args=parser.parse_args()
OUT=args.output.resolve();OUT.mkdir(parents=True,exist_ok=True)
WORK=ROOT
SDK=args.toolchain.resolve();PSDK=args.windows_sdk.resolve()
baseline=subprocess.check_output(['git','rev-parse',args.baseline],cwd=ROOT,text=True).strip()

def xml(data):
    r=E.fromstring(data)
    for e in r.iter():e.tag=e.tag.split('}')[-1]
    return r

def git(path):return subprocess.check_output(['git','show',baseline+':'+path],cwd=ROOT)

def function(s,signature):
    a=s.index(signature);b=s.index('{',a)+1;depth=1
    while depth:depth+=(s[b]=='{')-(s[b]=='}');b+=1
    return s[a:b]

def quoted(s):return json.dumps(s,ensure_ascii=True)

classes={e.findtext('Type'):i for i,e in enumerate(xml((WORK/'Assets/XML/Units/CIV4UnitCombatInfos.xml').read_bytes()).findall('.//UnitCombatInfo'))}
tech_defs=xml((WORK/'Assets/XML/Technologies/CIV4TechInfos.xml').read_bytes()).findall('.//TechInfo')
techs={e.findtext('Type'):i for i,e in enumerate(tech_defs)}
units={e.findtext('Type'):e for p in sorted((WORK/'Assets/XML/Units').glob('*CIV4UnitInfos.xml')) for e in xml(p.read_bytes()).findall('.//UnitInfo')}
referenced={c for u in units.values() for c in ({u.findtext('Combat')}|{e.text for e in u.findall('SubCombatTypes/SubCombatType')})}-{None,'NONE'}
for c in sorted(referenced-set(classes)):classes[c]=len(classes)
unit_ids={n:i for i,n in enumerate(sorted(units))}
domain={'DOMAIN_LAND':0,'DOMAIN_SEA':1,'DOMAIN_AIR':2,'DOMAIN_IMMOBILE':3}
stats=[('CombatPercent','COMBAT','iCombatPercent'),('AttackCombatModifierChange','ATTACK','iAttackCombatModifierChange'),
       ('DefenseCombatModifierChange','DEFENSE','iDefenseCombatModifierChange'),('CityAttackPercent','CITY_ATTACK','iCityAttack'),
       ('CityDefensePercent','CITY_DEFENSE','iCityDefense'),('ChanceFirstStrikesChange','FIRST_STRIKE_CHANCES','iChanceFirstStrikesChange'),
       ('WithdrawalChange','WITHDRAWAL','iWithdrawalChange'),('InterceptChange','INTERCEPTION','iInterceptChange'),('FriendlyHealChange','HEAL','iFriendlyHealChange')]

baseline_promos=xml(git('Assets/XML/Units/StackPromotions_CIV4PromotionInfos.xml')).findall('.//PromotionInfo')
current_promos=xml((WORK/'Assets/XML/Units/StackPromotions_CIV4PromotionInfos.xml').read_bytes()).findall('.//PromotionInfo')
assert all(p.findtext('iStackSupportProfile')!='31' for p in baseline_promos), 'Choose a baseline before the first extended implementation.'
assert [p.findtext('Type')for p in current_promos[:len(baseline_promos)]]==[p.findtext('Type')for p in baseline_promos], 'This fixture expects unchanged legacy promotion IDs.'

for name in ('master','branch'):
    path='Sources/StackPromotions.cpp'
    source=(git(path).decode() if name=='master' else (WORK/path).read_text()).replace('\r\n','\n')
    promos=xml(git('Assets/XML/Units/StackPromotions_CIV4PromotionInfos.xml') if name=='master' else (WORK/'Assets/XML/Units/StackPromotions_CIV4PromotionInfos.xml').read_bytes()).findall('.//PromotionInfo')
    production='\n'.join(function(source,'struct '+n)+';' for n in ('Profile','Pool','UnitResult','Runtime'))
    production+='\nstatic __declspec(thread) Runtime* local=NULL;\n'
    fast_aid='void buildPlanningRoles(' in source
    if fast_aid:
        # This lab measures exact effects; use the real detailed-mode predicate.
        production+='bool tracing=false,detailedEvaluation=true,planningEvaluation=false;int mechanicsDepth=0;unsigned long long planningQueries=0;\n'
        production+=function(source,'struct BuildTimer')+';\n'+function(source,'bool detailed()')+'\n'
        for signature in ('bool infoCombat(', 'bool anyInfo(', 'bool allInfo(', 'void buildPlanningRoles('):
            # The helper has a forward declaration before its definition.
            definition=source[source.index('        bool infoCombat('):]
            production+=function(definition,signature)+'\n'
    for signature in ('void recordTargets(', 'Runtime& runtime(', 'bool military(', 'bool lightRecon(',
        'int unaidedInterception(', 'template<class Unit> bool anyCombat(', 'template<class Unit> bool allCombat(',
        'bool provider(', 'bool recipient(', 'bool canReceiveSupport(', 'void add(', 'Pool& pool(', 'int weight(',
        'bool enabled(', 'int limit(', 'Effects calculate(', 'const Effects& effects('):
        if signature in source:production+=function(source,signature)+'\n'

    setup=['void setupData(bool){',f'GC.classCount={len(classes)};GC.units.resize({len(units)});GC.techs.resize({len(techs)});']
    for registry in (classes,techs,unit_ids):
        setup.extend('GC.names[%s]=%d;'%(quoted(n),i) for n,i in registry.items())
    for name_ in ('UNIT_ARCHER','UNIT_STONE_AXEMAN','UNIT_HUNTER','UNIT_SCOUT','UNIT_WORKER','UNIT_WATCHER','UNIT_THIEF'):
        u=units[name_]
        setup.append('{UnitInfo&u=GC.units[%d];u.domain=%d;u.strength=%d;u.intercept=%d;u.defensive=%s;u.cargoDomain=%d;'%(
            unit_ids[name_],domain[u.findtext('Domain')],int(u.findtext('iCombat','0'))*100,int(u.findtext('iInterceptionProbability','0')),
            'true' if u.findtext('bOnlyDefensive')=='1' else 'false',domain.get(u.findtext('DomainCargo'),-1)))
        cs={u.findtext('Combat')}|{e.text for e in u.findall('SubCombatTypes/SubCombatType')}
        setup.extend('u.classes[%d].m_bHasUnitCombat=true;u.baseClasses.push_back(%d);'%(classes[c],classes[c]) for c in sorted(cs-{None,'NONE'}))
        setup.append('}')
    for i,t in enumerate(tech_defs):setup.append('GC.techs[%d].change=%d;'%(i,int(t.findtext('iStackSupportLimitChange','0'))))
    setup.append('for(int i=0;i<MAX_TEAMS;++i)std::fill(teams[i].techs,teams[i].techs+3000,true);')
    setup.append('GC.promos.resize(%d);'%len(promos))
    for i,p in enumerate(promos):
        setup.append('{CvPromotionInfo&p=GC.promos[%d];p.mods.assign(%d,0);'%(i,len(classes)))
        for attr,tag in [('profile','iStackSupportProfile'),('family','iStackSupportFamily'),('tier','iStackSupportTier'),('kind','iStackSupportKind'),('weight','iStackSupportWeight')]:
            setup.append('p.%s=%d;'%(attr,int(p.findtext(tag,'0'))))
        setup.append('p.tech=%d;p.domain=%d;p.providerUnits=%s;'%(techs.get(p.findtext('TechPrereq'),-1),domain.get(p.findtext('StackSupportDomain'),0),quoted(p.findtext('StackSupportProviderUnits',''))))
        for attr,tag in [('attackers','bStackSupportAttackersOnly'),('carrier','bStackSupportCarrier'),('defensive','bStackSupportProviderDefensive'),('intercept','bStackSupportProviderIntercept'),('recipientIntercept','bStackSupportRecipientIntercept')]:
            setup.append('p.%s=%s;'%(attr,'true' if p.findtext(tag)=='1' else 'false'))
        for attr,tag in [('providers','StackSupportProviders'),('all','StackSupportProviderAll'),('deny','StackSupportProviderNot'),('recipients','StackSupportRecipients'),('recipientAll','StackSupportRecipientAll'),('recipientDeny','StackSupportRecipientNot')]:
            setup.extend('p.%s.push_back(%d);'%(attr,classes[c.text]) for c in p.findall(tag+'/UnitCombatType'))
        setup.extend('p.stats[%s]=%d;'%(field,int(p.findtext(tag,'0'))) for _,field,tag in stats)
        setup.extend('p.mods[%d]=%d;'%(classes[e.findtext('UnitCombatType')],int(e.findtext('iUnitCombatMod'))) for e in p.findall('UnitCombatMods/UnitCombatMod'))
        setup.append('}')
    setup.append('}')
    text=(ROOT/'Test/ExtendedPromotionsLab.cpp').read_text().replace('/* STAT_GETTERS */','\n'.join('int get%s()const{return stats[%s];}'%(getter,field) for getter,field,_ in stats))
    text=text.replace('/* PRODUCTION */',production).replace('/* XML_SETUP */','#pragma optimize("", off)\n'+'\n'.join(setup)+'\n#pragma optimize("", on)\n')
    (OUT/(name+'.cpp')).write_text(text,encoding='ascii')
    env=dict(os.environ);env['PATH']=str(SDK/'bin')+os.pathsep+env['PATH']
    for observe in (False,True):
        target=name+('-observed' if observe else '')
        args=[str(SDK/'bin/cl.exe'),'/nologo','/O2','/MD','/EHsc','/W3',
              '/I'+str(SDK/'include'),'/I'+str(PSDK/'Include'),'/I'+str(WORK/'Sources'),
              *(['/DLAB_OBSERVE'] if observe else []),'/Fe'+target+'.exe',name+'.cpp',
              '/link','/LIBPATH:'+str(SDK/'lib'),'/LIBPATH:'+str(PSDK/'Lib')]
        p=subprocess.run(args,cwd=OUT,env=env,text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
        (OUT/(target+'-build.log')).write_text(p.stdout)
        print(target,'exit',p.returncode,p.stdout[-1800:],flush=True)
        p.check_returncode()
    (OUT/(name+'-source.cpp')).write_text(source)
print('Built timing and diagnostic binaries from actual master/branch functions, VC++2003 x86 /O2 /MD.',flush=True)

(OUT/'build-info.json').write_text(json.dumps(dict(baseline=baseline,
    branchSourceSha256=hashlib.sha256((WORK/'Sources/StackPromotions.cpp').read_bytes()).hexdigest(),
    branchXmlSha256=hashlib.sha256((WORK/'Assets/XML/Units/StackPromotions_CIV4PromotionInfos.xml').read_bytes()).hexdigest(),
    toolchain=str(SDK)),indent=2))
