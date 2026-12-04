"""Compile and execute startup-cache equivalence fixtures with the native SDK."""
from pathlib import Path
from NativeFixtureTest import compile_and_run, function


if __name__ == '__main__':
    source = Path(__file__).with_name('UnitArtStyleCacheTest.cpp').read_text()
    compile_and_run(source, 'UnitArtStyleCacheTest')

    # Extract production algorithms rather than testing a second implementation.
    from NativeRegressionTest import compile_and_run as compile_modern
    root = Path(__file__).resolve().parents[1]
    units = (root/'Sources/CvUnitInfo.cpp').read_text('utf-8-sig')
    buildings = (root/'Sources/CvBuildingInfo.cpp').read_text('utf-8-sig')
    definitions = '\n'.join(function(units, signature) for signature in (
        'bool CvUnitInfo::setQualifiedPromotionType(const int iPromo, std::vector<int>& checklist)',
        'bool CvUnitInfo::setQualifiedPromotionType(const int iPromo, std::vector<int>& checklist,',
        'void CvUnitInfo::setQualifiedPromotionTypes()'))
    start = buildings.index('namespace\n{\n\ttypedef std::vector<std::vector<BuildingTypes> > BuildingConsumers;')
    definitions += '\n' + buildings[start:buildings.index('void CvBuildingInfo::cacheBuildingDependencies()', start)]
    definitions += function(buildings, 'void CvBuildingInfo::cacheBuildingDependencies()')
    fixture = Path(__file__).with_name('StartupInfoCacheFixture.cpp').read_text()
    fixture = fixture.replace('/* PRODUCTION_FUNCTIONS */', definitions)
    reference = Path(__file__).with_name('StartupInfoCacheReference.h').read_text()
    fixture = fixture.replace('#include "StartupInfoCacheReference.h"', reference)
    compile_modern(fixture, 'StartupInfoCacheEquivalenceTest')
