"""Build Xerces 3.1.1's original Windows Release-Static target as LLVM bitcode."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
from pathlib import Path
import re
import xml.etree.ElementTree as ET


def build(source, output, llvm, legacy, sdk, headers, jobs, run, dependency_stamp):
    source = Path(source).resolve()
    project = source / 'projects/Win32/VC7.1/xerces-all/XercesLib/XercesLib.vcproj'
    version = (source / 'src/xercesc/util/XercesVersion.hpp').read_text()
    for key, value in [('MAJOR', 3), ('MINOR', 1), ('REVISION', 1)]:
        if not re.search(r'#define\s+XERCES_VERSION_' + key + r'\s+' + str(value) + r'\b', version):
            raise ValueError('Expected Xerces 3.1.1 sources.')
    tree = ET.parse(project).getroot()
    config = next(c for c in tree.find('Configurations')
                  if 'Release' in c.get('Name', '') and c.get('ConfigurationType') == '4')
    definitions = config.find("Tool[@Name='VCCLCompilerTool']").get('PreprocessorDefinitions').split(';')
    if 'XERCES_STATIC_LIBRARY' not in definitions:
        raise ValueError('Expected the Release-Static configuration.')
    units = []
    for entry in tree.findall('.//Files//File'):
        path = (project.parent / entry.get('RelativePath')).resolve()
        setting = entry.find("FileConfiguration[@Name='" + config.get('Name') + "']")
        if path.suffix.lower() != '.cpp' or (setting is not None and setting.get('ExcludedFromBuild') == 'TRUE'):
            continue
        if not path.is_relative_to(source) or not path.is_file():
            raise ValueError('Invalid Xerces source: ' + str(path))
        units.append(path)
    output.mkdir(parents=True, exist_ok=True)
    overlay = output / 'include/xercesc/util'
    overlay.mkdir(parents=True, exist_ok=True)
    data = (source / 'src/xercesc/util/Xerces_autoconf_config.msvc.hpp').read_bytes()
    data = data.replace(b'#if (_MSC_VER >= 1400)', b'#if 0 /* Keep the VC71 feature set. */')
    (overlay / 'Xerces_autoconf_config.hpp').write_bytes(data)
    flags = ['/nologo', '/c', '--target=i686-pc-windows-msvc', '/W0', '/O1', '/Ob2',
        '/MD', '/GR', '/EHsc', '/Zc:wchar_t-', '/clang:-flto=full', '/clang:-std=c++03',
        '/clang:-fno-sized-deallocation', '/clang:-fno-threadsafe-statics',
        '/clang:-fms-compatibility-version=19.44', '/D__cplusplus=199711L',
        *['/D' + d for d in definitions if d],
        *['/I' + str(p) for p in [output / 'include', headers, source / 'src', legacy / 'include', sdk / 'Include']]]
    fingerprint = hashlib.sha256(repr(flags).encode() + data + project.read_bytes() + dependency_stamp)
    for path in sorted((source / 'src').rglob('*')):
        if path.is_file():
            fingerprint.update(path.relative_to(source).as_posix().encode() + path.read_bytes())
    fingerprint.update((llvm / 'clang-cl.exe').read_bytes())
    library, stamp = output / 'XercesClang23.lib', output / 'inputs.sha256'
    if library.is_file() and stamp.is_file() and stamp.read_text() == fingerprint.hexdigest():
        return library
    print('Building Xerces: ' + str(len(units)) + ' translation units', flush=True)
    objects = [output / (str(i) + '-' + unit.stem + '.obj') for i, unit in enumerate(units)]
    def compile_unit(pair):
        unit, obj = pair
        run([llvm / 'clang-cl.exe', *flags, unit, '/Fo' + str(obj)], obj.with_suffix('.log'))
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        list(pool.map(compile_unit, zip(units, objects)))
    response = output / 'library.rsp'
    response.write_text('\n'.join('"' + str(p) + '"' for p in objects))
    run([llvm / 'llvm-lib.exe', '/nologo', '/out:' + str(library), '@' + str(response)], output / 'library.log')
    stamp.write_text(fingerprint.hexdigest())
    return library
