"""Compile and execute extracted production functions with Clang 23."""
from pathlib import Path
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


def compile_and_run(source, name):
    out = ROOT/'Build/NativeAIRegression'
    out.mkdir(parents=True, exist_ok=True)
    (out/(name+'.cpp')).write_text(source, encoding='ascii')
    common = Path(subprocess.check_output(
        ['git', 'rev-parse', '--git-common-dir'], cwd=ROOT, text=True).strip())
    if not common.is_absolute():
        common = ROOT/common
    shared = common.resolve().parent
    compiler = Path(os.environ.get('C2C_CLANG23', str(
        shared/'Build/PerformanceFinalClang23_2026-11-25/llvm/bin/clang-cl.exe')))
    version = subprocess.check_output([str(compiler), '--version'], text=True)
    if not re.search(r'clang version 23\.', version):
        raise RuntimeError('Clang 23 is required: '+version)
    modern = shared/'Build/OpenCiv4/deps/msvc/VC/Tools/MSVC/14.44.35207'
    windows = shared/'Build/OpenCiv4/deps/msvc/Windows Kits/10'
    sdk_version = '10.0.26100.0'
    includes = [modern/'include', windows/'Include'/sdk_version/'ucrt',
                windows/'Include'/sdk_version/'shared',
                windows/'Include'/sdk_version/'um', ROOT/'Sources']
    libraries = [modern/'lib/x64', windows/'Lib'/sdk_version/'ucrt/x64',
                 windows/'Lib'/sdk_version/'um/x64']
    env = dict(os.environ)
    env['PATH'] = str(compiler.parent)+os.pathsep+env['PATH']
    subprocess.run([str(compiler), '/nologo', '/O2', '/MT', '/EHsc',
                    '/std:c++14', '/D_CRT_SECURE_NO_WARNINGS', '/W0',
                    '/clang:-fuse-ld=lld', *['/I'+str(p) for p in includes],
                    '/Fe'+name+'.exe', name+'.cpp', '/link',
                    *['/LIBPATH:'+str(p) for p in libraries]],
                   cwd=out, env=env, check=True)
    subprocess.run([str(out/(name+'.exe'))], cwd=out, env=env, check=True)
