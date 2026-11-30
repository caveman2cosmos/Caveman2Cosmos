"""Test the actual x86 sparse encoder/worker and rejection of malformed records."""
import argparse
import importlib.util
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import time

ROOT=Path(__file__).resolve().parents[1]
U32=struct.Struct('<I')
def frame(kind,data):return struct.pack('<II',kind,len(data))+data
def row(ids,values):return b''.join(struct.pack('<ii',tag,value) for tag,value in zip(ids,values))
def unit(entries):
    result=U32.pack(len(entries))
    for combat,mask,values in entries:
        result+=struct.pack('<iI',combat,mask)
        result+=b''.join(struct.pack('<i',values[i]) for i in range(7) if mask & (1<<i))
    return frame(2,result)

def compile_encoder(output):
    cc=ROOT/'Build/PerformanceFinalClang23_2026-11-25/llvm/bin/clang-cl.exe'
    assert 'clang version 23.1.6' in subprocess.check_output([str(cc),'--version'],text=True)
    vc=ROOT/'Build/OpenCiv4/deps/msvc/VC/Tools/MSVC/14.44.35207'
    kits=ROOT/'Build/OpenCiv4/deps/msvc/Windows Kits/10';version='10.0.26100.0'
    obj=output/'encoder.obj';exe=output/'encoder.exe'
    cmd=[str(cc),'--target=i686-pc-windows-msvc','/nologo','/W0','/Zl','/GS-','/O2',
         '/I'+str(vc/'include'),'/I'+str(ROOT/'Build/deps/Python24/include')]
    cmd+=['/I'+str(kits/'Include'/version/p) for p in ('ucrt','shared','um')]
    subprocess.run([*cmd,'/c',str(ROOT/'Test/AutoSaveBridgeEncoder.c'),'/Fo'+str(obj)],check=True,cwd=ROOT)
    libs=[vc/'lib/x86',ROOT/'Build/CrossCompilerDeterminism/msvc/lib/x86',kits/'Lib'/version/'ucrt/x86',
          kits/'Lib'/version/'um/x86',ROOT/'Build/deps/Microsoft SDKs/Windows/v6.0/Lib']
    subprocess.run([str(cc.parent/'lld-link.exe'),'/subsystem:console','/entry:fixture_entry','/nodefaultlib',
                    *['/libpath:'+str(p) for p in libs],'/out:'+str(exe),str(obj),
                    str(ROOT/'Build/deps/Python24/libs/python24.lib'),
                    str(ROOT/'Build/deps/Microsoft Visual C++ Toolkit 2003/lib/msvcrt.lib'),
                    'kernel32.lib','shell32.lib'],check=True,cwd=ROOT)
    return exe

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--worker',type=Path,required=True)
    parser.add_argument('--zlib',type=Path,required=True);parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();args.output.mkdir(parents=True,exist_ok=True)
    spec=importlib.util.spec_from_file_location('baseline',ROOT/'Test/BackgroundAutoSaveWorker.py')
    base=importlib.util.module_from_spec(spec);spec.loader.exec_module(base)
    prefix,suffix,shell,rollup=base.fixture()
    encoder=compile_encoder(args.output)
    env=dict(os.environ);env['PATH']=str(args.zlib.resolve().parent)+os.pathsep+str(ROOT/'Build/deps/Python24/libs')+os.pathsep+env.get('PATH','')
    with tempfile.TemporaryDirectory(dir=args.output,prefix='sparse-') as folder:
        root=Path(folder);session=root/'jobs';session.mkdir();target=root/'out';target.mkdir()
        raw=root/'encoded.raw';stats=root/'encoded.stats'
        subprocess.run([str(encoder.resolve()),str(raw),str(stats)],env=env,check=True,creationflags=subprocess.CREATE_NO_WINDOW)
        ids=[7,11,19,31,41,53,67]
        overrides={2999:[-2147483648,0,0,0,0,0,0],1024:[0,0,0,0,0,0,2147483647],0:list(range(-3,4))}
        literals=bytes(range(251))*(4194321//251)+bytes(range(4194321%251))
        expected=literals+b''.join(row(ids,overrides.get(i,[0]*7)) for i in reversed(range(3000)))
        expected+=b'between'+row(ids,[0]*7)*3000+b'NATIVE-TAIL'
        metrics=struct.unpack('<5Q',stats.read_bytes())
        assert metrics==(len(expected),raw.stat().st_size,2,5997,3),metrics
        assert raw.stat().st_size<len(expected)
        def submit(i,payload,version=2):
            name=str(target/('%02d.CivBeyondSwordSave'%i));path=name.encode('utf-16le')+b'\0\0'
            h=base.HEADER.pack(0x31534143,version,-1,0,len(path)//2,len(shell),len(rollup),i,len(payload))
            (session/('%010d.raw'%i)).write_bytes(payload)
            (session/('%010d.job'%i)).write_bytes(h+path+shell+rollup)
            return Path(name)
        good=submit(0,raw.read_bytes())
        legacy=submit(1,expected,1)
        template=frame(1,struct.pack('<I7i',3,*ids))
        literal_only=submit(2,frame(0,b'prefix')+frame(0,b'\x00\x00\x00\x00'*17000))
        all_fields=submit(3,template+unit([(2,127,list(range(-3,4))),(0,1,[2147483647]+[0]*6)]))
        bad=[frame(99,b''),unit([]),template+template,
             template+unit([(1,1,[1]*7),(2,1,[2]*7)]),
             template+unit([(3,1,[1]*7)]),template+frame(2,U32.pack(1)+struct.pack('<iI',0,128)),
             template+frame(2,U32.pack(0)+b'extra'),template+frame(2,U32.pack(1)),
             frame(0,b'x')[:-1],frame(1,struct.pack('<I7i',3,*([7]*7))),
             template+unit([(0,1,[1]*7),(0,1,[2]*7)]),frame(1,struct.pack('<I7i',0,*ids))]
        for i,payload in enumerate(bad,10):
            path=submit(i,payload);path.write_bytes(b'previous valid save')
        owner=subprocess.Popen([sys.executable,'-c','import sys;sys.stdin.buffer.read()'],stdin=subprocess.PIPE,creationflags=subprocess.CREATE_NO_WINDOW)
        worker=None
        try:
            worker=subprocess.Popen([str(args.worker.resolve()),str(session),str(owner.pid),str(args.zlib.resolve())],env=env,creationflags=subprocess.CREATE_NO_WINDOW)
            end=time.monotonic()+15
            while not(session/'ready').exists():
                assert worker.poll() is None;assert time.monotonic()<end;time.sleep(.01)
            assert (session/'ready').read_bytes()==U32.pack(2)
            owner.stdin.close();assert owner.wait(timeout=10)==0;assert worker.wait(timeout=30)==2
            base.verify(good,expected,prefix,suffix,rollup);base.verify(legacy,expected,prefix,suffix,rollup)
            assert good.read_bytes()==legacy.read_bytes(),'Expanded sparse and literal V4 output must be byte-identical'
            base.verify(literal_only,b'prefix'+b'\x00\x00\x00\x00'*17000,prefix,suffix,rollup)
            base.verify(all_fields,row(ids,list(range(-3,4)))+row(ids,[0]*7)+row(ids,[2147483647]+[0]*6),prefix,suffix,rollup)
            for i in range(10,10+len(bad)):
                assert (target/('%02d.CivBeyondSwordSave'%i)).read_bytes()==b'previous valid save'
                assert (session/('%010d.failed'%i)).exists() and (session/('%010d.raw'%i)).exists()
            assert not list(session.glob('*.job'))
            print('PASS production x86 encoder/decoder: literal buffer splits, sparse/default rows, signed extremes, exact V4 equality, I/O failure consumption, 12 malformed-record rejections and owner-exit drain')
        finally:
            for process in (worker,owner):
                if process is not None and process.poll() is None:process.kill();process.wait()

if __name__=='__main__':main()
