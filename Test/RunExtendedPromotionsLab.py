"""Opt-in before/final performance lab using the XML-backed native fixture."""
from pathlib import Path
import argparse, hashlib, json, os, platform, random, statistics, subprocess

ROOT=Path(__file__).resolve().parents[1]
common=Path(subprocess.check_output(['git','rev-parse','--git-common-dir'],cwd=ROOT,text=True).strip())
if not common.is_absolute():common=ROOT/common
SHARED=common.resolve().parent
parser=argparse.ArgumentParser(description='Compare the measured master baseline and final extended stack promotions implementation.')
parser.add_argument('--output',type=Path,default=SHARED/'Build/ExtendedPromotionsLab')
parser.add_argument('--samples',type=int,default=7)
parser.add_argument('--verify-only',action='store_true',help='Run correctness and hot-cache diagnostics without timing samples.')
args=parser.parse_args()
assert args.samples>0
OUT=args.output.resolve();WORK=ROOT
build=json.loads((OUT/'build-info.json').read_text())
variants={'master':('master',0),'extended':('branch',1)}
scenarios=['hot_military','hot_mixed','turn_local','scan_once','cold_20','cold_100','cold_1000']
env=dict(os.environ)
env['PATH']=str(Path(build['toolchain'])/'bin')+os.pathsep+env['PATH']

def run(variant,scenario,observe=False):
    exe,full=variants[variant]
    path=OUT/(exe+('-observed' if observe else '')+'.exe')
    result=subprocess.run([str(path),scenario,str(full)],cwd=OUT,env=env,text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=120)
    if result.returncode:raise RuntimeError((variant,scenario,result.returncode,result.stdout))
    return json.loads(result.stdout)

manifest=dict(master=build['baseline'],
    branch=subprocess.check_output(['git','rev-parse','--abbrev-ref','HEAD'],cwd=ROOT,text=True).strip(),compiler='VC++ 2003 13.10, x86, /O2 /MD /EHsc',
    platform=platform.platform(),units=15000,composition=dict(military=6000,hunters=3000,scouts=1500,unrelated=4500),
    samples=args.samples,methods='Actual extracted production Runtime, XML cache builder, class predicates, pool, calculate, effects and limit; XML-backed engine stand-ins. Wall-clock QPC; single process at a time; warmup excluded. Not a game-turn benchmark.',
    branchSourceSha256=hashlib.sha256((WORK/'Sources/StackPromotions.cpp').read_bytes()).hexdigest(),
    branchXmlSha256=hashlib.sha256((WORK/'Assets/XML/Units/StackPromotions_CIV4PromotionInfos.xml').read_bytes()).hexdigest())
assert manifest['branchSourceSha256']==build['branchSourceSha256'] and manifest['branchXmlSha256']==build['branchXmlSha256'], 'Rebuild the lab after changing production source or rules.'
(OUT/'manifest.json').write_text(json.dumps(manifest,indent=2))

verification={v:run(v,'verify') for v in variants}
assert len({r['legacyHash'] for r in verification.values()})==1,verification
assert verification['extended']['hunterEffects']==31500,verification
assert verification['master']['hunterEffects']==0
print('PASS native verification: matching legacy effects across 15,000 units and four technology stages; class/status invalidation; Hunter Aid unlock/fallback.',flush=True)
(OUT/'verification.json').write_text(json.dumps(verification,indent=2))

diagnostics={s:{v:run(v,s,True) for v in variants} for s in scenarios[:2]}
for s in scenarios[:2]:
    for v in ('extended',):
        r=diagnostics[s][v]
        assert r['classScans']==r['classLookups']==r['unitBuilds']==r['poolBuilds']==0,(s,v,r)
print('PASS native diagnostic builds: hot cache reads perform zero recipient-class scans/lookups or effect/pool rebuilds on branch.',flush=True)
(OUT/'diagnostics.json').write_text(json.dumps(diagnostics,indent=2))
if args.verify_only:raise SystemExit(0)

records=[];rng=random.Random(15000)
(OUT/'raw.jsonl').write_text('')
for scenario in scenarios:
    for sample in range(manifest['samples']):
        order=list(variants);rng.shuffle(order)
        for variant in order:
            result=run(variant,scenario)
            result.update(variant=variant,sample=sample)
            records.append(result)
            with (OUT/'raw.jsonl').open('a')as f:f.write(json.dumps(result)+'\n')
    summary={v:statistics.median(r['ms']for r in records if r['scenario']==scenario and r['variant']==v)for v in variants}
    print(scenario,json.dumps(summary),flush=True)

summary=[]
for scenario in scenarios:
    row={'scenario':scenario}
    for variant in variants:
        data=[r for r in records if r['scenario']==scenario and r['variant']==variant]
        times=[r['ms'] for r in data];median=statistics.median(times)
        row[variant]=dict(medianMs=median,minMs=min(times),maxMs=max(times),calls=data[0]['calls'],
            nsPerCall=median*1e6/data[0]['calls'],queries=data[0]['queries'],hits=data[0]['hits'],
            poolBuilds=data[0]['poolBuilds'],poolUnits=data[0]['poolUnits'],unitBuilds=data[0]['unitBuilds'])
    for variant in ('extended',):
        row[variant]['deltaPercent']=100*(row[variant]['medianMs']/row['master']['medianMs']-1)
    summary.append(row)
(OUT/'summary.json').write_text(json.dumps(summary,indent=2))
print('Saved summary.json, raw.jsonl, diagnostics.json, verification.json and manifest.json.',flush=True)
