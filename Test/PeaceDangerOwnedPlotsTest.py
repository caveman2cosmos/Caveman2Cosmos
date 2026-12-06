"""Compare production indexed peace danger with the existing per-area full scan.

Run with Python 3 and the normal Build/deps VC7.1 toolkit. Worktrees discover
the shared dependency directory through Git; --dependency-root overrides it.
No game is launched, and these checks do not measure whole-turn performance.
"""
import argparse
import os
from pathlib import Path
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


def source(name):
    return (ROOT/'Sources'/name).read_text(encoding='utf-8-sig')


def fixture():
    team, plot, map_source = source('CvTeam.cpp'), source('CvPlot.cpp'), source('CvMap.cpp')
    utils = source('CvGameCoreUtils.cpp')
    reference = function(team, 'int CvTeam::countEnemyDangerByArea(')
    candidate = function(team, 'int CvTeam::countEnemyDanger(')
    # The candidate must retain the original live-unit predicate invocation.
    unit_count = next(line.strip() for line in reference.splitlines() if 'pLoopPlot->plotCount(' in line)
    assert unit_count in candidate
    end_war = function(source('CvTeamAI.cpp'), 'int CvTeamAI::AI_endWarVal(')
    assert 'const int iTheirAttackers = countEnemyDanger(eTeam);' in end_war
    assert 'countEnemyDangerByArea(' not in end_war
    assert end_war.index('m_endWarValueCache[eTeam]') < end_war.index('countEnemyDanger(eTeam)')
    owner = function(plot, 'void CvPlot::setOwner(')
    start = owner.index('m_eOwner = eNewValue;')
    assignment = owner[start:owner.index('setWorkingCityOverride(NULL);', start)]
    extracted = [reference, candidate,
                 function(map_source, 'void CvMap::rebuildOwnedPlotIndex('),
                 function(map_source, 'const std::vector<int>& CvMap::getOwnedPlotIndices('),
                 function(map_source, 'void CvMap::updateOwnedPlotIndex(')]
    for name in ('PUF_isVisible', 'PUF_canDefend', 'PUF_isEnemy', 'PUF_canDefendEnemyNoAnimal'):
        extracted.append(function(utils, 'bool '+name+'('))
    extracted.append(function(plot, 'int CvPlot::plotCount(').replace(
        '\tPROFILE_FUNC();', '\tPROFILE_FUNC();\n\t++plotCounts;', 1))
    extracted.append('void CvPlot::assign(PlayerTypes eNewValue) {\n'
                     'if (getOwner() == eNewValue) return;\n'
                     'const PlayerTypes eOldOwner = getOwner();\n'+assignment+'\n}')
    return Path(__file__).with_name('PeaceDangerOwnedPlotsFixtureTest.cpp').read_text().replace(
        '// EXTRACTED_PRODUCTION', '\n\n'.join(extracted))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dependency-root', type=Path)
    parser.add_argument('--output-directory', type=Path, default=ROOT/'Build/PeaceDangerOwnedPlotsTest')
    args = parser.parse_args()
    if args.dependency_root:
        dependencies = args.dependency_root.resolve()
    else:
        common = Path(subprocess.check_output(
            ['git', 'rev-parse', '--git-common-dir'], cwd=ROOT, text=True).strip())
        if not common.is_absolute():
            common = ROOT/common
        dependencies = common.resolve().parent/'Build/deps'
    toolkit = dependencies/'Microsoft Visual C++ Toolkit 2003'
    output = args.output_directory.resolve()
    output.mkdir(parents=True, exist_ok=True)
    name = 'PeaceDangerOwnedPlotsTest'
    (output/(name+'.cpp')).write_text(fixture(), encoding='ascii')
    env = dict(os.environ)
    env['PATH'] = str(toolkit/'bin')+os.pathsep+env['PATH']
    subprocess.run([str(toolkit/'bin/cl.exe'), '/nologo', '/O2', '/MT', '/EHsc', '/W3',
                    '/I'+str(ROOT/'Sources'), '/I'+str(toolkit/'include'),
                    '/Fe'+name+'.exe', name+'.cpp', '/link', '/LIBPATH:'+str(toolkit/'lib')],
                   cwd=output, env=env, check=True)
    subprocess.run([str(output/(name+'.exe'))], cwd=output, env=env, check=True)


if __name__ == '__main__':
    main()
