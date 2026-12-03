"""Real native capture -> single thread -> native V4 writer, without a game."""
import os
from pathlib import Path
import subprocess
from AutoSaveWriterTest import fixture, verify
from NativeRegressionTest import compile_and_run, ROOT

out=ROOT/'Build/NativeAIRegression';out.mkdir(parents=True,exist_ok=True)
prefix,suffix,shell,rollup=fixture()
payload=bytes(range(256))*19000+b'end'
for name,data in [('raw-input',payload),('shell-input',shell),('rollup-input',rollup)]:
    (out/name).write_bytes(data)
source=r'''#include "AutoSaveCapture.h"
#include "AutoSaveWorker.h"
#include <assert.h>
#include <stdio.h>
using namespace AutoSaveCapture;
static unsigned char* load(const WCHAR* p,DWORD& n){
    HANDLE f=CreateFileW(p,GENERIC_READ,FILE_SHARE_READ,NULL,OPEN_EXISTING,0,NULL);assert(f!=INVALID_HANDLE_VALUE);
    n=GetFileSize(f,NULL);unsigned char* b=(unsigned char*)HeapAlloc(GetProcessHeap(),0,n);
    assert(b&&read_all(f,b,n));CloseHandle(f);return b;
}
static void put(const WCHAR* p,const void* b,DWORD n){
    HANDLE f=CreateFileW(p,GENERIC_WRITE,0,NULL,CREATE_NEW,0,NULL);assert(f!=INVALID_HANDLE_VALUE);
    assert(write_all(f,b,n));CloseHandle(f);
}
static bool result;
static DWORD workerThread;
static void save(void*){workerThread=GetCurrentThreadId();result=AutoSaveWriter::write(snapshot,codec);}
static unsigned __stdcall unrelated(void*){
    ZStream s;memset(&s,0,sizeof(s));
    assert(start_deflate(&s,1,codec.version(),sizeof(s))==0);
    assert(end_deflate(&s)==0);return 0;
}
int main(){
    // An ordinary test executable must refuse hooks without modifying imports.
    assert(!install());assert(!original_md5);
    HMODULE z=LoadLibraryW(L"ZLIB_PATH");assert(z);
    codec.init=original_init=(ZInit)GetProcAddress(z,"deflateInit_");
    codec.deflate=original_deflate=(ZDeflate)GetProcAddress(z,"deflate");
    codec.end=original_end=(ZEnd)GetProcAddress(z,"deflateEnd");
    codec.version=(const char* (__cdecl *)(void))GetProcAddress(z,"zlibVersion");
    original_md5=(void*)1; // Directly exercise capture; never patch this harness.
    DWORD n,ns,nr;unsigned char* data=load(L"raw-input",n);
    unsigned char* header=load(L"shell-input",ns);unsigned char* roll=load(L"rollup-input",nr);
    assert(begin(L"captured.CivBeyondSwordSave",0));
    HANDLE other=(HANDLE)_beginthreadex(NULL,0,unrelated,NULL,0,NULL);assert(other);
    assert(WaitForSingleObject(other,5000)==WAIT_OBJECT_0);CloseHandle(other);assert(!streams);
    ZStream stream;memset(&stream,0,sizeof(stream));
    assert(start_deflate(&stream,-1,codec.version(),sizeof(stream))==0);
    unsigned char output[65536];stream.next_out=output;stream.avail_out=sizeof(output);
    // Split input across multiple calls and the production 4 MiB spool buffer.
    for(DWORD at=0;at<n;){
        DWORD count=n-at;if(count>65537)count=65537;
        stream.next_in=data+at;stream.avail_in=count;assert(stream_deflate(&stream,0)==0);
        assert(!stream.avail_in);at+=count;
    }
    assert(stream.total_in==n&&stream.total_out==sizeof(marker));assert(!memcmp(output,marker,sizeof(marker)));
    assert(stream_deflate(&stream,2)==0);assert(end_deflate(&stream)==0);
    capture_checksum(roll,nr);put(shell_path,header,ns);assert(finish());
    WCHAR raw[MAX_PATH_CHARS],sh[MAX_PATH_CHARS],md[MAX_PATH_CHARS];
    wcscpy(raw,snapshot.raw);wcscpy(sh,shell_path);wcscpy(md,checksum_path);
    AutoSaveWorker worker;assert(worker.start(save,NULL));worker.wait();assert(result);
    assert(workerThread!=GetCurrentThreadId());
    HANDLE locked=CreateFileW(snapshot.target,GENERIC_READ,0,NULL,OPEN_EXISTING,0,NULL);assert(locked!=INVALID_HANDLE_VALUE);
    assert(worker.start(save,NULL));worker.wait();assert(!result);CloseHandle(locked);
    release(false);
    assert(GetFileAttributesW(raw)!=INVALID_FILE_ATTRIBUTES&&GetFileAttributesW(sh)!=INVALID_FILE_ATTRIBUTES&&GetFileAttributesW(md)!=INVALID_FILE_ATTRIBUTES);
    DeleteFileW(raw);DeleteFileW(sh);DeleteFileW(md);
    assert(GetFileAttributesW(raw)==INVALID_FILE_ATTRIBUTES&&GetFileAttributesW(sh)==INVALID_FILE_ATTRIBUTES&&GetFileAttributesW(md)==INVALID_FILE_ATTRIBUTES);
    // Capture failure consumes input and can be aborted without an engine loop.
    assert(begin(L"unused.CivBeyondSwordSave",0));memset(&stream,0,sizeof(stream));
    assert(start_deflate(&stream,-1,codec.version(),sizeof(stream))==0);
    CloseHandle(raw_file);raw_file=INVALID_HANDLE_VALUE;
    stream.next_in=data;stream.avail_in=n;stream.next_out=output;stream.avail_out=sizeof(output);
    assert(stream_deflate(&stream,0)==-2&&!stream.avail_in);assert(!finish());
    wcscpy(raw,snapshot.raw);release(true);assert(GetFileAttributesW(raw)==INVALID_FILE_ATTRIBUTES);
    worker.shutdown();original_md5=NULL;shutdown();FreeLibrary(z);
    HeapFree(GetProcessHeap(),0,data);HeapFree(GetProcessHeap(),0,header);HeapFree(GetProcessHeap(),0,roll);
    puts("PASS: unsupported EXE refusal, thread isolation, multi-buffer capture, worker publication, cleanup and failed-capture input consumption");
}'''
common=Path(subprocess.check_output(['git','rev-parse','--git-common-dir'],cwd=ROOT,text=True).strip())
if not common.is_absolute():common=ROOT/common
shared=common.resolve().parent
codec=Path(os.environ.get('C2C_AUTOSAVE_ZLIB',str(shared/'Build/LobosanArrowRepro_2026-12-01/next/runtime/Civ4/Beyond the Sword/zlib12.dll')))
os.environ['PATH']=str(codec.parent)+os.pathsep+os.environ['PATH']
source=source.replace('ZLIB_PATH',str(codec).replace('\\','\\\\'))
compile_and_run(source,'AutoSaveCaptureTest')
verify(out/'captured.CivBeyondSwordSave',payload,prefix,suffix,rollup)
print('PASS: captured bytes round-trip through the actual x86 worker as native V4')
