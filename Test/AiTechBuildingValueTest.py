"""Test the current AI_techBuildingValue on x86 against exact Python arithmetic.

Python 3 and Clang 23; --mutations verifies regression sensitivity. Game services
are scripted, but the complete production method is compiled unchanged. No save
is loaded. Toolchain paths can be overridden with the C2C_TEST_* variables below.
"""
from pathlib import Path
import argparse
import json
import os
import random
import re
import struct
import subprocess

ROOT = Path(__file__).resolve().parents[1]
INT_MAX = (1 << 31) - 1
INT_MIN = -(1 << 31)


def function(source, signature):
    start = source.index(signature)
    end = source.index('{', start) + 1
    depth = 1
    while depth:
        depth += (source[end] == '{') - (source[end] == '}')
        end += 1
    return source[start:end]


def trunc(value, divisor):
    # C++ signed division truncates toward zero, including negative contributions.
    return -(abs(value) // divisor) if value < 0 else value // divisor


def building(**values):
    result = dict(ever=1, required=1, kind=0, maxed=0, constructible=1,
                  culture=0, perPop=0, rawCommerce=[0]*4, rawYield=[0]*3,
                  commerceModifiers=[0]*4, yieldModifiers=[0]*3, specialists=[0]*2)
    result.update(values)
    return result


def city(count, **values):
    result = dict(canBuild=[1]*count, probability=[100]*count,
                  owned=[1]*count, score=[100]*count)
    result.update(values)
    return result


def scenario(buildings, cities, commerce=None, yields=None):
    return dict(buildings=buildings, cities=cities,
                commerce=commerce or [0]*4, yields=yields or [0]*3)


def expected(row, multiplier):
    total = 0
    wonder = False
    evaluations = 0
    cities = row['cities']
    for index, b in enumerate(row['buildings']):
        if not b['ever']:
            continue
        if b['required']:
            wonder |= b['kind'] == 1 and not b['maxed']
            weights = [100 if c['canBuild'][index] else c['probability'][index] for c in cities]
            representative = next((c for c in cities if c['canBuild'][index]), cities[0] if cities else None)
            score = -1
            if sum(weights) > 0:
                evaluations += 1
                score = trunc(2 * multiplier * representative['score'][index], 3)
            if b['kind'] == 1:
                value = 0 if b['maxed'] else trunc(3 * score, 2)
            elif b['kind'] in (2, 3):
                value = score
            else:
                value = trunc(score * sum(weights), 100)
            total += trunc(value, max(1, len(cities)))
        elif b['constructible'] and any(c['owned'][index] for c in cities):
            value = 4 * (sum(b['rawCommerce']) + sum(b['rawYield']))
            for rates, modifiers in ((row['commerce'], b['commerceModifiers']),
                                     (row['yields'], b['yieldModifiers'])):
                value += sum(trunc(4 * rate * modifier, len(cities))
                             for rate, modifier in zip(rates, modifiers))
            value += 800 * sum(b['specialists'])
            total += trunc(value * multiplier, 100)
    return max(INT_MIN, min(INT_MAX, total)), int(wonder), evaluations


def cases():
    rows = []
    def golden(row, answer):
        if expected(row, 30) != answer:
            raise AssertionError('Invalid hand-calculated golden case')
        rows.append(row)
    golden(scenario([], []), (0, 0, 0))
    golden(scenario([building()], [city(1)]), (2000, 0, 1))
    golden(scenario([building(kind=1)], [city(1)]), (3000, 1, 1))
    golden(scenario([building(kind=1, maxed=1)], [city(1)]), (0, 0, 1))
    golden(scenario([building(required=0, rawCommerce=[100, 0, 0, 0])], [city(1)]), (120, 0, 0))
    golden(scenario([building()], [city(1, score=[INT_MAX])]), (INT_MAX, 0, 1))
    golden(scenario([building(required=0, rawYield=[INT_MIN, 0, 0])], [city(1)]), (INT_MIN, 0, 0))
    golden(scenario([building(), building()], [city(2, score=[INT_MAX, -INT_MAX])]), (0, 0, 2))
    golden(scenario([building(kind=1)], []), (-1, 1, 0))
    # Exercise each wide term in isolation, both signs, all wonder categories,
    # representative choice and zero/partial/certain construction probabilities.
    for score in (INT_MIN, -INT_MAX, -107374183, -1, 0, 1, 107374183, INT_MAX):
        for kind in range(4):
            for count in (1, 2, 16, 64):
                cities = [city(1, canBuild=[0], probability=[25], score=[score]) for _ in range(count)]
                rows.append(scenario([building(kind=kind)], cities))
                cities = [city(1, canBuild=[0], probability=[0], score=[17]),
                          city(1, score=[score])]
                rows.append(scenario([building(kind=kind)], cities))
    for field, size in (('rawCommerce', 4), ('rawYield', 3), ('commerceModifiers', 4),
                        ('yieldModifiers', 3), ('specialists', 2)):
        for index in range(size):
            for value in (INT_MIN, -1000, -1, 0, 1, 1000, INT_MAX):
                # Percentage modifiers stay bounded; rates may reach INT_MAX.
                if 'Modifiers' in field and abs(value) > 1000:
                    continue
                values = [0]*size
                values[index] = value
                rows.append(scenario([building(required=0, **{field: values})],
                                     [city(1)], [INT_MAX]*4, [INT_MAX]*3))
    rng = random.Random(0xC2C)
    scores = [INT_MIN, -50000, -1, 0, 1, 100, 50000, INT_MAX]
    for _ in range(250):
        count = rng.choice((0, 1, 2, 4, 8))
        buildings = [building(ever=rng.randrange(2), required=rng.randrange(2),
                     kind=rng.randrange(4), maxed=rng.randrange(2), constructible=rng.randrange(2),
                     culture=rng.randrange(2), perPop=rng.randrange(2),
                     rawCommerce=rng.choices(scores, k=4), rawYield=rng.choices(scores, k=3),
                     commerceModifiers=rng.choices((-1000, -100, -1, 0, 1, 100, 1000), k=4),
                     yieldModifiers=rng.choices((-1000, -100, -1, 0, 1, 100, 1000), k=3),
                     specialists=rng.choices(scores, k=2)) for _ in range(count)]
        cities = [city(count, canBuild=rng.choices((0, 1), k=count),
                  probability=rng.choices((0, 25, 50, 100), k=count), owned=rng.choices((0, 1), k=count),
                  score=rng.choices(scores, k=count)) for _ in range(rng.choice((0, 1, 2, 4, 16, 64)))]
        rows.append(scenario(buildings, cities, rng.choices((0, 100, INT_MAX), k=4),
                             rng.choices((0, 100, INT_MAX), k=3)))
    return rows


def replace_once(text, old, new):
    if text.count(old) != 1:
        raise RuntimeError('Mutation anchor changed: ' + old)
    return text.replace(old, new, 1)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=ROOT/'Build/AiTechBuildingValueTest')
    parser.add_argument('--mutations', action='store_true')
    args = parser.parse_args()
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=True)
    source = (ROOT/'Sources/CvPlayerAI.cpp').read_text()
    body = function(source, 'int CvPlayerAI::AI_techBuildingValue(')
    multiplier = int(re.search(r'#define\s+BUILDING_VALUE_TO_TECH_BUILDING_VALUE_MULTIPLIER\s+(\d+)', source).group(1))
    rows = cases()
    data = bytearray()
    for row in rows:
        header = [len(row['cities']), len(row['buildings']), *row['commerce'], *row['yields'], *expected(row, multiplier)]
        data.extend(struct.pack('<12i', *header))
        for b in row['buildings']:
            values = [b[key] for key in ('ever', 'required', 'kind', 'maxed', 'constructible', 'culture', 'perPop')]
            for key in ('rawCommerce', 'rawYield', 'commerceModifiers', 'yieldModifiers', 'specialists'):
                values.extend(b[key])
            data.extend(struct.pack('<23i', *values))
        for c in row['cities']:
            for key in ('canBuild', 'probability', 'owned', 'score'):
                data.extend(struct.pack('<%di' % len(c[key]), *c[key]))
    data_path = out/'cases.bin'
    data_path.write_bytes(data)
    fixture = (ROOT/'Test/AiTechBuildingValueFixtureTest.cpp').read_text()
    flags = sorted(set(re.findall(r'BUILDINGFOCUS_\w+', body)))
    fixture = fixture.replace('// @FOCUS_FLAGS@', 'enum {' + ','.join(name+'='+str(1 << i) for i, name in enumerate(flags)) + '};')
    fixture = fixture.replace('@MULTIPLIER@', str(multiplier)).replace('@SCENARIOS@', str(len(rows)))
    common = Path(subprocess.check_output(['git', 'rev-parse', '--git-common-dir'], cwd=ROOT, text=True).strip())
    if not common.is_absolute():
        common = ROOT/common
    shared = common.resolve().parent
    cc = Path(os.environ.get('C2C_CLANG23', str(shared/'Build/PerformanceFinalClang23_2026-11-25/llvm/bin/clang-cl.exe')))
    version = subprocess.check_output([str(cc), '--version'], text=True)
    if not re.search(r'clang version 23\.', version):
        raise RuntimeError('Clang 23 required: ' + version)
    vc = Path(os.environ.get('C2C_TEST_MSVC', str(shared/'Build/OpenCiv4/deps/msvc/VC/Tools/MSVC/14.44.35207')))
    kits = Path(os.environ.get('C2C_TEST_WINDOWS_KITS', str(shared/'Build/OpenCiv4/deps/msvc/Windows Kits/10')))
    sdk = os.environ.get('C2C_TEST_WINDOWS_SDK', '10.0.26100.0')
    libs = vc/'lib/x86'
    if not libs.exists():
        libs = shared/'Build/CrossCompilerDeterminism/msvc/lib/x86'
    libs = Path(os.environ.get('C2C_TEST_MSVC_LIB', str(libs)))
    env = dict(os.environ)
    env['PATH'] = str(cc.parent) + os.pathsep + env['PATH']

    def run(name, method, bad=False):
        src = out/(name+'Test.cpp')
        exe = out/(name+'Test.exe')
        src.write_text(fixture.replace('// @PRODUCTION_FUNCTION@', method))
        cmd = [str(cc), '--target=i686-pc-windows-msvc', '/nologo', '/O2', '/MT', '/EHsc', '/W0',
               '/std:c++14', '/D_CRT_SECURE_NO_WARNINGS', '/clang:-fuse-ld=lld',
               '/clang:-fsanitize=signed-integer-overflow,integer-divide-by-zero',
               '/clang:-fno-sanitize-link-runtime', '/I'+str(vc/'include')]
        cmd += ['/I'+str(kits/'Include'/sdk/p) for p in ('ucrt', 'shared', 'um')]
        cmd += [str(src), '/Fo'+str(out/(name+'Test.obj')), '/Fe'+str(exe), '/link', '/LIBPATH:'+str(libs),
                '/NODEFAULTLIB:clang_rt.ubsan_standalone.lib', '/NODEFAULTLIB:clang_rt.ubsan_standalone_cxx.lib']
        cmd += ['/LIBPATH:'+str(kits/'Lib'/sdk/p/'x86') for p in ('ucrt', 'um')]
        build = subprocess.run(cmd, cwd=out, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        (out/(name+'-build.log')).write_text(build.stdout)
        if build.returncode:
            raise RuntimeError(build.stdout)
        result = subprocess.run([str(exe), str(data_path)], cwd=out, env=env, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True, timeout=30)
        (out/(name+'-run.log')).write_text(result.stdout)
        if bad:
            if result.returncode not in (1, 2) or 'FAIL:' not in result.stdout:
                raise AssertionError('Mutation escaped or crashed: '+name+'\n'+result.stdout)
            print('PASS rejected '+name, flush=True)
        else:
            if result.returncode:
                raise AssertionError(result.stdout)
            print('PASS %d scenarios x 2 logging modes; current full function, x86, no signed overflow' % len(rows), flush=True)

    run('AiTechBuildingValue', body)
    rejected = []
    if args.mutations:
        variants = []
        for name, token in (('NarrowTotal', 'iValue'), ('NarrowBuilding', 'iBuildingValue'),
                            ('NarrowBest', 'iBestValue'), ('NarrowWeighted', 'iTotalValue'),
                            ('NarrowRepresentative', 'iRepresentativeBuildingValueInCity'), ('NarrowUpgrade', 'iTempValue')):
            variants.append((name, replace_once(body, 'int64_t '+token, 'int '+token)))
        for name, old, new in (
                ('OriginalRepresentativeProduct', '2LL * BUILDING_VALUE', '2 * BUILDING_VALUE'),
                ('OriginalCommerceProduct', '4LL * getCommerceRate', '4 * getCommerceRate'),
                ('OriginalYieldProduct', '4LL * calculateTotalYield', '4 * calculateTotalYield'),
                ('OriginalSpecialistProduct', '800LL * iSpecialistChange', '800 * iSpecialistChange'),
                ('LostUpperClamp', 'std::min<int64_t>(INT_MAX, iValue)', 'iValue'),
                ('LostLowerClamp', 'std::max<int64_t>(INT_MIN, std::min<int64_t>(INT_MAX, iValue))', 'std::min<int64_t>(INT_MAX, iValue)'),
                ('ChangedRepresentativeWeight', '2LL * BUILDING_VALUE', '3LL * BUILDING_VALUE')):
            variants.append((name, replace_once(body, old, new)))
        if body.count('4LL * pair.second[iJ]') != 2:
            raise RuntimeError('Raw-change mutation anchors changed')
        variants.append(('OriginalRawCommerceProduct', body.replace('4LL * pair.second[iJ]', '4 * pair.second[iJ]', 1)))
        pos = body.rindex('4LL * pair.second[iJ]')
        variants.append(('OriginalRawYieldProduct', body[:pos]+body[pos:].replace('4LL * pair.second[iJ]', '4 * pair.second[iJ]', 1)))
        for name, method in variants:
            run(name, method, bad=True)
            rejected.append(name)
    (out/'results.json').write_text(json.dumps(dict(target='x86', scenarios=len(rows), loggingModes=[0, 4],
        compiler=version, productionPassed=True, rejectedMutations=rejected), indent=2))


if __name__ == '__main__':
    main()
