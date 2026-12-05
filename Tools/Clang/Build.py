"""Build an isolated x86 release DLL with Clang 23 and Full LTO; never deploy."""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess

from LegacyHeaders import prepare
from Xerces import build as build_xerces


def main():
    root = Path(__file__).resolve().parents[2]
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ['llvm-bin', 'deps', 'msvc-lib', 'ucrt-lib', 'xerces-source']:
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--output', type=Path, default=root / 'Build/Clang23LTO')
    parser.add_argument('--jobs', type=int, choices=range(1, 9), default=2)
    args = parser.parse_args()
    llvm, deps, msvc, ucrt, out = [p.resolve() for p in
        [args.llvm_bin, args.deps, args.msvc_lib, args.ucrt_lib, args.output]]
    source = root / 'Sources'
    if out == root or out.is_relative_to(source) or out.is_relative_to(root / 'Assets'):
        raise ValueError('Use a separate build output directory.')
    version = subprocess.check_output([llvm / 'clang-cl.exe', '--version'], text=True)
    if not re.search(r'clang version 23\.', version):
        raise ValueError('This configuration requires Clang 23.')
    legacy = deps / 'Microsoft Visual C++ Toolkit 2003'
    sdk = deps / 'Microsoft SDKs/Windows/v6.0'
    librarian = legacy / 'bin/link.exe'
    for path in [legacy / 'include/xstring', sdk / 'Bin/rc.exe',
                 librarian, msvc / 'msvcrt.lib', msvc / 'vcruntime.lib', ucrt / 'ucrt.lib',
                 source / 'lib/XercesLib-3.1.1-x86-windows-vc-7.1.lib']:
        if not path.is_file():
            raise FileNotFoundError(path)
    out.mkdir(parents=True, exist_ok=True)
    headers = out / 'legacy-include'
    prepare(legacy / 'include', headers)
    environment = dict(os.environ)
    for name in ['CL', '_CL_', 'LINK', '_LINK_', 'INCLUDE', 'LIB']:
        environment.pop(name, None)
    environment['PATH'] = str(legacy / 'bin') + os.pathsep + environment['PATH']
    commands = []

    def run(command, log, cwd=source):
        command = list(map(str, command))
        commands.append(command)
        with log.open('wb') as stream:
            result = subprocess.run(command, cwd=cwd, env=environment,
                                    stdout=stream, stderr=subprocess.STDOUT)
        if result.returncode:
            print(log.read_text(errors='replace')[-12000:], flush=True)
            result.check_returncode()

    # FASTBuild only generates unity sources. Compilation and link failures
    # propagate directly, without relying on an old dependency scanner.
    unity = out / 'unity'
    config = out / 'unity.bff'
    config.write_text("Unity('ClangUnity')\n{\n"
        + " .UnityInputPath = '" + source.as_posix() + "'\n"
        + " .UnityInputPathRecurse = false\n"
        + " .UnityInputExcludePattern = '*/Cy*'\n"
        + " .UnityInputExcludedFiles = { 'CvGameCoreDLL.cpp' }\n"
        + " .UnityInputIsolatedFiles = { 'CvGameTextMgr.cpp' }\n"
        + " .UnityOutputPath = '" + unity.as_posix() + "'\n"
        + " .UnityNumFiles = 20\n}\n", encoding='ascii')
    run([root / 'Tools/FBuild.exe', '-config', config, '-graphdb', out / 'unity.fdb',
         '-noprogress', 'ClangUnity'], out / 'unity.log', cwd=out)
    units = sorted(source.glob('Cy*.cpp')) + [source / 'CvGameCoreDLL.cpp',
        source / 'CvGameTextMgr.cpp'] + sorted(unity.glob('*.cpp'))
    if len(list(unity.glob('*.cpp'))) != 20:
        raise RuntimeError('Incomplete generated unity source set.')
    includes = [headers, deps / 'Python24/include', deps / 'Boost-1.55.0/include',
        deps / 'Boost-1.32.0/include', source / 'include', source,
        legacy / 'include', sdk / 'Include', sdk / 'Include/mfc']
    flags = ['/nologo', '/c', '--target=i686-pc-windows-msvc', '/W0', '/O2', '/MD', '/GR',
        '/EHsc', '/Gy', '/Gd', '/arch:SSE2', '/Z7', '/Zc:wchar_t-',
        '/clang:-flto=full', '/clang:-fno-sized-deallocation',
        '/clang:-fno-threadsafe-statics', '/clang:-fms-compatibility-version=19.44',
        '/D__cplusplus=199711L', '/DNDEBUG', '/DWIN32', '/D_WINDOWS',
        '/DXERCES_STATIC_LIBRARY', '/D_MOD_SENTRY', '/D_MOD_FRACTRADE',
        '/D_MOD_GOVWORKERS', '/DLOG_AI', '/DFINAL_RELEASE', '/DBUILD_TARGET=Clang23LTO',
        '/FI' + str(Path(__file__).with_name('CompilerConfig.h')),
        '/FI' + str(source / 'CvGameCoreDLL.h')]
    objects = [out / (unit.stem + '.obj') for unit in units]
    if len(set(objects)) != len(objects):
        raise RuntimeError('Duplicate object name.')
    # Conservative dependency stamp: all headers, plus each unity's input
    # sources. A previous success is reused only with identical inputs/flags.
    header_hash = hashlib.sha256()
    for directory in includes:
        for path in sorted(directory.rglob('*')):
            if path.is_file() and (path.suffix in ('.h', '.hpp', '.inl') or not path.suffix):
                header_hash.update(str(path).encode())
                header_hash.update(path.read_bytes())
    header_hash.update(Path(__file__).with_name('CompilerConfig.h').read_bytes())
    header_hash.update(version.encode())
    header_stamp = header_hash.digest()

    def compile_unit(pair):
        unit, obj = pair
        command = [llvm / 'clang-cl.exe', *flags, *['/I' + str(p) for p in includes],
                   unit, '/Fo' + str(obj)]
        digest = hashlib.sha256(header_stamp + repr(command).encode() + unit.read_bytes())
        if unit.parent == unity:
            for included in re.findall(r'^#include "([^"]+)"', unit.read_text(), re.M):
                digest.update(Path(included).read_bytes())
        stamp = obj.with_suffix('.sha256')
        if obj.is_file() and stamp.is_file() and stamp.read_text() == digest.hexdigest():
            return
        print('Compiling ' + unit.name, flush=True)
        run(command, out / (unit.stem + '.log'))
        stamp.write_text(digest.hexdigest())

    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        failures = []
        futures = [pool.submit(compile_unit, pair) for pair in zip(units, objects)]
        for future in as_completed(futures):
            try:
                future.result()
            except subprocess.CalledProcessError as error:
                failures.append(error)
        if failures:
            raise RuntimeError(str(len(failures)) + ' compilation units failed; see their logs.')
    xerces = build_xerces(args.xerces_source, out / 'xerces', llvm, legacy, sdk,
                         headers, args.jobs, run, header_stamp)
    resource = out / 'CvGameCoreDLL.res'
    run([sdk / 'Bin/rc.exe', '/Fo' + str(resource),
         *['/I' + str(p) for p in includes], source / 'CvGameCoreDLL.rc'], out / 'resource.log')
    crt = out / 'msvcrt71-compat.lib'
    run([librarian, '/lib', '/nologo', '/remove:build\\intel\\dll_obj\\ehvecdtr.obj',
         '/out:' + str(crt), legacy / 'lib/msvcrt.lib'], out / 'crt.log')
    libraries = [deps / 'Python24/libs', deps / 'Boost-1.32.0/libs',
        deps / 'Boost-1.55.0/libs', source / 'lib', legacy / 'lib', sdk / 'Lib', msvc, ucrt]
    quote = lambda p: '"' + str(p) + '"'
    link = ['/dll', '/machine:x86', '/subsystem:windows', '/largeaddressaware',
        '/threads:' + str(args.jobs),
        '/debug', '/opt:ref', '/opt:icf', '/nodefaultlib:msvcrt.lib',
        '/nodefaultlib:msvcprtd.lib', '/alternatename:_terminate=?terminate@@YAXXZ',
        '/def:' + quote(source / 'CvGameCoreDLL.def'),
        '/out:' + quote(out / 'CvGameCoreDLL.dll'), '/pdb:' + quote(out / 'CvGameCoreDLL.pdb'),
        *['/libpath:' + quote(p) for p in libraries], *map(quote, objects), quote(resource),
        quote(crt), quote(msvc / 'msvcrt.lib'), quote(msvc / 'vcruntime.lib'),
        'boost_python-vc71-mt-1_32.lib', quote(xerces),
        'ws2_32.lib', 'winmm.lib', 'user32.lib', 'psapi.lib', 'advapi32.lib', 'ucrt.lib']
    response = out / 'link.rsp'
    response.write_text('\n'.join(link) + '\n', encoding='utf-8')
    print('Linking Full LTO', flush=True)
    run([llvm / 'lld-link.exe', '@' + str(response)], out / 'link.log')
    digest = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
    identity = dict(compiler=version, lto='full', pgo=False,
        compilerPath=str(llvm / 'clang-cl.exe'), compilerOptions=flags,
        includes=[str(p) for p in includes], headerFingerprint=header_stamp.hex(),
        sourceHashes={p.name: digest(p) for p in source.iterdir() if p.is_file()},
        dllSha256=digest(out / 'CvGameCoreDLL.dll'), units=[str(p) for p in units],
        commands=commands, link=link)
    (out / 'build.json').write_text(json.dumps(identity, indent=2), encoding='utf-8')
    print('Built ' + str(out / 'CvGameCoreDLL.dll'), flush=True)


if __name__ == '__main__':
    main()
