#pragma once
// Internal engine-thread capture. Included only by BackgroundAutoSave.inl and
// the native harness. No world objects or custom serialization are involved.
#include "AutoSaveWriter.h"
namespace AutoSaveCapture {
using namespace AutoSaveWriter;
enum { BUFFER_BYTES=4*1024*1024 };
static ZInit original_init;
static ZDeflate original_deflate;
static ZEnd original_end;
static void* original_md5;
static void** imports[3];
static Codec codec;
static HANDLE raw_file=INVALID_HANDLE_VALUE;
static DWORD owner,buffered,streams,ended,failed,emitted,checksum_bytes;
static unsigned __int64 raw_bytes;
static int compression_level;
static ZStream* captured_stream;
static unsigned char *buffer,*checksum,*shell;
static Snapshot snapshot;
static WCHAR shell_path[MAX_PATH_CHARS],checksum_path[MAX_PATH_CHARS],unit_combat_path[MAX_PATH_CHARS];
static bool sparse_enabled,manifest_created;
static const void* template_stream;
static int template_seq;

// Experimental A/B switch; no change to ordinary background or manual saves.
static bool prepare_sparse(){
    char value[2];
    if(GetEnvironmentVariableA("C2C_AUTOSAVE_SPARSE_UNITCOMBAT",value,sizeof(value))!=1||value[0]!='1')return false;
    HCRYPTPROV provider=0;
    if(!CryptAcquireContextW(&provider,NULL,NULL,PROV_RSA_FULL,CRYPT_VERIFYCONTEXT))return false;
    bool ok=CryptGenRandom(provider,AutoSaveUnitCombat::TOKEN_BYTES,snapshot.unitCombat.token)!=0;
    CryptReleaseContext(provider,0);
    // Avoid a zero first byte in the scanner (zero is frequent in native data).
    snapshot.unitCombat.token[0]|=0x80;
    return ok;
}
static AutoSaveUnitCombat::Metadata* unit_combat(const void* stream,int seq,int rows){
    if(!sparse_enabled||!owner||owner!=GetCurrentThreadId()||failed||
       !stream||rows<=0||rows>AutoSaveUnitCombat::MAX_ROWS)return NULL;
    AutoSaveUnitCombat::Metadata& m=snapshot.unitCombat;
    if(m.rows){
        if(template_stream!=stream||template_seq!=seq||m.rows!=(unsigned)rows||
           m.frames==0xffffffffu)return NULL;
    }else{
        template_stream=stream;template_seq=seq;
    }
    return &m;
}

static int drain(){
    if(buffered&&!write_all(raw_file,buffer,buffered))failed=1;
    buffered=0;return !failed;
}
static int append_bytes(const void* data,DWORD length){
    const unsigned char* p=(const unsigned char*)data;
    while(length){
        DWORD n=BUFFER_BYTES-buffered;if(n>length)n=length;
        memcpy(buffer+buffered,p,n);buffered+=n;p+=n;length-=n;
        if(buffered==BUFFER_BYTES&&!drain())return 0;
    }
    return !failed;
}
static void __cdecl capture_checksum(const unsigned char* data, DWORD length)
{
    if (!owner || owner != GetCurrentThreadId()) return;
    /* This call site hashes the native rollup, including passwords and LMA.
       Capture the actual buffer rather than reconstructing branch-specific
       InitCore fields or reading live game state on the worker. */
    if (checksum || length < 76 || length > MAX_CHECKSUM ||
        memcmp(data + length - 4, "\x4d\xe6\x40\xbb", 4)) { failed = 1; return; }
    checksum = (unsigned char*)HeapAlloc(GetProcessHeap(), 0, length);
    if (!checksum) { failed = 1; return; }
    memcpy(checksum, data, length);
    checksum_bytes = length;
}

__declspec(naked) static void md5_capture(void)
{
    __asm {
        pushfd
        pushad
        mov eax, [esp + 44]
        push eax
        mov eax, [esp + 44]
        push eax
        call capture_checksum
        add esp, 8
        popad
        popfd
        jmp dword ptr [original_md5]
    }
}

static int __cdecl start_deflate(ZStream* stream, int level, const char* version, int size)
{
    if (!owner || owner != GetCurrentThreadId()) return original_init(stream, level, version, size);
    if (streams++ || size != sizeof(ZStream) || !version || version[0] != '1') {
        failed = 1; return -2;
    }
    captured_stream = stream;
    compression_level = level;
    stream->total_in = stream->total_out = 0;
    stream->msg = NULL;
    return 0;
}

static int __cdecl stream_deflate(ZStream* stream, int flush)
{
    if (!owner || stream != captured_stream) return original_deflate(stream, flush);
    if (owner != GetCurrentThreadId() || failed || (flush != 0 && flush != 2) ||
        (!emitted && stream->avail_out < sizeof(marker))) failed = 1;
    if (!failed && !append_bytes(stream->next_in, stream->avail_in)) failed = 1;
    raw_bytes += stream->avail_in;
    stream->next_in += stream->avail_in;stream->total_in += stream->avail_in;stream->avail_in=0;
    // Consume input even on capture failure: the engine must finish so the
    // caller can retry natively, rather than spin on an unwritten buffer.
    if(failed)return -2;
    if (!emitted) {
        memcpy(stream->next_out, marker, sizeof(marker));
        stream->next_out += sizeof(marker); stream->avail_out -= sizeof(marker);
        stream->total_out += sizeof(marker); emitted = 1;
    }
    return 0;
}

static int __cdecl end_deflate(ZStream* stream)
{
    if (!owner || stream != captured_stream) return original_end(stream);
    ++ended;
    return drain() ? 0 : -2;
}

static int replace_pointer(void** location, void* value)
{
    DWORD old, ignored;
    if (!VirtualProtect(location, sizeof(void*), PAGE_READWRITE, &old)) return 0;
    *location = value;
    VirtualProtect(location, sizeof(void*), old, &ignored);
    return 1;
}

static bool install()
{
    BYTE* base = (BYTE*)GetModuleHandleW(NULL);
    IMAGE_NT_HEADERS* nt = (IMAGE_NT_HEADERS*)(base + ((IMAGE_DOS_HEADER*)base)->e_lfanew);
    IMAGE_IMPORT_DESCRIPTOR* desc;
    void** slots[3] = {0};
    void* replacements[3] = {start_deflate, stream_deflate, end_deflate};
    const char* names[3] = {"deflateInit_", "deflate", "deflateEnd"};
    BYTE* call = base + 0x000af3d8;
    DWORD old, ignored;
    unsigned i;
    if (original_md5) return true;
    if (nt->FileHeader.Machine != IMAGE_FILE_MACHINE_I386 ||
        nt->OptionalHeader.SizeOfImage < 0x00287bb7)
        return false;
    if (memcmp(call, "\xe8\xd3\x87\x1d\x00", 5) ||
        memcmp(base + 0x00287bb0, "\x8b\x53\x10\x8b\x4c\x24\x08", 7))
        return false;
    desc = (IMAGE_IMPORT_DESCRIPTOR*)(base + nt->OptionalHeader.DataDirectory[IMAGE_DIRECTORY_ENTRY_IMPORT].VirtualAddress);
    for (; desc->Name; ++desc) {
        IMAGE_THUNK_DATA *name, *entry;
        if (!desc->OriginalFirstThunk) continue;
        name = (IMAGE_THUNK_DATA*)(base + desc->OriginalFirstThunk);
        entry = (IMAGE_THUNK_DATA*)(base + desc->FirstThunk);
        for (; name->u1.AddressOfData; ++name, ++entry) {
            IMAGE_IMPORT_BY_NAME* symbol;
            if (IMAGE_SNAP_BY_ORDINAL(name->u1.Ordinal)) continue;
            symbol = (IMAGE_IMPORT_BY_NAME*)(base + name->u1.AddressOfData);
            for (i=0; i<3; ++i) if (!strcmp((const char*)symbol->Name, names[i])) slots[i] = (void**)&entry->u1.Function;
        }
    }
    if (!slots[0] || !slots[1] || !slots[2])
        return false;
    original_init = (ZInit)*slots[0]; original_deflate = (ZDeflate)*slots[1]; original_end = (ZEnd)*slots[2];
    MEMORY_BASIC_INFORMATION memory;
    if(!VirtualQuery((void*)original_init,&memory,sizeof(memory)))return false;
    codec.init=original_init;codec.deflate=original_deflate;codec.end=original_end;
    codec.version=(const char* (__cdecl *)(void))GetProcAddress((HMODULE)memory.AllocationBase,"zlibVersion");
    if(!codec.version)return false;
    for(i=0;i<3;++i)imports[i]=slots[i];
    if (!VirtualProtect(call, 5, PAGE_EXECUTE_READWRITE, &old)) return false;
    for (i=0; i<3; ++i) if (!replace_pointer(slots[i], replacements[i])) {
        unsigned j;
        void* originals[3] = {(void*)original_init, (void*)original_deflate, (void*)original_end};
        for (j=0; j<i; ++j) replace_pointer(slots[j], originals[j]);
        VirtualProtect(call, 5, old, &ignored);
        return false;
    }
    original_md5 = base + 0x00287bb0;
    *(LONG*)(call+1) = (LONG)((BYTE*)md5_capture - (call+5));
    FlushInstructionCache(GetCurrentProcess(), call, 5);
    VirtualProtect(call, 5, old, &ignored);
    return true;
}


static void release(bool removeFiles){
    owner=0;captured_stream=NULL;
    if(raw_file!=INVALID_HANDLE_VALUE)CloseHandle(raw_file);raw_file=INVALID_HANDLE_VALUE;
    if(removeFiles){DeleteFileW(snapshot.raw);DeleteFileW(shell_path);DeleteFileW(checksum_path);
        if(manifest_created)DeleteFileW(unit_combat_path);}
    if(checksum)HeapFree(GetProcessHeap(),0,checksum);checksum=NULL;
    if(shell)HeapFree(GetProcessHeap(),0,shell);shell=NULL;
    memset(&snapshot,0,sizeof(snapshot));shell_path[0]=checksum_path[0]=unit_combat_path[0]=0;
    sparse_enabled=manifest_created=false;template_stream=NULL;template_seq=0;
}
static bool begin(const WCHAR* target,DWORD keep){
    WCHAR temp[MAX_PATH_CHARS];
    if(owner||!original_md5||wcslen(target)>=MAX_PATH_CHARS)return false;
    memset(&snapshot,0,sizeof(snapshot));wcscpy(snapshot.target,target);snapshot.keep=keep;
    DWORD n=GetTempPathW(MAX_PATH_CHARS,temp);
    if(!n||n>MAX_PATH-14||!GetTempFileNameW(temp,L"C2C",0,snapshot.raw))return false;
    if(!add_suffix(shell_path,snapshot.raw,L".shell")||!add_suffix(checksum_path,snapshot.raw,L".md5")||
       !add_suffix(unit_combat_path,snapshot.raw,L".unitcombat")){release(true);return false;}
    if(!buffer)buffer=(unsigned char*)HeapAlloc(GetProcessHeap(),0,BUFFER_BYTES);
    raw_file=CreateFileW(snapshot.raw,GENERIC_WRITE,FILE_SHARE_READ,NULL,OPEN_EXISTING,
        FILE_ATTRIBUTE_TEMPORARY|FILE_FLAG_SEQUENTIAL_SCAN,NULL);
    if(!buffer||raw_file==INVALID_HANDLE_VALUE){release(true);return false;}
    buffered=streams=ended=failed=emitted=checksum_bytes=0;raw_bytes=0;
    sparse_enabled=prepare_sparse();
    owner=GetCurrentThreadId();return true;
}
static bool finish(){
    if(!owner||owner!=GetCurrentThreadId()||failed||streams!=1||ended!=1||!emitted||!raw_bytes||!checksum||!drain())return false;
    owner=0;captured_stream=NULL;CloseHandle(raw_file);raw_file=INVALID_HANDLE_VALUE;
    HANDLE f=CreateFileW(shell_path,GENERIC_READ,FILE_SHARE_READ,NULL,OPEN_EXISTING,0,NULL);
    if(f==INVALID_HANDLE_VALUE)return false;
    snapshot.shellBytes=GetFileSize(f,NULL);
    if(!snapshot.shellBytes||snapshot.shellBytes>MAX_SHELL){CloseHandle(f);return false;}
    shell=(unsigned char*)HeapAlloc(GetProcessHeap(),0,snapshot.shellBytes);
    bool ok=shell&&read_all(f,shell,snapshot.shellBytes);CloseHandle(f);if(!ok)return false;
    f=CreateFileW(checksum_path,GENERIC_WRITE,0,NULL,CREATE_NEW,0,NULL);
    if(f==INVALID_HANDLE_VALUE)return false;
    ok=write_all(f,checksum,checksum_bytes)!=0;CloseHandle(f);if(!ok)return false;
    if(snapshot.unitCombat.frames){
        unsigned char manifest[AutoSaveUnitCombat::MANIFEST_BYTES];
        AutoSaveUnitCombat::manifest(snapshot.unitCombat,manifest);
        f=CreateFileW(unit_combat_path,GENERIC_WRITE,0,NULL,CREATE_NEW,0,NULL);
        if(f==INVALID_HANDLE_VALUE)return false;
        manifest_created=true;
        ok=write_all(f,manifest,sizeof(manifest))!=0;CloseHandle(f);if(!ok)return false;
    }
    snapshot.shell=shell;snapshot.rollup=checksum;snapshot.checksumBytes=checksum_bytes;
    snapshot.rawBytes=raw_bytes;snapshot.level=compression_level;return true;
}
static void shutdown(){
    // Only after the worker fence. Restore EXE calls before DLL unload.
    release(false);
    if(original_md5){
        void* originals[3]={(void*)original_init,(void*)original_deflate,(void*)original_end};
        for(unsigned i=0;i<3;++i)replace_pointer(imports[i],originals[i]);
        BYTE* call=(BYTE*)GetModuleHandleW(NULL)+0x000af3d8;DWORD old,ignored;
        if(VirtualProtect(call,5,PAGE_EXECUTE_READWRITE,&old)){
            memcpy(call,"\xe8\xd3\x87\x1d\x00",5);FlushInstructionCache(GetCurrentProcess(),call,5);
            VirtualProtect(call,5,old,&ignored);
        }
        original_md5=NULL;
    }
    if(buffer)HeapFree(GetProcessHeap(),0,buffer);buffer=NULL;
}
} // namespace AutoSaveCapture
