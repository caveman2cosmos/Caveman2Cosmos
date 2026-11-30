"""Compile current production property code; no historical Git objects required.

Run with Python 3 on Windows and the retained Clang 23 / MSVC SDK inputs.
Use --mutations to prove the suite rejects regressions in both ported changes.
This is a native numeric/storage fixture, not a full-engine gameplay test.
"""
from pathlib import Path
import argparse
import json
import os
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]


def function(text, signature):
    start = text.index(signature)
    end = text.index('{', start) + 1
    depth = 1
    while depth:
        depth += (text[end] == '{') - (text[end] == '}')
        end += 1
    return text[start:end]


def fixture(header, solver, formulas):
    types = header[header.index('template <class T>'):header.index('\nclass CvPropertySolver\n{')]
    functions = []
    for kind in ('Spread', 'Gather', 'Diffuse'):
        for method in ('getPredict', 'getCorrect'):
            functions.append(function(formulas, f'void CvPropertyPropagator{kind}::{method}('))
    for method in ('doPredict', 'doCorrect'):
        functions.append(function(solver, f'void PropertyPropagatorContext::{method}('))
    for method in ('instantiatePropagator', 'predictPropagators', 'correctPropagators', 'gatherAndSolve'):
        functions.append(function(solver, f'void CvPropertySolver::{method}('))
    return (ROOT/'Test/PropertyPropagationFixture.cpp').read_text().replace(
        '// @PRODUCTION_TYPES@', types).replace('// @PRODUCTION_FUNCTIONS@', '\n'.join(functions))


