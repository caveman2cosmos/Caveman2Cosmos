"""Check the isolated DLL's PE properties and Clang-to-VC71 string ABI."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess


def main():
    root = Path(__file__).resolve().parents[2]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--build', type=Path, required=True)
    parser.add_argument('--llvm-bin', type=Path, required=True)
    parser.add_argument('--deps', type=Path, required=True)
    parser.add_argument('--runtime-dir', type=Path, help='Optional original BTS directory for DLL load check')
    args = parser.parse_args()
    out, llvm, deps = [p.resolve() for p in [args.build, args.llvm_bin, args.deps]]
    identity = json.loads((out / 'build.json').read_text())
    if hashlib.sha256((out / 'CvGameCoreDLL.dll').read_bytes()).hexdigest() != identity['dllSha256']:
        raise ValueError('The DLL differs from its build manifest.')
    probe = out / 'abi-check'
    probe.mkdir(exist_ok=True)
    legacy = deps / 'Microsoft Visual C++ Toolkit 2003'
    sdk = deps / 'Microsoft SDKs/Windows/v6.0'
    env = dict(os.environ)
    env['PATH'] = str(legacy / 'bin') + os.pathsep + env['PATH']

    def run(command, name):
        result = subprocess.run(list(map(str, command)), cwd=probe, env=env,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        (probe / (name + '.log')).write_text(result.stdout)
        if result.returncode:
            print(result.stdout[-8000:])
            result.check_returncode()
        return result.stdout

    headers = run([llvm / 'llvm-readobj.exe', '--file-headers', '--coff-imports',
        out / 'CvGameCoreDLL.dll'], 'dll-pe')
    assert 'IMAGE_FILE_MACHINE_I386' in headers
    assert 'IMAGE_FILE_LARGE_ADDRESS_AWARE' in headers
    assert 'msvcr71.dll' in headers.lower() and 'msvcp71.dll' in headers.lower()
    source = root / 'Test/ClangLegacyABI.cpp'
    compile_command = [identity['compilerPath'], *identity['compilerOptions'],
                       *['/I' + p for p in identity['includes']]]
    command = [c for c in compile_command if not c.endswith('.cpp') and not c.startswith('/Fo')
               and not (c.startswith('/FI') and c.endswith('CvGameCoreDLL.h'))]
    run(command + ['/DABI_PROBE_DLL', source, '/Fo' + str(probe / 'probe.obj')], 'clang-compile')
    link = [c for c in identity['link'] if not c.startswith(('/def:', '/out:', '/pdb:'))
            and not c.strip('"').endswith(('.obj', '.res'))]
    link += ['"' + str(probe / 'probe.obj') + '"', '/out:"' + str(probe / 'probe.dll') + '"']
    response = probe / 'link.rsp'
    response.write_text('\n'.join(link))
    run([llvm / 'lld-link.exe', '@' + str(response)], 'clang-link')
    run([legacy / 'bin/cl.exe', '/nologo', '/O2', '/MD', '/EHsc',
        '/I' + str(legacy / 'include'), '/I' + str(sdk / 'Include'), source,
        '/Fecaller.exe', '/link', '/LIBPATH:' + str(legacy / 'lib'),
        '/LIBPATH:' + str(sdk / 'Lib')], 'vc71-caller')
    output = run([probe / 'caller.exe', probe / 'probe.dll'], 'abi-result')
    if args.runtime_dir:
        env['PATH'] = str(args.runtime_dir.resolve()) + os.pathsep + env['PATH']
        output += run([probe / 'caller.exe', out / 'CvGameCoreDLL.dll', '--load-only'], 'dll-load')
    (probe / 'result.json').write_text(json.dumps(dict(passed=True, output=output,
        x86=True, largeAddressAware=True, legacyRuntime=True,
        dllLoadTested=bool(args.runtime_dir), inGameTested=False), indent=2))
    print(output, end='')


if __name__ == '__main__':
    main()
