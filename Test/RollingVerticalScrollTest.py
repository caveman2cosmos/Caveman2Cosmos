"""Execute the actual emitted scroll thunks as native x86, not a timing model."""
from NativeFixtureTest import ROOT
from pathlib import Path
import os,re,struct,subprocess
common=Path(subprocess.check_output(['git','rev-parse','--git-common-dir'],cwd=ROOT,text=True).strip())
if not common.is_absolute():common=ROOT/common
shared=common.resolve().parent
source=(ROOT/'Sources/CvViewport.cpp').read_text().split('namespace RollingCameraScroll',1)[1]
def values(name):
    block=source.split(name+'[] = {',1)[1].split('};',1)[0]
    return [int(x,16) for x in re.findall(r'0x([0-9A-Fa-f]+)',block)]
sites=values('scrollSites');h=bytes(values('original'));v=bytes(values('verticalOriginal'))
assert len(sites)==4 and len(h)==len(v)==24
exe=Path(os.environ.get('C2C_BTS_EXE',str(shared/'Build/PF28Game/Civ4/Beyond the Sword/Civ4BeyondSword.exe')))
if exe.exists():
    data=exe.read_bytes();pe=struct.unpack_from('<I',data,0x3c)[0]
    count=struct.unpack_from('<H',data,pe+6)[0];size=struct.unpack_from('<H',data,pe+20)[0]
    def at(rva):
        for i in range(count):
            virtualSize,va,rawSize,raw=struct.unpack_from('<IIII',data,pe+24+size+40*i+8)
            if va<=rva and rva+24<=va+rawSize:return data[raw+rva-va:raw+rva-va+24]
        raise RuntimeError('Missing EXE section')
    for i,site in enumerate(sites):assert at(site)==(v if i<2 else h),hex(site)
    print('PASS all four actual EXE scroll instruction fingerprints',flush=True)
snippet=source.split('\t\t\tBYTE instructions[] = {',1)[1]
snippet='BYTE instructions[] = {'+snippet.split('\t\t\tDWORD protection;',1)[0]
code=r'''
typedef unsigned char BYTE;typedef unsigned long DWORD;typedef unsigned int size_t;
extern "C" {int _fltused=0;}
extern "C" __declspec(dllimport) void* __stdcall VirtualAlloc(void*,unsigned long,unsigned long,unsigned long);
extern "C" __declspec(dllimport) int __stdcall VirtualProtect(void*,unsigned long,unsigned long,unsigned long*);
extern "C" __declspec(dllimport) void __stdcall ExitProcess(unsigned int);
extern "C" void* memcpy(void* d,const void* s,size_t n){volatile BYTE* a=(volatile BYTE*)d;const volatile BYTE* b=(const volatile BYTE*)s;for(size_t i=0;i<n;++i)a[i]=b[i];return d;}
bool run(BYTE* callee,bool vertical,float expectedScale){
 float factor=.25f,hx=2,hy=3,hz=-5,vx=7,vy=-11,vz=13,rx,ry,rz;
 __asm {
  sub esp,80h
  mov eax,factor
  mov [esp+10h],eax
  mov eax,hx
  mov [esp+30h],eax
  mov eax,hy
  mov [esp+34h],eax
  mov eax,hz
  mov [esp+38h],eax
  mov eax,vx
  mov [esp+3Ch],eax
  mov eax,vy
  mov [esp+40h],eax
  mov eax,vz
  mov [esp+44h],eax
  mov eax,callee
  call eax
  fstp rz
  fstp ry
  fstp rx
  add esp,80h
 }
 float ex=(vertical?vx:hx)*factor*expectedScale;
 float ey=(vertical?vy:hy)*factor*expectedScale;
 float ez=(vertical?vz:hz)*factor*expectedScale;
 return rx-ex<.00001f&&ex-rx<.00001f&&ry-ey<.00001f&&ey-ry<.00001f&&rz-ez<.00001f&&ez-rz<.00001f;
}
extern "C" void mainCRTStartup(){
 __asm {fninit}
 DWORD pageSize=4096;BYTE* allocation=(BYTE*)VirtualAlloc(0,8192,0x3000,4);
 if(!allocation)ExitProcess(1);
'''+snippet+r'''
 DWORD protection;if(!VirtualProtect(stub,64+sizeof(instructions),0x20,&protection))ExitProcess(2);
 if(!run(stub,false,1)||!run(verticalStub,true,1))ExitProcess(3);
 *multiplier=.8f;
 if(!run(stub,false,.8f)||!run(verticalStub,true,.8f))ExitProcess(4);
 *multiplier=1;
 if(!run(stub,false,1)||!run(verticalStub,true,1))ExitProcess(5);
 ExitProcess(0);
}
'''
out=ROOT/'Build/NativeAIRegression/VerticalScrollX86';out.mkdir(parents=True,exist_ok=True)
(out/'Scroll.cpp').write_text(code)
llvm=Path(os.environ.get('C2C_CLANG23',str(shared/'Build/PerformanceFinalClang23_2026-11-25/llvm/bin/clang-cl.exe'))).parent
kernel=shared/'Build/deps/Microsoft SDKs/Windows/v6.0/Lib/Kernel32.Lib'
assert kernel.exists(),kernel
subprocess.run([str(llvm/'clang-cl.exe'),'/nologo','/c','/O2','/Oi-','/GS-','/Oy-','/clang:--target=i686-pc-windows-msvc','/FoScroll.obj','Scroll.cpp'],cwd=out,check=True)
subprocess.run([str(llvm/'lld-link.exe'),'/machine:x86','/subsystem:console','/entry:mainCRTStartup','/nodefaultlib','/out:Scroll.exe','Scroll.obj',str(kernel)],cwd=out,check=True)
subprocess.run([str(out/'Scroll.exe')],cwd=out,check=True)
print('PASS actual x86 scroll thunks: separate H/V stack vectors, CALL offsets, three FPU results, active scale 0.8 on both axes and inactive restoration to 1.0')