def replace_once(text, old, new):
    if text.count(old) != 1:
        raise RuntimeError('Mutation anchor changed: '+old)
    return text.replace(old, new, 1)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=ROOT/'Build/PropertyPropagationRegression')
    parser.add_argument('--mutations', action='store_true')
    parser.add_argument('--arch', choices=('x86', 'x64'), default='x86')
    args = parser.parse_args()
    out = args.output.resolve(); out.mkdir(parents=True, exist_ok=True)
    common = Path(subprocess.check_output(['git', 'rev-parse', '--git-common-dir'], cwd=ROOT, text=True).strip())
    if not common.is_absolute(): common = ROOT/common
    shared = common.resolve().parent
    cc = Path(os.environ.get('C2C_CLANG23', str(shared/'Build/PerformanceFinalClang23_2026-11-25/llvm/bin/clang-cl.exe')))
    version = subprocess.check_output([str(cc), '--version'], text=True)
    if not re.search(r'clang version 23\.', version): raise RuntimeError('Clang 23 required: '+version)
    vc = Path(os.environ.get('C2C_TEST_MSVC', str(shared/'Build/OpenCiv4/deps/msvc/VC/Tools/MSVC/14.44.35207')))
    kits = Path(os.environ.get('C2C_TEST_WINDOWS_KITS', str(shared/'Build/OpenCiv4/deps/msvc/Windows Kits/10')))
    sdk = os.environ.get('C2C_TEST_WINDOWS_SDK', '10.0.26100.0')
    libs = vc/'lib'/args.arch
    if not libs.exists() and args.arch=='x86': libs = shared/'Build/CrossCompilerDeterminism/msvc/lib/x86'
    libs = Path(os.environ.get('C2C_TEST_MSVC_LIB', str(libs)))
    env = dict(os.environ); env['PATH'] = str(cc.parent)+os.pathsep+env['PATH']
    header = (ROOT/'Sources/CvPropertySolver.h').read_text()
    solver = (ROOT/'Sources/CvPropertySolver.cpp').read_text()
    formulas = (ROOT/'Sources/CvPropertyPropagator.cpp').read_text()

    def run(name, h=header, s=solver, bad=False):
        src = out/(name+'.cpp'); src.write_text(fixture(h, s, formulas))
        exe = out/(name+'.exe')
        cmd = [str(cc), '--target='+('i686' if args.arch=='x86' else 'x86_64')+'-pc-windows-msvc',
               '/nologo', '/W0', '/O2', '/MT', '/EHsc', '/std:c++14', '/clang:-fuse-ld=lld',
               '/I'+str(vc/'include')]
        cmd += ['/I'+str(kits/'Include'/sdk/p) for p in ('ucrt', 'shared', 'um')]
        cmd += [str(src), '/Fe'+str(exe), '/Fo'+str(out/(name+'.obj')), '/link', '/LIBPATH:'+str(libs)]
        cmd += ['/LIBPATH:'+str(kits/'Lib'/sdk/p/args.arch) for p in ('ucrt', 'um')]
        build = subprocess.run(cmd, cwd=out, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        (out/(name+'-build.log')).write_text(build.stdout)
        if build.returncode: raise RuntimeError(build.stdout)
        result = subprocess.run([str(exe)], cwd=out, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=60)
        (out/(name+'-run.log')).write_text(result.stdout)
        if bad:
            if result.returncode==0: raise AssertionError('Regression escaped: '+name)
            if 'FAIL line' not in result.stdout: raise AssertionError('Mutation crashed instead of reaching a regression assertion: '+name+'\n'+result.stdout)
            print('PASS rejected '+name, flush=True)
        else:
            if result.returncode: raise AssertionError(result.stdout)
            print(result.stdout, end='', flush=True)

    run('production-'+args.arch)
    mutations = [
        ('stale-predictions', header, replace_once(solver,
            'aiPredict[i] = pSolver->getPredictValue(target.object, eProperty);',
            'aiPredict.push_back(pSolver->getPredictValue(target.object, eProperty));')),
        ('copied-output-cache', header, replace_once(solver,
            'std::vector<int>& aiCorrect = pSolver->getCache2();',
            'std::vector<int> aiCorrect = pSolver->getCache2();')),
        ('live-values-replace-snapshot', header, replace_once(solver,
            'amounts[i] = targets[firstTarget + i].amount;',
            'amounts[i] = targets[firstTarget + i].object->getPropertiesConst()->getValueByProperty(propagator->getProperty());')),
        ('lost-context-offset', header, solver.replace('targets[firstTarget + i]', 'targets[i]')),
        ('properties-mixed-together', header, solver.replace(
            'const PropertyTypes eProperty = propagator->getProperty();', 'const PropertyTypes eProperty = 0;')),
        ('accumulated-targets', header, replace_once(solver, '\t\tm_apPropagatorTargetScratch.clear();', '\t\t/* clear omitted */')),
        ('clear-keeps-old-size', replace_once(header, 'm_pages.clear(); m_size = 0;', 'm_pages.clear();'), solver),
        ('publish-before-snapshot-cleanup', header, replace_once(solver,
            'm_aPropagatorContexts.clear();\n\tm_aPropagatorTargets.clear();\n\tm_apPropagatorTargetScratch.clear();\n\tm_mapProperties.applyChanges();',
            'm_mapProperties.applyChanges();\n\tm_aPropagatorContexts.clear();\n\tm_aPropagatorTargets.clear();\n\tm_apPropagatorTargetScratch.clear();')),
        ('inactive-rule-applied', header, replace_once(solver,
            'void CvPropertySolver::instantiatePropagator(const CvGameObject* pObject, CvPropertyPropagator* pPropagator)\n{\n\tif (pPropagator->isActive(pObject))',
            'void CvPropertySolver::instantiatePropagator(const CvGameObject* pObject, CvPropertyPropagator* pPropagator)\n{\n\tif (true)')),
    ] if args.mutations else []
    for name, h, s in mutations: run(name, h, s, bad=True)
    (out/'results.json').write_text(json.dumps(dict(arch=args.arch, compiler=version,
        productionPassed=True, rejectedMutations=[m[0] for m in mutations]), indent=2))


if __name__=='__main__': main()
