"""Opt-in native contracts for actual Fast Aid scopes, XML roles and formations.

BuildExtendedPromotionsLab.py --output <lab> must be run first.
"""
from pathlib import Path
import argparse,hashlib,json,os,subprocess,xml.etree.ElementTree as E
ROOT=Path(__file__).resolve().parents[1]
p=argparse.ArgumentParser();p.add_argument('--lab',type=Path,required=True);args=p.parse_args()
lab=args.lab.resolve();source=(ROOT/'Sources/StackPromotions.cpp').read_text();header=(ROOT/'Sources/StackPromotions.h').read_text()
assert json.loads((lab/'build-info.json').read_text())['branchSourceSha256']==hashlib.sha256((ROOT/'Sources/StackPromotions.cpp').read_bytes()).hexdigest()
def function(s,sig):
 a=s.index(sig);b=s.index('{',a)+1;depth=1
 while depth:depth+=(s[b]=='{')-(s[b]=='}');b+=1
 return s[a:b]
def xml(path):
 root=E.fromstring(path.read_bytes())
 for e in root.iter():e.tag=e.tag.split('}')[-1]
 return root
cpp=(lab/'branch.cpp').read_text().split('int main(',1)[0]
cpp=cpp.replace('struct CvUnit;','typedef int AreaAITypes;const int NO_AREAAI=-1,AREAAI_NEUTRAL=6;struct CvArea{int posture;CvArea():posture(0){}int getAreaAIType(int)const{return posture;}} areaState;struct CvSelectionGroup;struct CvUnit;',1)
cpp=cpp.replace('int getID()const{return id;}','CvSelectionGroup*group;CvSelectionGroup*getGroup()const{return group;}CvArea*area()const{return &areaState;}int getID()const{return id;}',1)
cpp+=function((ROOT/'Sources/CvEnums.h').read_text(),'enum UnitAITypes')+';\n'
cpp+=function(header,'enum EvaluationPhase')+';\n'+function(header,'class EvaluationScope')+';\n'+function(header,'class MechanicsScope')+';\n'
cpp+='unsigned long long phaseCalls[NUM_PHASES]={0},roleCalls[NUM_UNITAI_TYPES]={0};double phaseMs[NUM_PHASES]={0},roleMs[NUM_UNITAI_TYPES]={0},traceFrequency=0;\n'
for sig in ('EvaluationScope::EvaluationScope(', 'EvaluationScope::~EvaluationScope(', 'MechanicsScope::MechanicsScope(', 'MechanicsScope::~MechanicsScope(', 'bool detailedForCombat('):cpp+=function(source,sig)+'\n'
cpp+='''
struct CvSelectionGroup {std::vector<const CvUnit*> members;const CvUnit*head;const CvPlot*at;
 const CvUnit*getHeadUnit()const{return head;}const CvPlot*plot()const{return at;}const std::vector<const CvUnit*>&units()const{return members;}};
struct CvCity {const CvPlot*at;int team;const CvPlot*plot()const{return at;}int getTeam()const{return team;}CvArea*area()const{return &areaState;}};
'''
for sig in ('Pool& formation(', 'bool unlocked(', 'int complement(', 'int mergePreference(', 'int productionPreference('):cpp+=function(source,sig)+'\n'
cpp+='int main(){setupData(true);makePopulation(20);Runtime&r=runtime();\n'
units={e.findtext('Type'):e for f in (ROOT/'Assets/XML/Units').glob('*CIV4UnitInfos.xml') for e in xml(f).findall('.//UnitInfo')}
rules=[e for e in xml(ROOT/'Assets/XML/Units/StackPromotions_CIV4PromotionInfos.xml').findall('.//PromotionInfo') if e.findtext('iStackSupportKind')=='1' and e.findtext('iStackSupportTier')=='1']
names=['UNIT_ARCHER','UNIT_STONE_AXEMAN','UNIT_HUNTER','UNIT_SCOUT','UNIT_WORKER','UNIT_WATCHER','UNIT_THIEF']
cases=0
for name in names:
 u=units[name];classes={u.findtext('Combat')}|{e.text for e in u.findall('SubCombatTypes/SubCombatType')}
 troop=('UNITCOMBAT_COMBATANT' if u.findtext('Domain')=='DOMAIN_LAND' else 'UNITCOMBAT_NAVAL_COMBATANT') in classes
 for i,rule in enumerate(rules):
  tags={tag:{e.text for e in rule.findall(tag+'/UnitCombatType')} for tag in ('StackSupportProviders','StackSupportProviderAll','StackSupportProviderNot','StackSupportRecipients','StackSupportRecipientAll','StackSupportRecipientNot')}
  explicit=rule.findtext('StackSupportProviderUnits','').split();carrier=rule.findtext('bStackSupportCarrier')=='1';same=u.findtext('Domain')==rule.findtext('StackSupportDomain')
  match=bool(classes&tags['StackSupportProviders']) if tags['StackSupportProviders'] else not explicit and not carrier and bool(tags['StackSupportProviderAll'])
  provider=same and (name in explicit or carrier and u.findtext('DomainCargo')=='DOMAIN_AIR' or match) and tags['StackSupportProviderAll']<=classes and not classes&tags['StackSupportProviderNot']
  recipient=same and tags['StackSupportRecipientAll']<=classes and (bool(classes&tags['StackSupportRecipients']) if tags['StackSupportRecipients'] else troop) and not classes&tags['StackSupportRecipientNot']
  cpp+='assert(bool(r.planningProviders[GC.getInfoTypeForString("%s",true)*r.profiles.size()+%d])==%s);\n'%(name,i,str(bool(provider)).lower())
  cpp+='assert(bool(r.planningRecipients[GC.getInfoTypeForString("%s",true)*r.profiles.size()+%d])==%s);\n'%(name,i,str(bool(recipient)).lower());cases+=1
