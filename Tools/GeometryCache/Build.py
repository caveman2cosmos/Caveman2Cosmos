"""Build the optional x86 D3D9 bridge for Adaptive Map Rendering."""
import argparse
import re
import subprocess
from pathlib import Path


def forwarders(header, interface, count):
    # Generate the unmodified COM methods from the SDK, including inherited ones.
    text=header.split('DECLARE_INTERFACE_('+interface+',',1)[1].split('};',1)[0]
    methods=re.findall(r'STDMETHOD(?:_\(([^,]+),\s*(\w+)\)|\((\w+)\))\s*\((.*?)\)\s*PURE;',text,re.S)
    if len(methods)!=count:
        raise ValueError(interface)
    lines=['template<> struct Forward<'+interface+'> : '+interface+' {',
           '    '+interface+'* actual;', '    explicit Forward('+interface+'* ptr) : actual(ptr) {}']
    for typed,name,hr_name,arguments in methods:
        result=typed.strip() if typed else 'HRESULT';name=name or hr_name
        arguments=re.sub(r'/\*.*?\*/','',arguments,flags=re.S)
        arguments=re.sub(r'^THIS_?\s*','',arguments.strip())
        names=[];declarations=[]
        for i,arg in enumerate(arguments.split(',') if arguments else []):
            arg=arg.strip()
            if arg.endswith(('*','&')) or re.fullmatch(r'\w+',arg):arg+=' argument'+str(i)
            names.append(re.search(r'(\w+)\s*(?:\[[^]]*\])?$',arg).group(1));declarations.append(arg)
        call='actual->'+name+'('+','.join(names)+')'
        lines.append('    '+result+' STDMETHODCALLTYPE '+name+'('+','.join(declarations)+') override { return '+call+'; }')
    return '\n'.join(lines+['};',''])


def generate(header,out):
    text=header.read_text()
    interfaces={'IDirect3D9':17,'IDirect3DDevice9':119,'IDirect3DVertexBuffer9':14,'IDirect3DStateBlock9':6}
    (out/'Forward.h').write_text('template<class T> struct Forward;\n'+
        ''.join(forwarders(text,name,count) for name,count in interfaces.items()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('llvm-bin', 'msvc-include', 'msvc-lib', 'sdk', 'output'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--sdk-version', default='10.0.26100.0')
    args = parser.parse_args()
    kit = Path(__file__).resolve().parent
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=True)
    inc = args.sdk / 'Include' / args.sdk_version
    lib = args.sdk / 'Lib' / args.sdk_version
    generate(inc / 'shared/d3d9.h', out)
    includes = [args.msvc_include, inc / 'shared', inc / 'um', inc / 'ucrt', out]
    libraries = [args.msvc_lib, lib / 'um/x86', lib / 'ucrt/x86']
    obj = out / 'GeometryCache.obj'
    dll = out / 'd3d9.dll'
    subprocess.run([
        args.llvm_bin / 'clang-cl.exe', '--target=i686-pc-windows-msvc', '/nologo', '/c',
        '/O2', '/MT', '/std:c++17', '/EHsc', '/GR-', '/DWIN32', '/D_WIN32_WINNT=0x0601',
        '-Wno-nonportable-include-path', '-Wno-ignored-pragma-intrinsic', '-Wno-pragma-pack',
        '-Wno-comment', '-Wno-microsoft-exception-spec', '-Wno-ignored-attributes',
        *['/I' + str(p) for p in includes], kit / 'GeometryCache.cpp', '/Fo' + str(obj)
    ], check=True)
    subprocess.run([
        args.llvm_bin / 'lld-link.exe', '/dll', '/machine:x86', '/timestamp:0',
        '/def:' + str(kit / 'd3d9.def'), '/out:' + str(dll), obj,
        *['/libpath:' + str(p) for p in libraries], 'kernel32.lib', 'user32.lib'
    ], check=True)
    print('Built', dll)


if __name__ == '__main__':
    main()
