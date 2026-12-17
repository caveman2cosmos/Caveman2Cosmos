"""Compile and exercise the production x86 V4 writer (Python 3)."""
from pathlib import Path
import hashlib
import os
import struct
import subprocess
import zlib
from NativeRegressionTest import compile_and_run, ROOT

MARKER = bytes.fromhex('7801000f00f0ff4332432d5241572d534156452d5631000000ffff')
U32 = struct.Struct('<I')


def string(value):
    return U32.pack(len(value)) + value


def fixture():
    core = b'V4 immutable native InitCore fixture'
    prefix = U32.pack(302) + string(b'Mods\\Caveman2Cosmos\\') + string(b'') + U32.pack(0)
    prefix += b''.join(string(b'') for _ in range(5)) + U32.pack(len(core)) + core + U32.pack(0)
    rollup = U32.pack(0) + U32.pack(302) + b'\0' + b''.join(string(b'') for _ in range(5))
    rollup += string('password'.encode('utf-16le')) + U32.pack(0)*42
    rollup += string(hashlib.md5(MARKER).hexdigest().encode())
    rollup += string(hashlib.md5(core).hexdigest().encode()) + bytes.fromhex('4de640bb')
    suffix = U32.pack(0) + b'unchanged trailing engine/Python metadata\0'
    shell = prefix + string(MARKER) + suffix + string(hashlib.md5(rollup).hexdigest().encode())
    return prefix, suffix, shell, rollup


def verify(path, expected, prefix, suffix, rollup):
    data = path.read_bytes()
    assert data.startswith(prefix), path
    at = len(prefix)
    compressed = bytearray()
    while True:
        size = U32.unpack_from(data, at)[0]
        at += 4
        if not size:
            break
        assert 0 < size <= 65536
        compressed += data[at:at+size]
        at += size
    assert zlib.decompressobj().decompress(compressed) == expected, path
    assert data[at:-36] == suffix[4:], path
    updated = bytearray(rollup)
    updated[-72:-40] = hashlib.md5(compressed).hexdigest().encode()
    assert data[-36:-32] == U32.pack(32)
    assert data[-32:] == hashlib.md5(updated).hexdigest().encode(), path



def main():
    out=ROOT/'Build/NativeAIRegression'
    out.mkdir(parents=True,exist_ok=True)
    prefix,suffix,shell,rollup=fixture()
    payload=(bytes(range(256))*1300)+b'end'
    for name,data in [('raw',payload),('shell',shell),('rollup',rollup)]:
        (out/('autosave.'+name)).write_bytes(data)
    source=r'''#include "AutoSaveWriter.h"
#include <assert.h>
#include <stdio.h>
using namespace AutoSaveWriter;
static unsigned char* load(const WCHAR* p,DWORD& n){
    HANDLE f=CreateFileW(p,GENERIC_READ,FILE_SHARE_READ,NULL,OPEN_EXISTING,0,NULL);
    assert(f!=INVALID_HANDLE_VALUE);n=GetFileSize(f,NULL);
    unsigned char* b=(unsigned char*)HeapAlloc(GetProcessHeap(),0,n);
    assert(b&&read_all(f,b,n));CloseHandle(f);return b;
}
int main(){
    HMODULE z=LoadLibraryW(L"ZLIB_PATH");assert(z);
    Codec c={(ZInit)GetProcAddress(z,"deflateInit_"),(ZDeflate)GetProcAddress(z,"deflate"),
      (ZEnd)GetProcAddress(z,"deflateEnd"),(const char* (__cdecl *)(void))GetProcAddress(z,"zlibVersion")};
    Snapshot s;memset(&s,0,sizeof(s));wcscpy(s.raw,L"autosave.raw");
    wcscpy(s.target,L"AutoSave_100 - \x017b.CivBeyondSwordSave");
    s.shell=load(L"autosave.shell",s.shellBytes);s.rollup=load(L"autosave.rollup",s.checksumBytes);
    s.rawBytes=332803;s.level=-1;s.keep=2;
    assert(write(s,c));
    HANDLE lock=CreateFileW(s.target,GENERIC_READ,0,NULL,OPEN_EXISTING,0,NULL);assert(lock!=INVALID_HANDLE_VALUE);
    assert(!write(s,c));CloseHandle(lock);
    ++s.rawBytes;assert(!write(s,c));--s.rawBytes;
    unsigned char* bad=const_cast<unsigned char*>(s.rollup);bad[0]^=1;
    assert(!write(s,c));bad[0]^=1;
    // Invalid shell must be rejected without touching the previous destination.
    Snapshot truncated=s;truncated.shellBytes=44;assert(!write(truncated,c));
    // A stale pending file belongs to recovery; never truncate it.
    WCHAR pending[MAX_PATH_CHARS];assert(add_suffix(pending,s.target,L".c2c-pending"));
    HANDLE f=CreateFileW(pending,GENERIC_WRITE,0,NULL,CREATE_NEW,0,NULL);assert(f!=INVALID_HANDLE_VALUE);
    assert(write_all(f,"preserve",8));CloseHandle(f);assert(!write(s,c));DeleteFileW(pending);
    HeapFree(GetProcessHeap(),0,(void*)s.shell);HeapFree(GetProcessHeap(),0,(void*)s.rollup);
    FreeLibrary(z);puts("PASS: native writer success, locks, sizes, checksum, truncation, pending-file preservation");
}'''
    shared=Path(subprocess.check_output(['git','rev-parse','--git-common-dir'],cwd=ROOT,text=True).strip())
    if not shared.is_absolute():shared=ROOT/shared
    shared=shared.resolve().parent
    codec=Path(os.environ.get('C2C_AUTOSAVE_ZLIB',str(shared/'Build/LobosanArrowRepro_2026-12-01/next/runtime/Civ4/Beyond the Sword/zlib12.dll')))
    os.environ['PATH']=str(codec.parent)+os.pathsep+os.environ['PATH']
    source=source.replace('ZLIB_PATH',str(codec).replace('\\','\\\\'))
    compile_and_run(source,'AutoSaveWriterTest')
    target=out/'AutoSave_100 - Ż.CivBeyondSwordSave'
    verify(target,payload,prefix,suffix,rollup)
    assert (out/'autosave.raw').read_bytes()==payload
    print('PASS: native V4 framing, decompression, checksum and unchanged source bytes')

if __name__=='__main__':main()
