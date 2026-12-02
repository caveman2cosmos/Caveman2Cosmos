"""Native fixtures using the master SDK or C2C_CLANG23 with INCLUDE/LIB set."""
from pathlib import Path
import os
import subprocess
import re

ROOT = Path(__file__).resolve().parents[1]


def function(text, signature):
    start = text.index(signature)
    end = text.index('{', start) + 1
    depth = 1
    while depth:
        depth += (text[end] == '{') - (text[end] == '}')
        end += 1
    return text[start:end]


def compile_and_run(source, name, architecture="x64"):
    assert architecture in ("x64","x86")
    out = ROOT/'Build/NativeAIRegression'
    out.mkdir(parents=True, exist_ok=True)
    prefix = '#ifndef foreach_\n#define foreach_(decl, seq) for (decl : seq)\n#endif\n' if os.environ.get('C2C_CLANG23') else ''
    (out/(name+'.cpp')).write_text(prefix+source, encoding='ascii')
    common = Path(subprocess.check_output(['git', 'rev-parse', '--git-common-dir'], cwd=ROOT, text=True).strip())
    if not common.is_absolute(): common = ROOT/common
    shared = common.resolve().parent
    sdk = shared/'Build/deps/Microsoft Visual C++ Toolkit 2003'
    clang = os.environ.get('C2C_CLANG23')
    compiler = Path(clang) if clang else sdk/'bin/cl.exe'
    env = dict(os.environ)
    env['PATH'] = str(compiler.parent)+os.pathsep+env['PATH']
    includes = [ROOT/'Sources']
    options, libraries = [], []
    if clang:
        version = subprocess.check_output([str(compiler), '--version'], text=True)
        if not re.search(r'clang version 23\.', version):
            raise RuntimeError('Clang 23 is required: '+version)
        options = ['/clang:-fuse-ld=lld', '/D_CRT_SECURE_NO_WARNINGS', '/std:c++14']
        if architecture=='x86':
            options.append('--target=i686-pc-windows-msvc')
            env['LIB']=env.get('LIB','').replace('/x64','/x86').replace('\\x64','\\x86')
            modern=shared/'Build/OpenCiv4/deps/msvc/VC/Tools/MSVC/14.44.35207/lib/x86'
            libraries.append(modern if modern.exists() else shared/'Build/CrossCompilerDeterminism/msvc/lib/x86')
    else:
        includes.append(sdk/'include')
        libraries.append(sdk/'lib')
    subprocess.run([str(compiler), '/nologo', '/O2', '/MT', '/EHsc', '/W0',
                    *options, *['/I'+str(p) for p in includes],
                    '/Fe'+name+'.exe', name+'.cpp', '/link', *['/LIBPATH:'+str(p) for p in libraries]],
                   cwd=out, env=env, check=True)
    subprocess.run([str(out/(name+'.exe'))], cwd=out, env=env, check=True)