cpp+='''
 Effects exact=effects(population[0],NULL);assert(exact.count>0);
 unsigned long long builds=r.unitBuilds,pools=r.poolBuilds;
 {EvaluationScope planning(false);assert(!detailed());
  for(int i=0;i<100000;++i)assert(effects(population[0],NULL).count==0);
  assert(r.unitBuilds==builds&&r.poolBuilds==pools);
  {EvaluationScope nested(true);assert(!detailed());assert(!detailedForCombat(true));}
  try{MechanicsScope battle;assert(detailed());assert(canonical(effects(population[0],NULL))==canonical(exact));throw 7;}catch(int){}
  assert(!detailed());++plots[0].revision;
  assert(effects(population[0],NULL).count==0&&r.unitBuilds==builds);
  {MechanicsScope battle;assert(canonical(effects(population[0],NULL))==canonical(exact));}
 }
 assert(detailed()&&canonical(effects(population[0],NULL))==canonical(exact));
 CvPlot away;away.id=777777;CvUnit joining=population[0];joining.at=&away;
 CvSelectionGroup incoming,target;incoming.head=&joining;incoming.at=&away;incoming.members.push_back(&joining);joining.group=&incoming;
 target.head=&population[0];target.at=&plots[0];target.members.push_back(&population[0]);
 builds=r.unitBuilds;pools=r.poolBuilds;
 int score=mergePreference(joining,target,true);assert(score!=0);
 unsigned long long formations=r.formationBuilds,scans=r.formationUnits;
 for(int i=0;i<10000;++i)assert(mergePreference(joining,target,true)==score);
 assert(r.formationBuilds==formations&&r.formationUnits==scans&&r.formationHits>=10000);
 assert(r.unitBuilds==builds&&r.poolBuilds==pools);
 ++plots[0].revision;mergePreference(joining,target,true);assert(r.formationBuilds==formations+1);
 CvCity city;city.at=&plots[0];city.team=0;
 areaState.posture=AREAAI_NEUTRAL;formations=r.formationBuilds;
 assert(mergePreference(joining,target,true)==0&&productionPreference(city,joining.type)==0&&r.formationBuilds==formations);
 areaState.posture=0;GC.game.option=false;
 assert(mergePreference(joining,target,true)==0&&productionPreference(city,joining.type)==0&&r.formationBuilds==formations);
 GC.game.option=true;
 puts("PASS Fast Aid: 100000 planning reads cause no exact builds; nested combat/exception restoration; 10000 merges reuse one formation; revision/neutral/OFF contracts.");
 printf("PASS XML type-role contracts: %u profile/type pairs.\\n",XML_CASES);
}
'''.replace('XML_CASES',str(cases))
unit=(ROOT/'Sources/CvUnit.cpp').read_text();plot=(ROOT/'Sources/CvPlot.cpp').read_text();ai=(ROOT/'Sources/CvUnitAI.cpp').read_text();group=(ROOT/'Sources/CvSelectionGroupAI.cpp').read_text()
assert 'pEntry->exactAid == StackPromotions::detailed()' in function(unit,'int CvUnit::maxCombatStr(')
assert 'info.exactAid = exactAid' in plot and 'itr->second.exactAid == exactAid' in plot
assert 'cacheKey.add(StackPromotions::detailed() ? 1 : 0)' in function(ai,'int CvUnitAI::AI_attackOddsAtPlot(')
assert 'g_attackOddsCacheExactAid != StackPromotions::detailed()' in function(group,'int CvSelectionGroupAI::AI_attackOdds(')
assert 'StackPromotions::initialize();' in function((ROOT/'Sources/CvGame.cpp').read_text(),'void CvGame::onFinalInitialized(')
build=json.loads((lab/'build-info.json').read_text());toolkit=Path(build['toolchain'])
common=Path(subprocess.check_output(['git','rev-parse','--git-common-dir'],cwd=ROOT,text=True).strip());common=(ROOT/common).resolve() if not common.is_absolute() else common.resolve();sdk=common.parent/'Build/deps/Microsoft SDKs/Windows/v6.0'
env=dict(os.environ);env['PATH']=str(toolkit/'bin')+os.pathsep+env['PATH']
(lab/'FastAidTest.cpp').write_text(cpp,encoding='ascii')
cmd=[str(toolkit/'bin/cl.exe'),'/nologo','/O2','/MD','/EHsc','/I'+str(toolkit/'include'),'/I'+str(sdk/'Include'),'/I'+str(ROOT/'Sources'),'FastAidTest.cpp','/FeFastAidTest.exe','/link','/LIBPATH:'+str(toolkit/'lib'),'/LIBPATH:'+str(sdk/'Lib')]
compiled=subprocess.run(cmd,cwd=lab,env=env,text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
(lab/'FastAidTest-build.log').write_text(compiled.stdout);print(compiled.stdout[-3500:],flush=True);compiled.check_returncode()
completed=subprocess.run([str(lab/'FastAidTest.exe')],cwd=lab,env=env,text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
print(completed.stdout,flush=True);completed.check_returncode()
(lab/'FastAidTest-result.json').write_text(json.dumps({'passed':True,'xmlPairs':cases,'output':completed.stdout,'sourceSha256':build['branchSourceSha256']},indent=2))
