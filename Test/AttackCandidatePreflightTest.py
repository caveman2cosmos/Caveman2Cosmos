"""Compile the production preflight with C++ fixtures and prove avoided searches.

This checks selector eligibility and the real AI_anyAttack prelude. It does not
simulate combat or time a fake Pathfinder; Sunlight measures runtime performance.
"""
from pathlib import Path
import hashlib,json,os,subprocess

ROOT=Path(__file__).resolve().parents[1]
common=Path(subprocess.check_output(['git','rev-parse','--git-common-dir'],cwd=ROOT,text=True).strip())
if not common.is_absolute():common=ROOT/common
workspace=common.resolve().parent
out=workspace/'Build/AttackCandidatePreflightTest';out.mkdir(parents=True,exist_ok=True)
text=(ROOT/'Sources/CvUnitAI.cpp').read_text(encoding='latin1')
def function(signature):
    start=text.index(signature);opening=text.index('{',start);cursor=opening+1;depth=1
    while depth:
        depth+=(text[cursor]=='{')-(text[cursor]=='}');cursor+=1
    return text[start:cursor]
helper=function('bool CvUnitAI::AI_hasLocalAttackCandidate(')
attack=function('bool CvUnitAI::AI_anyAttack(')
boundary='\tCvReachablePlotSet plotSet(getGroup(), MOVE_THROUGH_ENEMY, iSearchRange);'
assert attack.count(boundary)==1
prelude=attack[:attack.index(boundary)]
gate=('\tif ((getDomainType() == DOMAIN_LAND || getDomainType() == DOMAIN_SEA)\n'
      '\t\t&& !AI_hasLocalAttackCandidate(iSearchRange, iMinStack, bAllowCities)) return false;\n')
assert prelude.count(gate)==1
def probe(name,body):
    return body.replace('CvUnitAI::AI_anyAttack(', 'CvUnitAI::'+name+'(')+'\t++searchStarts;\n\treturn false;\n}\n'
generated=helper+'\n'+probe('AI_anyAttackTestPrelude',prelude)+'\n'+probe('AI_anyAttackWithoutPreflightTestPrelude',prelude.replace(gate,''))
(out/'AttackCandidatePreflightActual.inc').write_text(generated,encoding='ascii')
toolkit=workspace/'Build/deps/Microsoft Visual C++ Toolkit 2003'
sdk=workspace/'Build/deps/Microsoft SDKs/Windows/v6.0'
env=dict(os.environ);env['PATH']=str(toolkit/'bin')+os.pathsep+env['PATH']
source=ROOT/'Test/AttackCandidatePreflightTest.cpp'
command=[str(toolkit/'bin/cl.exe'),'/nologo','/O2','/MT','/EHsc','/Zc:forScope',
    '/I'+str(toolkit/'include'),'/I'+str(workspace/'Build/deps/Boost-1.55.0/include'),
    '/I'+str(out),str(source),'/Fe'+str(out/'AttackCandidatePreflightTest.exe'),
    '/Fo'+str(out/'AttackCandidatePreflightTest.obj'),'/link',
    '/LIBPATH:'+str(toolkit/'lib'),'/LIBPATH:'+str(sdk/'Lib')]
compiled=subprocess.run(command,cwd=out,env=env,capture_output=True,text=True)
(out/'build.log').write_text(compiled.stdout+compiled.stderr,encoding='utf-8')
if compiled.returncode:print(compiled.stdout+compiled.stderr)
compiled.check_returncode()
run=subprocess.run([str(out/'AttackCandidatePreflightTest.exe')],cwd=out,env=env,capture_output=True,text=True)
print(run.stdout,end='');print(run.stderr,end='');run.check_returncode()
result=dict(passed=True,productionSourceSha256=hashlib.sha256(text.encode('latin1')).hexdigest(),
    extractedCodeSha256=hashlib.sha256(generated.encode('ascii')).hexdigest(),
    output=run.stdout,scope='Production preflight and prelude with lightweight C++ query fixtures; deterministic avoided-work assertions, not a wall-time benchmark.')
(out/'result.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
