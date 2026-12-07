"""Run actual presence/AI/cache/trade methods in a native VC7.1 component fixture."""
from pathlib import Path
import argparse, hashlib, json, os, subprocess, xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]


def function(text, signature):
    start = text.index(signature)
    end = text.index('{', start) + 1
    depth = 1
    while depth:
        depth += (text[end] == '{') - (text[end] == '}')
        end += 1
    return text[start:end]


def xml(path):
    root = ET.parse(path).getroot()
    for node in root.iter():
        node.tag = node.tag.split('}')[-1]
    return root


def main():
    parser = argparse.ArgumentParser(__doc__)
    parser.add_argument('--output-directory', type=Path, default=ROOT/'Build/UnitPresenceRegression')
    parser.add_argument('--dependency-root', type=Path)
    args = parser.parse_args()
    if args.dependency_root is None:
        common = Path(subprocess.check_output(['git', '-C', str(ROOT), 'rev-parse', '--git-common-dir'], text=True).strip())
        if not common.is_absolute():
            common = ROOT/common
        args.dependency_root = common.resolve().parent/'Build/deps'
    out = args.output_directory.resolve()
    out.mkdir(parents=True, exist_ok=True)
    signatures = {
        'CvCity.cpp': ['void CvCity::updateUnitPresenceBuildings()', 'void CvCity::changeExtraTradeRoutes(',
                       'void CvCity::changeTradeRouteModifier(', 'void CvCity::changeForeignTradeRouteModifier('],
        'CvCityAI.cpp': ['int CvCityAI::AI_unitPresenceValue(', 'bool CvCityAI::AI_chooseUnitPresence(',
                         'int CvCityAI::AI_buildingValueThresholdOriginal('],
        'CvUnitAI.cpp': ['void CvUnitAI::AI_unitPresenceMove()'],
        'CvPlot.cpp': ['void CvPlot::invalidateStackSupport('],
        'CvPlayer.cpp': ['void CvPlayer::changeCoastalTradeRoutes(', 'void CvPlayer::changeTradeRoutes(',
                         'void CvPlayer::changeForceAllTradeRoutes('],
    }
    methods, hashes = [], {}
    for path, names in signatures.items():
        data = (ROOT/'Sources'/path).read_bytes()
        hashes[path] = hashlib.sha256(data).hexdigest()
        methods.extend(function(data.decode('utf-8-sig'), name) for name in names)
    globals_source = (ROOT/'Sources/CvGlobals.cpp').read_text(encoding='utf-8-sig')
    hashes['CvGlobals.cpp'] = hashlib.sha256((ROOT/'Sources/CvGlobals.cpp').read_bytes()).hexdigest()
    cache = globals_source[globals_source.index('\tm_unitPresenceBuildings.clear();'):globals_source.index('\t// Establish derived xml caching in info classes')]
    methods.append('void Globals::rebuildPresenceIndex()\n{\n'+cache+'}\n')
    # Integration checks accompany behavioral tests: the fixture does not execute the huge dispatchers.
    unit_source = (ROOT/'Sources/CvUnitAI.cpp').read_text(encoding='utf-8-sig')
    dispatch = function(unit_source, 'void CvUnitAI::doUnitAIMove()')
    assert '!GC.getUnitPresenceBuildingIndices(getUnitType()).empty()' in dispatch
    assert 'AI_unitPresenceMove();' in dispatch
    city_source = (ROOT/'Sources/CvCity.cpp').read_text(encoding='utf-8-sig')
    processing = function(city_source, 'void CvCity::processBuilding(')
    assert 'recalculateModifiers(' not in processing
    assert 'updateTradeRoutes(' not in processing
    for call in ['changeExtraTradeRoutes(kBuilding.getTradeRoutes() * iChange)',
                 'changeTradeRouteModifier(kBuilding.getTradeRouteModifier() * iChange)',
                 'changeForeignTradeRouteModifier(kBuilding.getForeignTradeRouteModifier() * iChange)']:
        assert call in processing
    units = xml(ROOT/'Assets/XML/Units/U_Land_CIV4UnitInfos.xml')
    buildings = xml(ROOT/'Assets/XML/Buildings/Regular_CIV4BuildingInfos.xml')
    for sex in ['MALE', 'FEMALE']:
        unit = next(n for n in units.iter('UnitInfo') if n.findtext('Type') == 'UNIT_ALPHA_'+sex)
        building = next(n for n in buildings.iter('BuildingInfo') if n.findtext('Type') == 'BUILDING_ALPHA_'+sex)
        assert unit.findtext('iMaxPlayerInstances') == '1'
        assert unit.findtext('bUnlimitedException') == '1'
        assert building.findtext('AutoBuildOnUnitPresence') == 'UNIT_ALPHA_'+sex
        assert building.find('bAutoBuildOnUnitPresence') is None
        assert building.find('UnitPresenceType') is None
        assert building.findtext('bRequiresActiveCivics') == '1'
        assert building.findtext('PrereqOrCivics/PrereqCivic/CivicOption') == 'CIVIC_STRONGMAN'
        assert building.findtext('iRevIdxLocal') == '-2'
        assert building.find('FreeBuilding') is None
        for tag in ['iTradeRoutes', 'iTradeRouteModifier', 'iForeignTradeRouteModifier',
                    'iCoastalTradeRoutes', 'iGlobalTradeRoutes', 'iWorldTradeRoutes', 'bForceAllTradeRoutes']:
            assert int(building.findtext(tag, '0')) == 0
    cpp = (ROOT/'Test/UnitPresenceRegression.cpp').read_text(encoding='ascii')
    cpp = cpp.replace('// EXTRACTED_PRODUCTION_METHODS', '\n\n'.join(methods))
    (out/'Generated.cpp').write_text(cpp, encoding='ascii')
    sdk = args.dependency_root/'Microsoft Visual C++ Toolkit 2003'
    psdk = args.dependency_root/'Microsoft SDKs/Windows/v6.0'
    env = dict(os.environ)
    env['PATH'] = str(sdk/'bin')+os.pathsep+env['PATH']
    command = [str(sdk/'bin/cl.exe'), '/nologo', '/O2', '/MT', '/EHsc', '/Zc:forScope',
               '/I'+str(sdk/'include'), '/I'+str(psdk/'Include'),
               '/I'+str(args.dependency_root/'Boost-1.55.0/include'),
               '/Fe'+str(out/'test.exe'), '/Fo'+str(out/'test.obj'), str(out/'Generated.cpp'),
               '/link', '/LIBPATH:'+str(sdk/'lib'), '/LIBPATH:'+str(psdk/'Lib')]
    result = subprocess.run(command, cwd=out, env=env, text=True, capture_output=True)
    (out/'build.log').write_text(result.stdout+result.stderr)
    if result.returncode:
        raise SystemExit(result.stdout+result.stderr)
    result = subprocess.run([str(out/'test.exe')], cwd=out, env=env, text=True, capture_output=True)
    (out/'run.log').write_text(result.stdout+result.stderr)
    print(result.stdout, flush=True)
    if result.returncode:
        raise SystemExit(result.stderr or str(result.returncode))
    (out/'Result.json').write_text(json.dumps(dict(passed=True, sourceHashes=hashes, command=command,
        stdout=result.stdout, scope='Actual extracted methods; valuation engine, movement and broker use adapters. Full DLL build is separate.'), indent=2))


if __name__ == '__main__':
    main()
