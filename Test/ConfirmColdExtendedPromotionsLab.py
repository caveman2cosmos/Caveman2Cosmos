"""Opt-in longer-duration before/final performance lab; no game deployment."""
from pathlib import Path
import argparse,hashlib,json,os,random,statistics,subprocess

ROOT=Path(__file__).resolve().parents[1]
common=Path(subprocess.check_output(['git','rev-parse','--git-common-dir'],cwd=ROOT,text=True).strip())
if not common.is_absolute():common=ROOT/common
SHARED=common.resolve().parent
parser=argparse.ArgumentParser(description='Confirm cold-cache overhead with longer paired master/final performance samples.')
parser.add_argument('--output',type=Path,default=SHARED/'Build/ExtendedPromotionsLab')
parser.add_argument('--samples',type=int,default=15)
parser.add_argument('--multiplier',type=int,default=10,help='Multiply the four-sweep workload; 10 gives 40 sweeps per sample.')
args=parser.parse_args()
assert args.samples>0 and 1<=args.multiplier<=100
OUT=args.output.resolve()
build=json.loads((OUT/'build-info.json').read_text())
assert hashlib.sha256((ROOT/'Sources/StackPromotions.cpp').read_bytes()).hexdigest()==build['branchSourceSha256'], 'Rebuild the lab after changing production source.'
assert hashlib.sha256((ROOT/'Assets/XML/Units/StackPromotions_CIV4PromotionInfos.xml').read_bytes()).hexdigest()==build['branchXmlSha256'], 'Rebuild the lab after changing promotion rules.'
env=dict(os.environ);env['PATH']=str(Path(build['toolchain'])/'bin')+os.pathsep+env['PATH']
rng=random.Random(150002);samples=args.samples;multiplier=args.multiplier
records=[];summary=[]
for scenario in ('cold_20','cold_100','cold_1000'):
    for sample in range(samples):
        order=['master','extended'];rng.shuffle(order)
        for name in order:
            exe='master'if name=='master'else'branch'
            full='0'if name=='master'else'1'
            p=subprocess.run([str(OUT/(exe+'.exe')),scenario,full,str(multiplier)],cwd=OUT,env=env,text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=120,check=True)
            r=json.loads(p.stdout);r.update(variant=name,sample=sample)
            assert r['calls']==60000*multiplier
            records.append(r)
    result={'scenario':scenario,'samples':samples,'callsPerSample':60000*multiplier,'sweepsPerSample':4*multiplier}
    for name in ('master','extended'):
        values=[r['ms']for r in records if r['scenario']==scenario and r['variant']==name]
        result[name]={'medianMs':statistics.median(values),'minMs':min(values),'maxMs':max(values),
            'medianMsPer15000Units':statistics.median(values)/(4*multiplier)}
    paired=[]
    for i in range(samples):
        m=next(r['ms']for r in records if r['scenario']==scenario and r['variant']=='master'and r['sample']==i)
        b=next(r['ms']for r in records if r['scenario']==scenario and r['variant']=='extended'and r['sample']==i)
        paired.append(100*(b/m-1))
    result['medianDeltaPercent']=100*(result['extended']['medianMs']/result['master']['medianMs']-1)
    result['medianPairedDeltaPercent']=statistics.median(paired)
    summary.append(result)
    print(json.dumps(result),flush=True)
(OUT/'cold-confirmation-raw.json').write_text(json.dumps(records,indent=2))
(OUT/'cold-confirmation.json').write_text(json.dumps(summary,indent=2))
